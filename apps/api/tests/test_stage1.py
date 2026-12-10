"""Phase 1 remainder: alert send times + document links, result alerts (alerts, watched competitors),
GeM reverse auctions and the Apify fallback."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, or_, select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import (
    Bidder, BidResult, BidTracking, Corrigendum, KeywordProfile, Notification, SourcePortal, Tender, TenderDocument, User,
)
from app.schemas.misc import ProfileCreate, clean_send_times
from app.scrapers.apify import ApifyConfig, build_input, item_to_bid
from app.scrapers.gem_parse import has_bid_details, parse_result_html
from app.services import alerts, crawl_gem, settings_store
from app.services.ingest import ensure_portals, record_reverse_auction, save_scraped_results, upsert_tender
from app.services.result_alerts import notify_results, profile_matches

from .test_gem import fx


@pytest.fixture()
def portal_id(client):
    with SessionLocal() as db:
        p = ensure_portals(db)["gem"]
        db.commit()
        yield p.id
        mine = or_(Tender.ref_no.like("GEM/STG/%"), Tender.ref_no.like("GEM/2099/B/%"))
        ids = select(Tender.id).where(Tender.portal_id == p.id, mine)
        links = [f"/tenders/{i}" for i in db.scalars(ids)]
        db.execute(delete(Notification).where(Notification.link.in_(links + [lk + "?tab=results" for lk in links])))
        db.execute(delete(BidTracking).where(BidTracking.tender_id.in_(ids)))
        db.execute(delete(BidResult).where(BidResult.tender_id.in_(ids)))
        db.execute(delete(Corrigendum).where(Corrigendum.tender_id.in_(ids)))
        db.execute(delete(TenderDocument).where(TenderDocument.tender_id.in_(ids)))
        db.execute(delete(Tender).where(Tender.portal_id == p.id, mine))
        db.execute(delete(KeywordProfile).where(KeywordProfile.name.like("STG %")))
        db.execute(delete(Bidder).where(Bidder.name.like("STG %")))
        db.commit()


def _admin(db) -> User:
    return db.scalar(select(User).where(User.email == "admin@enertech.demo"))


def _tender(db, portal_id, n: str, **kw) -> Tender:
    p = db.get(SourcePortal, portal_id)
    data = {"ref_no": f"GEM/STG/{n}", "title": kw.pop("title", "Online UPS 10 kVA with battery bank"), "status": "closed",
            "bid_end_at": datetime.now(IST) - timedelta(days=2), "published_at": datetime.now(IST) - timedelta(days=12), **kw}
    t, _, _ = upsert_tender(db, p, f"STG-{n}", data)
    return t


# ------------------------------------------------------------------ send times + document links


def test_send_times_are_validated_and_rounded_to_slots():
    assert clean_send_times(["17:00", "09:07", "09:00"]) == ["09:00", "17:00"]
    with pytest.raises(ValueError):
        clean_send_times(["9am"])
    with pytest.raises(ValueError):
        clean_send_times(["01:00", "02:00", "03:00", "04:00", "05:00"])
    assert ProfileCreate(name="x").send_times == ["09:00", "17:00"]


def test_digest_is_due_only_at_its_send_times():
    p = SimpleNamespace(frequency="daily_digest", send_times=["09:00", "13:30"])
    at = lambda h, m, day=9: datetime(2026, 12, day, h, m, tzinfo=IST)  # 2026-12-09 is a Wednesday  # noqa: E731
    assert alerts.is_due(p, at(9, 0)) and alerts.is_due(p, at(9, 14)) and alerts.is_due(p, at(13, 40))
    assert not alerts.is_due(p, at(9, 15)) and not alerts.is_due(p, at(17, 0))
    assert alerts.is_due(SimpleNamespace(frequency="daily_digest", send_times=[]), at(17, 5))  # defaults 09:00 / 17:00
    weekly = SimpleNamespace(frequency="weekly", send_times=["10:00", "18:00"])
    assert alerts.is_due(weekly, at(10, 0, day=14)) and not alerts.is_due(weekly, at(18, 0, day=14))  # Monday, first time
    assert not alerts.is_due(weekly, at(10, 0))


def test_alert_email_links_bid_document_and_corrigenda(portal_id):
    with SessionLocal() as db:
        t = _tender(db, portal_id, "D1", status="open", bid_end_at=datetime.now(IST) + timedelta(days=9))
        db.add(TenderDocument(org_id=t.org_id, tender_id=t.id, name="Bid document", kind="bid_doc", url="https://bidplus.gem.gov.in/showbidDocument/1"))
        db.add(Corrigendum(org_id=t.org_id, tender_id=t.id, published_at=datetime.now(IST), title="Bid end date extended", changes=[]))
        db.flush()
        links = alerts.doc_links(db, [t.id])[str(t.id)]
        assert links[0] == {"label": "Bid document", "url": "https://bidplus.gem.gov.in/showbidDocument/1"}
        assert links[1]["label"].startswith("Corrigendum") and "Bid end date extended" in links[1]["label"]
        from app.schemas.tenders import TenderListItem
        from app.services.email import render
        from app.services.filters import items_for_ids

        items: list[TenderListItem] = list(items_for_ids(db, [t.id]).values())
        html = render("instant_alert.html", subject="s", heading="h", demo=False, profile_name="p", tenders=items, matches={}, docs={str(t.id): links})
        assert "showbidDocument/1" in html and "Bid end date extended" in html
        db.commit()


# ------------------------------------------------------------------ result alerts


def test_result_alerts_reach_alert_owners_and_watched_competitor_followers(portal_id):
    with SessionLocal() as db:
        admin = _admin(db)
        t = _tender(db, portal_id, "R1")
        prof = KeywordProfile(org_id=t.org_id, user_id=admin.id, name="STG UPS results", include_keywords=["online ups"], result_alerts=True)
        off = KeywordProfile(org_id=t.org_id, user_id=admin.id, name="STG no results", include_keywords=["online ups"], result_alerts=False)
        other = KeywordProfile(org_id=t.org_id, user_id=admin.id, name="STG solar", include_keywords=["solar pump"], result_alerts=True)
        db.add_all([prof, off, other])
        rival = Bidder(org_id=t.org_id, name="STG Watched Power", normalised_name="stg watched power", watched=True)
        db.add(rival)
        db.flush()
        assert profile_matches(db, prof, t) and not profile_matches(db, other, t)

        rows = [{"bidder_name": "STG Watched Power", "rank": 1, "quoted_price": 90000.0, "technical_status": "qualified"},
                {"bidder_name": "STG Someone Else", "rank": 2, "quoted_price": 95000.0, "technical_status": "qualified"}]
        save_scraped_results(db, t, rows, "https://example/r")
        notes = db.scalars(select(Notification).where(Notification.link == f"/tenders/{t.id}?tab=results")).all()
        mine = [n for n in notes if n.user_id == admin.id]
        assert len(mine) == 1 and mine[0].kind == "result"
        assert "STG UPS results" in mine[0].body and "watched competitor STG Watched Power" in mine[0].body
        assert "STG no results" not in mine[0].body and "STG solar" not in mine[0].body
        users = db.scalars(select(User.id).where(User.org_id == t.org_id, User.is_active.is_(True))).all()
        assert {n.user_id for n in notes} == set(users)  # a watched competitor bid: everyone hears

        # same winner again (a re-check of the same page): nobody is told twice
        before = len(notes)
        save_scraped_results(db, t, rows, "https://example/r")
        assert len(db.scalars(select(Notification).where(Notification.link == f"/tenders/{t.id}?tab=results")).all()) == before
        assert notify_results(db, t, previous_winner="STG Watched Power") == 0
        db.commit()


def test_watch_competitor_via_api(client, admin):
    r = client.get("/competitors", params={"page_size": 1}, headers=admin)
    cid = r.json()["items"][0]["id"]
    assert client.patch(f"/competitors/{cid}", json={"watched": True}, headers=admin).status_code == 200
    assert client.get(f"/competitors/{cid}", headers=admin).json()["watched"] is True
    client.patch(f"/competitors/{cid}", json={"watched": False}, headers=admin)


def test_profile_api_round_trips_delivery_options(client, analyst):
    body = {"name": "STG api", "include_keywords": ["ups"], "send_times": ["18:20", "08:00"], "attach_documents": False, "result_alerts": False}
    r = client.post("/alerts/profiles", json=body, headers=analyst)
    assert r.status_code in (200, 201), r.text
    p = r.json()
    assert p["send_times"] == ["08:00", "18:15"] and p["attach_documents"] is False and p["result_alerts"] is False
    assert client.post("/alerts/profiles", json={**body, "send_times": ["25:00"]}, headers=analyst).status_code == 422
    client.delete(f"/alerts/profiles/{p['id']}", headers=analyst)


# ------------------------------------------------------------------ reverse auctions


def test_ra_result_page_parses():
    html = fx("result_ra_10262199.html")
    assert has_bid_details(html)
    res = parse_result_html(html)
    assert res.bid_number == "GEM/2026/R/783216" and res.has_financial
    assert [(r.rank, r.quoted_price) for r in res.rows[:2]] == [(1, 1840130.0), (2, 1854150.0)]
    assert res.rows[0].is_winner and res.rows[0].bidder_name == "M/S DELHI SURGICAL EMPORIUM"


def test_reverse_auction_is_noted_on_parent_once_and_its_result_replaces_the_bid_result(portal_id):
    with SessionLocal() as db:
        admin = _admin(db)
        p = db.get(SourcePortal, portal_id)
        t = _tender(db, portal_id, "RA1")
        db.add(BidTracking(org_id=t.org_id, tender_id=t.id, stage="bid_submitted", owner_user_id=admin.id))
        db.flush()
        end = datetime.now(IST) - timedelta(hours=3)
        assert record_reverse_auction(db, p, "GEM/STG/RA1", "GEM/2026/R/783216", "10262199", end - timedelta(hours=4), end) is t
        assert record_reverse_auction(db, p, "GEM/STG/RA1", "GEM/2026/R/783216", "10262199", None, end) is t  # seen again
        assert record_reverse_auction(db, p, "GEM/STG/NOPE", "GEM/2026/R/1", "1", None, end) is None
        corr = db.scalars(select(Corrigendum).where(Corrigendum.tender_id == t.id)).all()
        assert len(corr) == 1 and corr[0].title.startswith("Reverse auction GEM/2026/R/783216")
        assert t.ra_portal_id == "10262199" and t.ra_end_at == end
        assert db.scalar(select(Notification).where(Notification.user_id == admin.id, Notification.kind == "corrigendum", Notification.link == f"/tenders/{t.id}"))
        save_scraped_results(db, t, [{"bidder_name": "STG Bid L1", "rank": 1, "quoted_price": 2_000_000.0, "technical_status": "qualified"}], "x")
        db.commit()

        class RaGem:
            requests = 0

            def get(self, url):
                assert url.endswith("/getBidResultView/10262199")
                return 200, "text/html", fx("result_ra_10262199.html").encode()

        log = crawl_gem.RunLog()
        crawl_gem.fetch_ra_results(db, p, RaGem(), log)
        db.refresh(t)
        rows = db.execute(select(Bidder.name, BidResult.rank, BidResult.quoted_price).join(Bidder).where(BidResult.tender_id == t.id).order_by(BidResult.rank)).all()
        assert rows[0][0] == "M/S DELHI SURGICAL EMPORIUM" and float(rows[0][2]) == 1840130.0
        assert "STG Bid L1" not in [r[0] for r in rows] and t.ra_result_at is not None
        assert "1 final RA result(s) saved" in log.text
        db.commit()


# ------------------------------------------------------------------ Apify fallback


def test_apify_items_map_to_bids():
    raw = {"b_id": [5], "b_bid_number": ["GEM/2026/B/5"], "b_bid_type": [1], "b_category_name": ["Online UPS"]}
    assert item_to_bid(raw).bid_number == "GEM/2026/B/5"
    flat = item_to_bid({"bidNumber": "gem/2026/b/77", "title": "Lithium battery", "endDate": "30-12-2026 5:00 PM",
                        "url": "https://bidplus.gem.gov.in/showbidDocument/77001", "ministry": "Ministry of Power"})
    assert flat.bid_number == "GEM/2026/B/77" and flat.b_id == "77001" and flat.kind == "bid"
    assert flat.bid_end_at == datetime(2026, 12, 30, 17, 0, tzinfo=IST) and flat.ministry == "Ministry of Power"
    assert item_to_bid({"text": "see GEM/2026/R/9 for details", "parentBidNumber": "GEM/2026/B/1"}).kind == "ra"
    assert item_to_bid({"title": "no bid number"}) is None
    cfg = ApifyConfig(token="t", actor="a/b", mode="fallback", max_items=7, input_template='{"q": {{terms}}, "n": "{{max_items}}"}')
    assert build_input(cfg, ["ups"]) == {"q": ["ups"], "n": 7}
    assert build_input(ApifyConfig("t", "a"), ["ups"])["maxItems"] == 200
    assert not ApifyConfig("t", "a", mode="off").enabled and ApifyConfig("t", "a", mode="only").enabled


def test_apify_fallback_runs_when_our_gem_fetch_fails(portal_id, monkeypatch):
    class DownGem:
        def __enter__(self):
            raise crawl_gem.GemError("GeM blocked us")

        def __exit__(self, *a):
            return None

    items = [{"bidNumber": "GEM/2099/B/9001", "title": "Online UPS 20 kVA", "url": "https://bidplus.gem.gov.in/showbidDocument/9001",
              "endDate": (datetime.now(IST) + timedelta(days=6)).strftime("%d-%m-%Y %H:%M")},
             {"bidNumber": "GEM/2099/B/9002", "title": "Office chairs"}]
    calls: list[dict] = []
    monkeypatch.setattr(crawl_gem, "GemClient", DownGem)
    monkeypatch.setattr(crawl_gem, "apify_config", lambda db, org: ApifyConfig("tok", "me/gem", mode="fallback", max_items=50))
    monkeypatch.setattr(crawl_gem, "run_actor", lambda cfg, inp: calls.append(inp) or items)
    with SessionLocal() as db:
        cr = crawl_gem.run(db, portal_id, steps=("bids",))
        assert cr.status == "partial", cr.log
        assert "trying the Apify fallback" in cr.log and calls and calls[0]["maxItems"] == 50
        refs = set(db.scalars(select(Tender.ref_no).where(Tender.ref_no.like("GEM/2099/B/900%"))))
        assert refs == {"GEM/2099/B/9001"}
        t = db.scalar(select(Tender).where(Tender.ref_no == "GEM/2099/B/9001"))
        assert t.portal_tender_id == "9001" and t.status == "open"
        from app.models import CrawlRun

        db.execute(delete(CrawlRun).where(CrawlRun.id == cr.id))
        db.commit()


def test_apify_settings_are_stored_with_encrypted_token(client, admin):
    r = client.patch("/settings/integrations", json={"apify_token": "apify_api_TESTTOKEN123", "apify_gem_actor": "me/gem", "apify_gem_mode": "fallback"}, headers=admin)
    assert r.status_code == 200, r.text
    assert '"apify_token_set":true' in r.text.replace(" ", "") and "TESTTOKEN" not in r.text
    with SessionLocal() as db:
        org = db.scalar(select(User.org_id).where(User.email == "admin@enertech.demo"))
        cfg = crawl_gem.apify_config(db, org)
        assert cfg.token == "apify_api_TESTTOKEN123" and cfg.enabled
        settings_store.update(db, org, "integrations", {"apify_token": "", "apify_gem_actor": "", "apify_gem_mode": "off"})
        db.commit()
