"""Agency websites (Phase 2): JREDA / SECI tables, UPNEDA page method, custom selectors, crawl rules."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import CrawlRun, SourcePortal, Tender, TenderDocument
from app.scrapers.html_list import day_first_date, parse_table, parse_upneda, parse_with_selectors
from app.services import crawl_html
from app.services.ingest import IMPLEMENTED_FAMILIES, ensure_portals

FIX = Path(__file__).parent / "fixtures" / "agency"


def test_dates():
    assert day_first_date("10-09-2026") == datetime(2026, 9, 10, tzinfo=IST)
    assert day_first_date("07/12/2026", end_of_day=True) == datetime(2026, 12, 7, 23, 59, tzinfo=IST)
    assert day_first_date("21-Dec-2026 02:00 PM") == datetime(2026, 12, 21, 14, 0, tzinfo=IST)
    assert day_first_date("—") is None


def test_jreda_table():
    rows = parse_table((FIX / "jreda.html").read_text(encoding="utf-8"), "https://jreda.com/Tender_c")
    assert len(rows) == 10
    r = rows[0]
    assert r.ref_no == "18/JREDA/GCRT/IT/26-27" and r.title.startswith("RFP for Selection of Agency")
    assert r.published_at == datetime(2026, 9, 10, tzinfo=IST) and r.bid_end_at == datetime(2026, 9, 28, 23, 59, tzinfo=IST)
    assert r.link and r.link.startswith("https://jreda.com/")


def test_seci_table_keeps_the_gem_number():
    rows = parse_table((FIX / "seci.html").read_text(encoding="utf-8"), "https://www.seci.co.in/tenders")
    assert rows[0].ref_no == "SECI000300" and rows[0].other_refs == ("GEM/2026/B/8360108",)
    assert rows[0].published_at is not None and rows[0].bid_end_at is not None
    assert rows[0].link and rows[0].link.startswith("https://www.seci.co.in/tender-details/")


def test_upneda_page_method():
    rows = parse_upneda(json.loads((FIX / "upneda.json").read_text(encoding="utf-8")))
    assert len(rows) == 5
    r = rows[1]
    assert r.ref_no == "Bid no- 01/UPNEDA/Dujana/MSV/2026-27" and "Model Solar Village" in r.title
    assert r.bid_end_at == datetime(2026, 12, 10, 18, 0, tzinfo=IST)
    assert r.link and r.link.endswith(".pdf") and " " not in r.link


def test_custom_selectors():
    html = """<ul><li class=t><a href="/n/1">Supply of 10 kVA online UPS</a><span class=d>21/12/2026</span><b>NIT-7</b></li></ul>"""
    rows = parse_with_selectors(html, "https://example.org/tenders", {"row": "li.t", "title": "a", "link": "a", "deadline": ".d", "ref_no": "b"})
    assert rows[0].link == "https://example.org/n/1" and rows[0].ref_no == "NIT-7"
    assert rows[0].bid_end_at == datetime(2026, 12, 21, 23, 59, tzinfo=IST)


# ------------------------------------------------------------------ crawl


def _d(days: int) -> str:
    return (datetime.now(IST) + timedelta(days=days)).strftime("%d-%m-%Y")


class FakeSite:
    """SECI-style table: a relevant open tender, an irrelevant one, a closed one and one already held from GeM."""

    def __init__(self, base: str) -> None:
        self.on_request = None
        self.gets = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def get(self, url: str) -> str:
        self.gets += 1
        if self.on_request:
            self.on_request()
        rows = [
            ("2099/TEST/1", "", "Supply and installation of online UPS 10 kVA with battery bank", _d(-5), _d(10)),
            ("2099/TEST/2", "", "Hiring of light motor vehicles", _d(-5), _d(10)),
            ("2099/TEST/3", "", "Supply of online UPS 5 kVA", _d(-40), _d(-1)),
            ("2099/TEST/4", "GEM/2099/B/424242", "Supply of lithium battery energy storage system", _d(-2), _d(20)),
        ]
        trs = "".join(f"<tr><td>{i}</td><td>{a}</td><td>{g}</td><td><a href='/t/{i}'>{t}</a></td><td>{p}</td><td>{e}</td></tr>"
                      for i, (a, g, t, p, e) in enumerate(rows, 1))
        return ("<table><tr><th>S No.</th><th>Tender Ref No.</th><th>GeM Tender No</th><th>Tender Title</th>"
                f"<th>Publication Date</th><th>Bid Submission Date</th></tr>{trs}</table>")


@pytest.fixture()
def seci_portal(client):
    with SessionLocal() as db:
        portals = ensure_portals(db)
        p, gem = portals["seci"], portals["gem"]
        p.config = {}
        held = Tender(org_id=gem.org_id, portal_id=gem.id, portal_tender_id="GEM/2099/B/424242", ref_no="GEM/2099/B/424242",
                      title="Lithium battery energy storage", status="open", is_demo=False)
        db.add(held)
        db.commit()
        yield p.id
        db.execute(delete(TenderDocument).where(TenderDocument.tender_id.in_(select(Tender.id).where(Tender.ref_no.like("2099/TEST/%")))))
        db.execute(delete(Tender).where(Tender.ref_no.like("2099/TEST/%") | (Tender.ref_no == "GEM/2099/B/424242")))
        db.execute(delete(CrawlRun).where(CrawlRun.portal_id == p.id))
        sp = db.get(SourcePortal, p.id)
        sp.config, sp.health = {}, "ok"
        db.commit()


def test_registry_points_at_the_list_pages(seci_portal):
    assert "html_list" in IMPLEMENTED_FAMILIES
    with SessionLocal() as db:
        assert db.get(SourcePortal, seci_portal).base_url == "https://www.seci.co.in/tenders"


def test_crawl_stores_only_open_relevant_new_tenders(seci_portal):
    with SessionLocal() as db:
        cr = crawl_html.run(db, seci_portal, client_factory=FakeSite)
        assert cr.status == "success", cr.log
        refs = set(db.scalars(select(Tender.ref_no).where(Tender.portal_id == seci_portal, Tender.ref_no.like("2099/TEST/%"))))
        assert refs == {"2099/TEST/1"}  # vehicles: not relevant; TEST/3: closed; TEST/4: already held from GeM
        assert "1 already held from GeM" in cr.log and "1 already closed" in cr.log
        t = db.scalar(select(Tender).where(Tender.ref_no == "2099/TEST/1"))
        assert t.status == "open" and t.source_url.endswith("/t/1") and t.relevance_score > 0
        assert t.buyer is not None and "SECI" in t.buyer.name

        cr2 = crawl_html.run(db, seci_portal, client_factory=FakeSite)
        assert cr2.items_new == 0 and cr2.items_updated == 1


def test_empty_page_is_a_failure_not_silence(seci_portal):
    class Empty(FakeSite):
        def get(self, url):
            return "<html><p>Under maintenance</p></html>"

    with SessionLocal() as db:
        cr = crawl_html.run(db, seci_portal, client_factory=Empty)
        assert cr.status == "failed" and "No tender rows" in cr.log
