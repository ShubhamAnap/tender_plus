"""Phase 3 step 3: pre-qualification criteria vs the company profile."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import AppSetting, ExtractedFields, Tender
from app.services import settings_store
from app.services.eligibility import evaluate
from app.services.ingest import ensure_portals

NOW = datetime(2026, 12, 10, tzinfo=IST)
COMPANY = {
    "turnover_per_year": [{"year": "2023-24", "amount": 40_00_000}, {"year": "2024-25", "amount": 60_00_000}, {"year": "2025-26", "amount": 80_00_000}],
    "years_in_business": 8, "msme_registered": True, "net_worth": 25_00_000,
    "certifications": ["ISO 9001:2015", "BIS (IS 16242)"], "registrations": ["GST", "Udyam"], "oem_authorisations": ["Exide"],
    "past_orders": [{"title": "Online UPS 20 kVA, UPPCL", "value": 30_00_000, "year": 2024},
                    {"title": "UPS AMC", "value": 5_00_000, "year": 2023}, {"title": "Old order", "value": 90_00_000, "year": 2012}],
}


def ef_with(pq):
    return ExtractedFields(clauses={"pq": pq}, page_refs={})


def c(text, category, **kw):
    return {"text": text, "category": category, "amount": None, "years": None, "count": None, "item": None, "page": 3,
            "document": "NIT.pdf", "unconfirmed": False, **kw}


def statuses(e):
    return [x.status for x in e.criteria]


def test_rules():
    e = evaluate(ef_with([
        c("Average turnover ₹50 lakh in last 3 years", "turnover", amount=50_00_000, years=3),      # avg 60 lakh → meet
        c("Turnover ₹1 Cr in any one of last 3 years", "turnover", amount=1_00_00_000, years=3),   # best 80 lakh → fail
        c("Positive net worth", "net_worth"),                                                        # meet
        c("5 years in business", "experience_years", years=5),                                       # meet
        c("2 similar orders of ₹25 lakh each in last 7 years", "similar_work", amount=25_00_000, count=2, years=7),  # only 1 → fail
        c("ISO 9001 certificate", "certification", item="ISO 9001"),                                 # meet
        c("Valid electrical contractor licence", "registration", item="Electrical contractor licence"),  # unsure
        c("OEM authorisation from Exide", "oem", item="Exide"),                                      # meet
        c("Bidder must be an MSE", "msme"),                                                          # meet
        c("Affidavit of non-blacklisting", "other"),                                                 # unsure
    ]), COMPANY, NOW)
    assert statuses(e) == ["meet", "fail", "meet", "meet", "fail", "meet", "unsure", "meet", "meet", "unsure"]
    assert e.overall == "not_eligible" and e.counts == {"meet": 6, "fail": 2, "unsure": 2}
    assert e.criteria[0].yours == "Average of 3 year(s): ₹60 lakh"
    assert "1 order(s) of ₹25 lakh+ since 2019" == e.criteria[4].yours


def test_empty_profile_lists_gaps_and_unconfirmed_amounts_need_a_check():
    e = evaluate(ef_with([c("Turnover ₹50 lakh", "turnover", amount=50_00_000), c("Similar work", "similar_work"),
                          c("MSE only", "msme")]), {}, NOW)
    assert e.overall == "check" and set(statuses(e)) == {"unsure"}
    assert e.profile_gaps == ["annual turnover (last 3 years)", "completed orders (value, year)", "MSME / Udyam status"]
    e2 = evaluate(ef_with([c("Turnover ₹50 lakh", "turnover", amount=50_00_000, unconfirmed=True)]), COMPANY, NOW)
    assert e2.criteria[0].status == "unsure" and "check the document" in e2.criteria[0].reason


def test_gem_fields_become_criteria():
    ef = ExtractedFields(turnover_req=Decimal("7000000"), experience_req="3 year(s) of past experience with similar supplies",
                         oem_required=True, page_refs={}, clauses={})
    e = evaluate(ef, COMPANY, NOW)
    assert e.source == "fields" and [x.category for x in e.criteria] == ["turnover", "similar_work", "oem"]
    assert e.criteria[0].status == "fail"  # 70 lakh needed, average 60 lakh
    assert evaluate(None, COMPANY, NOW).overall == "unknown"


@pytest.fixture()
def pq_tender(client):
    with SessionLocal() as db:
        portal = ensure_portals(db)["manual"]
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "company"))
        saved = dict(row.value) if row else None
        settings_store.update(db, portal.org_id, "company", COMPANY)
        t = Tender(org_id=portal.org_id, portal_id=portal.id, portal_tender_id="2099/PQ/1", ref_no="2099/PQ/1", title="PQ test", status="open",
                   is_demo=False)
        db.add(t)
        db.flush()
        db.add(ExtractedFields(org_id=t.org_id, tender_id=t.id, page_refs={}, boq_items=[], key_dates={}, is_demo=False,
                               clauses={"pq": [c("Average turnover ₹50 lakh", "turnover", amount=50_00_000, years=3)]}))
        db.commit()
        yield t.id
        db.execute(delete(Tender).where(Tender.id == t.id))
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "company"))
        if saved is None:
            db.delete(row)
        else:
            row.value = saved
        db.commit()


def test_endpoint(client, viewer, pq_tender):
    r = client.get(f"/tenders/{pq_tender}/eligibility", headers=viewer)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["overall"] == "eligible" and body["source"] == "ai" and body["criteria"][0]["page"] == 3
