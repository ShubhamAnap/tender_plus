"""Phase 2: state NIC portals (new GePNIC JSON service) — parsing saved responses and the crawl with a fake portal."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import Corrigendum, CrawlRun, ExtractedFields, SourcePortal, Tender, TenderDocument
from app.scrapers.gepnic import GepnicError, money, nic_datetime, parse_details, row_to_tender
from app.services import crawl_gepnic
from app.services.ingest import ensure_portals

FX = Path(__file__).parent / "fixtures" / "gepnic"


def load(name: str) -> dict:
    return json.loads((FX / name).read_text(encoding="utf-8"))


def test_dates_and_money():
    assert nic_datetime("07-Dec-2026 04:00 PM") == datetime(2026, 12, 7, 16, 0, tzinfo=IST)
    assert nic_datetime("NA") is None and nic_datetime(None) is None
    assert money("26,000") == Decimal("26000") and money("NA") is None and money("3,540") == Decimal("3540")


def test_list_rows():
    rows = load("latest.json")["frontEndLatestActiveTendersList"]
    t = row_to_tender(rows[0])
    assert t.tender_id == "2026_DVVNL_1189526_2" and t.title == "Steel Fabrication Work at Store Center"
    assert t.bid_end_at == datetime(2026, 12, 21, 14, 0, tzinfo=IST) and t.informative
    assert t.org == "Dakshinanchal Vidyut Vitran Nigam Ltd." and t.ref_no == "ESC/A/T-07 (2026-27)"
    numbers_only = [row_to_tender(r) for r in rows if r["tenderTitle"].strip().startswith("EDCA")]
    assert numbers_only and not numbers_only[0].informative  # judged on the work description instead


def test_details():
    d = parse_details(load("detail.json"), "Uttar Pradesh")
    assert d.emd_amount == Decimal("26000") and d.doc_fee == Decimal("3540") and d.tender_value is None
    assert d.category == "works" and d.tender_type == "open" and d.product_category == "Electrical Works"
    assert d.bid_end_at == datetime(2026, 12, 21, 14, 0, tzinfo=IST) and d.bid_open_at == datetime(2026, 12, 21, 16, 0, tzinfo=IST)
    assert d.pincode == "282007" and d.state == "Uttar Pradesh" and d.location == "DVVNL Agra"
    assert d.bid_validity_days == 180 and d.period_of_work_days == 365 and not d.emd_exempt
    kinds = {x["kind"] for x in d.documents}
    assert "nit" in kinds and "boq" in kinds


class FakeNic:
    """Two organisations; one relevant tender by title, one by description, the rest not relevant."""

    def __init__(self, base_url: str) -> None:
        self.requests = 0
        self.base = base_url.rstrip("/")
        rows = load("latest.json")["frontEndLatestActiveTendersList"]
        future = (datetime.now(IST) + timedelta(days=8)).strftime("%d-%b-%Y %I:%M %p")
        solar = copy.deepcopy(rows[0]) | {"tenderId": "2099_TEST_1_1", "workItemId": "W1", "tenderTitle": "Supply of Online UPS 10 KVA with battery"}
        coded = copy.deepcopy(rows[3]) | {"tenderId": "2099_TEST_2_1", "workItemId": "W2", "tenderTitle": "EDCA-99/2099"}
        noise = copy.deepcopy(rows[1]) | {"tenderId": "2099_TEST_3_1", "workItemId": "W3"}
        for r in (solar, coded, noise):
            r["closingDate"] = future
        self.pages = {"Org A": [solar, noise], "Org B": [coded]}
        self.detail_calls: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def organisations(self):
        self.requests += 1
        return ["Org A", "Org B", "Org Broken"]

    def latest(self, org, offset=0):
        self.requests += 1
        if org == "Org Broken":
            raise GepnicError("HTTP 500")
        rows = self.pages[org] if offset == 0 else []
        return len(self.pages[org]), rows

    def details(self, wid):
        self.requests += 1
        self.detail_calls.append(wid)
        d = load("detail.json")
        if wid == "W2":
            d["tenderOtherInfo"]["tenderWorkItemDetails"]["workDescription"] = "Supply and installation of solar inverter and lithium battery"
        if wid == "W3":
            d["tenderOtherInfo"]["tenderWorkItemDetails"]["workDescription"] = "Carriage of material"
        return d

    def tender_url(self, wid):
        return f"{self.base}/#/FrontEndTenderDetailsExternal?tnid={wid}"


@pytest.fixture()
def nic_portal(client):
    with SessionLocal() as db:
        p = ensure_portals(db)["up_nic"]
        p.config = {}
        db.commit()
        yield p.id
        ids = select(Tender.id).where(Tender.portal_id == p.id, Tender.ref_no.like("2099_TEST_%"))
        for m in (TenderDocument, Corrigendum, ExtractedFields):
            db.execute(delete(m).where(m.tender_id.in_(ids)))
        db.execute(delete(Tender).where(Tender.portal_id == p.id, Tender.ref_no.like("2099_TEST_%")))
        db.execute(delete(CrawlRun).where(CrawlRun.portal_id == p.id))
        p = db.get(SourcePortal, p.id)
        p.config = {}
        db.commit()


def test_crawl_stores_relevant_tenders_with_details(nic_portal):
    fakes: list[FakeNic] = []

    def factory(base):
        f = FakeNic(base)
        fakes.append(f)
        return f

    with SessionLocal() as db:
        cr = crawl_gepnic.run(db, nic_portal, client_factory=factory)
        assert cr.status == "success", cr.log
        assert "'Org Broken': skipped" in cr.log and cr.errors == 1
        refs = set(db.scalars(select(Tender.ref_no).where(Tender.portal_id == nic_portal, Tender.ref_no.like("2099_TEST_%"))))
        assert refs == {"2099_TEST_1_1", "2099_TEST_2_1"}  # UPS by title, the coded one by its description
        t = db.scalar(select(Tender).where(Tender.ref_no == "2099_TEST_1_1"))
        assert t.emd_amount == Decimal("26000") and t.doc_fee == Decimal("3540") and t.category == "works"
        assert t.state == "Uttar Pradesh" and t.source_url.endswith("tnid=W1") and t.status == "open"
        assert t.buyer is not None and t.buyer.name == "Dakshinanchal Vidyut Vitran Nigam Ltd."
        assert {d.kind for d in t.documents} >= {"nit", "boq"}
        assert db.scalar(select(ExtractedFields.model).where(ExtractedFields.tender_id == t.id)) == "gepnic-portal"
        # W2 was read once while judging it (no second detail call), W3 is remembered as not relevant
        assert fakes[0].detail_calls.count("W2") == 1
        portal = db.get(SourcePortal, nic_portal)
        assert "2099_TEST_3_1" in portal.config["not_relevant"] and portal.health == "ok"

        cr2 = crawl_gepnic.run(db, nic_portal, client_factory=factory)
        assert cr2.status == "success" and cr2.items_new == 0
        assert "W3" not in fakes[1].detail_calls and "W1" not in fakes[1].detail_calls  # nothing re-read


# ------------------------------------------------------------------ crawl safety (pause, stop, back-off, daily cap)


from app.models import Notification, User  # noqa: E402
from app.services import crawl_guard, settings_store  # noqa: E402


class CountingNic(FakeNic):
    """Calls the guard on every request, like the real clients."""

    on_request = None

    def _hit(self):
        self.requests += 1
        if self.on_request:
            self.on_request()

    def organisations(self):
        self._hit()
        return ["Org A", "Org B"]

    def latest(self, org, offset=0):
        self._hit()
        return len(self.pages[org]), self.pages[org] if offset == 0 else []

    def details(self, wid):
        self._hit()
        return super().details(wid)


def _org(db):
    return db.scalar(select(User.org_id).where(User.email == "admin@enertech.demo"))


def test_pause_skips_runs_and_resume_allows_them(nic_portal, client, manager):
    assert client.post("/sources/scraping/pause", headers=manager).json()["paused"] is True
    with SessionLocal() as db:
        cr = crawl_gepnic.run(db, nic_portal, client_factory=CountingNic)
        assert cr.status == "skipped" and "Scraping is paused by manager@enertech.demo" in cr.log
    r = client.post(f"/sources/{nic_portal}/run", headers=manager).json()
    assert r["status"] == "skipped" and "paused" in r["log"]
    assert client.post("/sources/scraping/resume", headers=manager).json()["paused"] is False
    with SessionLocal() as db:
        assert crawl_gepnic.run(db, nic_portal, client_factory=CountingNic).status == "success"


def test_daily_cap_stops_a_run_and_blocks_the_next(nic_portal, monkeypatch):
    with SessionLocal() as db:
        org = _org(db)
        settings_store.update(db, org, "scraping", {"daily_request_cap": 100})
        p = db.get(SourcePortal, nic_portal)
        p.config = {"requests_day": datetime.now(IST).date().isoformat(), "requests_today": 98}
        db.commit()
        cr = crawl_gepnic.run(db, nic_portal, client_factory=CountingNic)
        assert cr.status in ("partial", "stopped") and "daily limit of 100 requests reached" in cr.log
        p = db.get(SourcePortal, nic_portal)
        assert crawl_guard.requests_today(p) >= 100
        assert "limit of 100 requests" in crawl_guard.why_not_run(db, p)
        settings_store.update(db, org, "scraping", {"daily_request_cap": 3000})
        db.commit()


def test_block_starts_a_six_hour_back_off_and_alerts_admins(nic_portal):
    class Refusing(CountingNic):
        def latest(self, org, offset=0):
            raise crawl_guard.CrawlBlocked("https://etender.up.nic.in answered HTTP 429")

    with SessionLocal() as db:
        cr = crawl_gepnic.run(db, nic_portal, client_factory=Refusing)
        assert cr.status == "failed" and "backing off for 6 hours" in cr.log
        p = db.get(SourcePortal, nic_portal)
        until = crawl_guard.cooldown_until(p)
        assert until and timedelta(hours=5) < until - datetime.now(IST) <= timedelta(hours=6) and p.health == "down"
        assert "cooling down" in crawl_guard.why_not_run(db, p)
        note = db.scalar(select(Notification).where(Notification.title.like(f"{p.name}: paused for 6 hours")))
        assert note is not None and "HTTP 429" in note.body
        db.execute(delete(Notification).where(Notification.link == "/sources"))
        db.commit()


def test_stop_button_stops_a_running_crawl(nic_portal, client, manager):
    class Slow(CountingNic):
        def latest(self, org, offset=0):
            for _ in range(crawl_guard.STOP_CHECK_EVERY):  # enough requests for the guard to look at the Stop flag
                self._hit()
            return super().latest(org, offset)

    with SessionLocal() as db:
        run = CrawlRun(org_id=_org(db), portal_id=nic_portal, started_at=datetime.now(IST), status="queued", log="", is_demo=False)
        db.add(run)
        db.commit()
        run_id = run.id
    assert client.post(f"/sources/{nic_portal}/stop", headers=manager).json()["status"] == "stopped"  # still queued: stops at once
    with SessionLocal() as db:
        assert crawl_gepnic.run(db, nic_portal, run_id, client_factory=Slow).status == "stopped"
        run = CrawlRun(org_id=_org(db), portal_id=nic_portal, started_at=datetime.now(IST), status="stopping", log="", is_demo=False)
        db.add(run)
        db.commit()
        # a crawl already running sees "stopping" within 20 requests
        g = crawl_guard.Guard(db, db.get(SourcePortal, nic_portal), run.id)
        with pytest.raises(crawl_guard.CrawlStopped):
            for _ in range(crawl_guard.STOP_CHECK_EVERY):
                g()
