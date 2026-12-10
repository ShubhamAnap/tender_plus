"""Phase 1 GeM: parsers (saved real pages, personal data removed), ingest rules and the crawl loop with a fake GeM."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import Bidder, BidResult, BidTracking, Corrigendum, CrawlRun, Notification, Organisation, SourcePortal, Tender, User
from app.scrapers.gem_parse import bid_from_doc, gem_datetime, parse_bid_pdf_text, parse_result_html
from app.services import crawl_gem
from app.services.india import canonical_state, state_from_pin, state_in_text
from app.services.ingest import ensure_portals, save_scraped_results, upsert_tender
from app.services.relevance import score_text

FX = Path(__file__).parent / "fixtures" / "gem"


def fx(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------ parsers


def test_gem_dates_are_ist_wall_clock():
    d = gem_datetime("2026-12-12T11:00:00Z")
    assert d == datetime(2026, 12, 12, 11, 0, tzinfo=IST)  # GeM's 'Z' is really IST
    assert gem_datetime("") is None and gem_datetime("junk") is None


def test_bid_from_search_row():
    docs = json.loads(fx("search_ups.json"))["response"]["response"]["docs"]
    bids = [bid_from_doc(d) for d in docs]
    ra = next(b for b in bids if b.bid_number == "GEM/2026/R/786053")
    assert ra.kind == "ra" and ra.parent_bid_number == "GEM/2026/B/8172441" and ra.category == "services"
    assert ra.ministry == "Ministry of Defence" and ra.bid_end_at == datetime(2026, 12, 12, 11, 0, tzinfo=IST)
    assert all(b.kind in ("bid", "ra", "direct_ra") for b in bids)
    plain = [bid_from_doc(d) for d in json.loads(fx("search_bids.json"))]
    assert plain and all(b.kind == "bid" and b.bid_number.startswith("GEM/2026/B/") for b in plain)
    assert plain[0].doc_url == f"https://bidplus.gem.gov.in/showbidDocument/{plain[0].b_id}"
    assert plain[0].category == "services" and plain[0].ministry == "Ministry of Power" and plain[0].department is None


def test_bid_pdf_with_emd_turnover_and_surety():
    d = parse_bid_pdf_text(fx("bid_text_emd.txt"))
    assert d["bid_number"] == "GEM/2026/B/8338806"
    assert d["emd_amount"] == Decimal("34845.00")
    assert d["turnover_req"] == Decimal("500000.00") and d["oem_turnover_req"] == Decimal("3000000.00")
    assert d["experience_years"] == 3 and d["quantity"] == 129 and d["bid_validity_days"] == 180
    assert d["bid_end_at"] == datetime(2026, 12, 30, 17, 0, tzinfo=IST)
    assert d["bid_open_at"] == datetime(2026, 12, 31, 17, 0, tzinfo=IST)
    assert d["surety_bond"] is True
    assert d["state"] == "Maharashtra"  # consignee in Aurangabad (PIN 431…)


def test_bid_pdf_state_buyer_and_no_emd():
    d = parse_bid_pdf_text(fx("bid_text_state.txt"))
    assert d["ministry"] == "Maharashtra" and d["state"] == "Maharashtra"
    assert d["emd_amount"] == Decimal("0.00")  # "EMD Detail / Required: No"
    assert d["organisation"] is None  # GeM placeholder "N/a"
    assert "Solar Photovoltaic" in (d["item_category"] or "")


def test_bid_pdf_estimated_value_and_pin_state():
    d = parse_bid_pdf_text(fx("bid_text_value.txt"))
    assert d["tender_value"] == Decimal("1610640.00")
    assert d["department"] is None  # "Na"
    assert d["organisation"] == "Ntpc Green Energy Limited"
    assert d["state"] == "Rajasthan"  # Fatehgarh plant, PIN 345…


def test_result_page_ranks_prices_and_disqualified():
    r = parse_result_html(fx("result_8263779.html"))
    assert r.bid_number == "GEM/2026/B/8263779" and r.has_financial and r.has_technical
    got = [(x.rank, x.bidder_name, x.quoted_price, x.technical_status) for x in r.rows]
    assert got == [
        (1, "K.M TECHNOLOGIES", 458000.0, "qualified"),
        (2, "Hind Digital Solutions", 500000.0, "qualified"),
        (None, "SUPRA HI TECH ELECTRO EQUIPMENTS PVT LTD", None, "disqualified"),
    ]


def test_result_page_before_financial_opening():
    html = fx("result_8263779.html")
    cut = html[: html.index("FINANCIAL EVALUATION")]
    r = parse_result_html(cut)
    assert r.has_technical and not r.has_financial and all(x.rank is None for x in r.rows)


def test_states():
    assert state_from_pin("834001") == "Jharkhand" and state_from_pin("226010") == "Uttar Pradesh"
    assert state_from_pin("500032") == "Telangana" and state_from_pin("403001") == "Goa" and state_from_pin("12345") is None
    assert canonical_state("KERALA") == "Kerala" and canonical_state("Ministry Of Power") is None
    assert state_in_text("Stores, Kolkata") == "West Bengal" and state_in_text("Near Ranchi, Jharkhand") == "Jharkhand"


def test_relevance_scales_down_long_item_lists():
    pure, _ = score_text("Inverter (V2)", None)
    mixed, tags = score_text("plastic chair,water purifier,water cooler,dust bin,inverter,tent cooler", None)
    assert pure >= 70 and 0 < mixed < 40 and tags == ["Inverter"]
    ups, _ = score_text("SUPPLY & INSTALLATION OF 15 KVA UPS,SUPPLY & INSTALLATION OF 65 AH, 12V SMF-VRLA BATTERIES", None)
    assert ups >= 90


# ------------------------------------------------------------------ ingest + crawl (database)


@pytest.fixture()
def gem_portal(client):
    with SessionLocal() as db:
        portals = ensure_portals(db)
        db.commit()
        p = portals["gem"]
        yield p.id
        # leave the shared test DB as we found it
        ids = select(Tender.id).where(Tender.portal_id == p.id, Tender.ref_no.like("GEM/TEST/%"))
        db.execute(delete(Notification).where(Notification.link.like("/tenders/%"), Notification.title.like("%TEST%")))
        db.execute(delete(BidTracking).where(BidTracking.tender_id.in_(ids)))
        db.execute(delete(BidResult).where(BidResult.tender_id.in_(ids)))
        db.execute(delete(Corrigendum).where(Corrigendum.tender_id.in_(ids)))
        db.execute(delete(Tender).where(Tender.portal_id == p.id, Tender.ref_no.like("GEM/TEST/%")))
        db.execute(delete(CrawlRun).where(CrawlRun.portal_id == p.id, CrawlRun.is_demo.is_(False)))
        db.commit()


def test_ensure_portals_is_idempotent(gem_portal):
    with SessionLocal() as db:
        a = ensure_portals(db)
        b = ensure_portals(db)
        assert a.keys() == b.keys() and "gem" in a and a["gem"].id == b["gem"].id


def test_upsert_records_deadline_change_as_corrigendum_and_never_downgrades_awarded(gem_portal):
    with SessionLocal() as db:
        p = db.get(SourcePortal, gem_portal)
        end = datetime.now(IST) + timedelta(days=5)
        t, created, _ = upsert_tender(db, p, "T-1", {"ref_no": "GEM/TEST/1", "title": "Online UPS 10 kVA", "bid_end_at": end, "status": "open"})
        assert created
        admin = db.scalar(select(User).where(User.email == "admin@enertech.demo"))
        db.add(BidTracking(org_id=t.org_id, tender_id=t.id, stage="reviewing", owner_user_id=admin.id))
        db.flush()
        t, created, changes = upsert_tender(db, p, "T-1", {"bid_end_at": end + timedelta(days=3), "title": "Online UPS 10 kVA"})
        assert not created and [c["field"] for c in changes] == ["Bid end date"]
        assert db.scalar(select(Corrigendum).where(Corrigendum.tender_id == t.id)) is not None
        assert db.scalar(select(Notification).where(Notification.user_id == admin.id, Notification.kind == "corrigendum", Notification.link == f"/tenders/{t.id}"))
        t.status = "awarded"
        db.flush()
        upsert_tender(db, p, "T-1", {"status": "closed"})
        assert t.status == "awarded"
        db.commit()


def test_scraped_results_mark_our_company_and_award(gem_portal):
    with SessionLocal() as db:
        p = db.get(SourcePortal, gem_portal)
        t, _, _ = upsert_tender(db, p, "T-2", {"ref_no": "GEM/TEST/2", "title": "Online UPS", "status": "closed",
                                               "bid_end_at": datetime.now(IST) - timedelta(days=3)})
        from app.services import settings_store

        company = settings_store.get_raw(db, t.org_id, "company")["company_name"]
        n = save_scraped_results(db, t, [
            {"bidder_name": "Rival Power Systems", "rank": 1, "quoted_price": 100000.0, "technical_status": "qualified"},
            {"bidder_name": company, "rank": 2, "quoted_price": 104000.0, "technical_status": "qualified"},
        ], "https://bidplus.gem.gov.in/bidding/bid/getBidResultView/T-2")
        db.commit()
        assert n == 2 and t.status == "awarded"
        ours = db.scalar(select(Bidder).join(BidResult, BidResult.bidder_id == Bidder.id).where(BidResult.tender_id == t.id, BidResult.rank == 2))
        assert ours.is_us
        win = db.scalar(select(BidResult).where(BidResult.tender_id == t.id, BidResult.rank == 1))
        assert win.is_winner and win.awarded_value == Decimal("100000.00") and win.source == "scraped"


class FakeGem:
    """Stands in for GemClient: serves the saved search page, one bid PDF and one result page."""

    def __init__(self) -> None:
        self.requests = 0
        docs = json.loads(fx("search_ups.json"))["response"]["response"]["docs"]
        relevant = {**docs[0], "b_id": [990001], "b_bid_number": ["GEM/TEST/990001"], "b_bid_type": [1],
                    "b_category_name": ["Online UPS 10 KVA With Battery"], "bd_category_name": ["Online UPS 10 KVA With Battery"]}
        noise = {**docs[0], "b_id": [990002], "b_bid_number": ["GEM/TEST/990002"], "b_bid_type": [1],
                 "b_category_name": ["Office chair, steel almirah"], "bd_category_name": ["Office chair"]}
        ra = {**docs[0], "b_id": [990003], "b_bid_number": ["GEM/TEST/990003"], "b_bid_type": [2]}
        future = (datetime.now(IST) + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for d in (relevant, noise, ra):
            d["final_end_date_sort"] = [future]
            d["b_status"] = [1]
        self.docs = [relevant, noise, ra]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def search(self, term, status="ongoing_bids", page=1, sort=""):
        self.requests += 1
        if "-" in term:
            raise AssertionError("hyphenated search text must not reach GeM")
        return {"total": 3, "docs": self.docs if page == 1 and term.lower() == "ups" else []}

    def get(self, url):
        self.requests += 1
        if "showbidDocument" in url:
            return 404, "text/html", b""
        return 200, "text/html", fx("result_8263779.html").encode()


def test_crawl_saves_only_relevant_bids(gem_portal, monkeypatch):
    monkeypatch.setattr(crawl_gem, "GemClient", FakeGem)
    with SessionLocal() as db:
        cr = crawl_gem.run(db, gem_portal, steps=("bids",))
        assert cr.status == "success", cr.log
        refs = set(db.scalars(select(Tender.ref_no).where(Tender.portal_id == gem_portal, Tender.ref_no.like("GEM/TEST/99%"))))
        assert refs == {"GEM/TEST/990001"}  # the chair bid is not relevant; the RA belongs to its parent bid
        t = db.scalar(select(Tender).where(Tender.ref_no == "GEM/TEST/990001"))
        assert t.relevance_score >= 70 and t.status == "open" and t.source_url.endswith("/990001")
        assert t.buyer is not None and isinstance(t.buyer, Organisation)
        portal = db.get(SourcePortal, gem_portal)
        assert portal.health == "ok" and portal.last_status == "success"
        assert "'UPS'" in cr.log


def test_search_terms_drop_hyphens_and_duplicates():
    terms = crawl_gem.search_terms({"products": [{"term": "Solar", "synonyms": ["off-grid", "Off grid", "pv", "solar"]}]})
    assert terms == ["Solar", "off grid"]


def test_run_now_queues_gem_and_skips_others(client, admin, monkeypatch, gem_portal):
    sent = []
    from app.workers import celery_app as ca

    monkeypatch.setattr(ca.celery_app, "send_task", lambda name, args: sent.append((name, args)))
    sources = client.get("/sources", headers=admin).json()
    gem = next(s for s in sources if s["code"] == "gem")
    r = client.post(f"/sources/{gem['id']}/run", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "queued" and sent and sent[0][0] == "crawl.portal"
    again = client.post(f"/sources/{gem['id']}/run", headers=admin).json()
    assert again["id"] == r.json()["id"] and len(sent) == 1  # one crawl at a time
    cppp = next(s for s in sources if s["code"] == "cppp")
    assert client.post(f"/sources/{cppp['id']}/run", headers=admin).json()["status"] == "skipped"
    with SessionLocal() as db:
        db.execute(delete(CrawlRun).where(CrawlRun.id == uuid.UUID(r.json()["id"])))
        db.commit()


def test_single_packet_result_l1_disqualified_and_labels_removed():
    r = parse_result_html(fx("result_single_packet_8288105.html"))
    assert r.bid_number == "GEM/2026/B/8288105" and r.has_financial
    assert [(x.rank, x.bidder_name, x.technical_status) for x in r.rows[:3]] == [
        (1, "UNIQUE SALES", "disqualified"),
        (2, "Apex Skyline Enterprises", "qualified"),  # "(MSE) ( MSE Social Category:OBC ) Under PMA" removed
        (3, "MAA AMBAY ENTERPRISES", "unknown"),  # "Not Evaluated"
    ]
    assert [x.bidder_name for x in r.rows if x.is_winner] == ["Apex Skyline Enterprises"]  # L1 was disqualified
