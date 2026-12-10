"""Phase 3 step 2: AI key terms from document text (OpenAI faked with httpx.MockTransport)."""

from __future__ import annotations

import json
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import AiCall, AppSetting, ExtractedFields, Tender, TenderDocument
from app.services import ai_extract, documents, settings_store
from app.services.ingest import ensure_portals
from app.services.pdf import make_pdf

NIT = ["NOTICE INVITING TENDER", "Supply of 10 kVA online UPS - 12 Nos", "Earnest Money Deposit: Rs. 25,000/-",
       "Last date of submission: 21-12-2099 at 15:00 hours", "MSEs registered with NSIC are exempted from EMD."]
PQ = ["PRE-QUALIFICATION CRITERIA", "Average annual turnover of the last 3 years: Rs. 1.5 Lakh",
      "The bidder must have supplied similar UPS systems to a government buyer in the last 3 years.",
      "Warranty: 5 years comprehensive on site"]


def answer(**over):
    def f(v, ref):
        return {"value": v, "ref": ref}

    a = {k: f(None, None) for k in ai_extract.FIELDS}
    a.update(emd=f(25000, 1), turnover_req=f(150000, 2), tender_value=f(9900000, 1),  # value is NOT in the text
             experience_req=f("Similar UPS supplies to a government buyer in the last 3 years", 2), msme_exemption=f(True, 1),
             bid_end_at=f("2099-12-21 15:00", 1), warranty=f("5 years comprehensive on site", 2))
    a.update(pq_criteria=[{"text": "Average annual turnover Rs 1.5 lakh", "category": "turnover", "amount": 150000, "years": 3,
                           "count": None, "item": None, "ref": 2},
                          {"text": "Net worth Rs 10 lakh", "category": "net_worth", "amount": 1000000, "years": None,
                           "count": None, "item": None, "ref": 2}])  # 10 lakh is not on page 2
    a.update(boq_items=[{"item": "10 kVA online UPS", "qty": 12, "unit": "Nos", "ref": 1}],
             eligibility_summary="Bidders with ₹1.5 lakh turnover and similar UPS supplies.", confidence=0.9)
    a.update(over)
    return a


def fake_openai(body: dict, status: int = 200, calls: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(json.loads(request.content))
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "nope"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}],
                                         "usage": {"prompt_tokens": 12000, "completion_tokens": 800}})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _storage(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "documents_dir", str(tmp_path))


@pytest.fixture()
def ai_tender(client):
    with SessionLocal() as db:
        portal = ensure_portals(db)["manual"]
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "integrations"))
        saved = dict(row.value) if row else None
        settings_store.update(db, portal.org_id, "integrations", {"openai_api_key": "sk-test", "openai_model": "gpt-4.1-mini",
                                                                   "ai_monthly_budget_inr": 1000, "ai_auto_extract": True})
        t = Tender(org_id=portal.org_id, portal_id=portal.id, portal_tender_id="2099/AI/1", ref_no="2099/AI/1",
                   title="Supply of 10 kVA online UPS (AI test)", status="open", relevance_score=80, is_demo=False)
        db.add(t)
        db.flush()
        doc = TenderDocument(org_id=t.org_id, tender_id=t.id, name="NIT.pdf", kind="nit", is_demo=False)
        db.add(doc)
        documents.save_and_extract(db, doc, make_pdf([NIT, PQ]))
        db.commit()
        yield t.id
        db.execute(delete(AiCall).where(AiCall.tender_id == t.id))
        db.execute(delete(Tender).where(Tender.id == t.id))
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "integrations"))
        if saved is None:
            db.delete(row)
        else:
            row.value = saved
        db.commit()


def test_amounts_in_indian_formats():
    got = ai_extract.amounts_in("EMD Rs. 25,000/- ; turnover 1.5 Lakh ; value ₹ 2.4 crore ; fee 1180")
    assert {Decimal(25000), Decimal(150000), Decimal(24000000), Decimal(1180)} <= got


def test_extraction_with_page_refs_and_hallucination_guard(ai_tender):
    sent: list = []
    with SessionLocal() as db:
        t = db.get(Tender, ai_tender)
        ef = ai_extract.extract_tender(db, t, client=fake_openai(answer(), calls=sent))
        assert ef.emd == Decimal("25000") and ef.turnover_req == Decimal("150000") and ef.msme_exemption is True
        assert ef.page_refs["emd"] == 1 and ef.page_refs["turnover_req"] == 2
        assert ef.clauses["warranty"].startswith("5 years") and ef.clauses["sources"]["emd"]["document"] == "NIT.pdf"
        assert "tender_value" in ef.clauses["unconfirmed"] and ef.confidence < 0.9  # 9,900,000 is not on page 1
        assert ef.boq_items[0]["qty"] == 12 and ef.model == "openai:gpt-4.1-mini"
        pq = ef.clauses["pq"]
        assert pq[0]["page"] == 2 and pq[0]["unconfirmed"] is False and pq[1]["unconfirmed"] is True
        db.refresh(t)
        assert t.emd_amount == Decimal("25000") and t.tender_value is None  # unconfirmed amounts never reach the tender
        assert t.bid_end_at is not None and t.bid_end_at.hour == 15
        call = db.scalar(select(AiCall).where(AiCall.tender_id == t.id))
        assert call.ok and call.tokens_in == 12000 and call.cost_inr == pytest.approx((12000 * 0.4 + 800 * 1.6) / 1e6 * 88, abs=1e-3)
    # the prompt carries page markers and the strict schema
    body = sent[0]
    assert "[P1]" in body["messages"][1]["content"] and "[P2]" in body["messages"][1]["content"]
    assert body["response_format"]["json_schema"]["strict"] is True


def test_verified_is_never_overwritten(ai_tender):
    with SessionLocal() as db:
        t = db.get(Tender, ai_tender)
        ef = ai_extract.extract_tender(db, t, client=fake_openai(answer()))
        ef.verified_at = ef.updated_at
        db.commit()
        with pytest.raises(ai_extract.AiError) as e:
            ai_extract.extract_tender(db, t, client=fake_openai(answer()))
        assert e.value.code == "verified"


def test_structured_portal_values_are_kept(ai_tender):
    with SessionLocal() as db:
        t = db.get(Tender, ai_tender)
        db.add(ExtractedFields(org_id=t.org_id, tender_id=t.id, emd=Decimal("30000"), boq_items=[], key_dates={}, page_refs={},
                               model="gem-bid-document", is_demo=False))
        db.commit()
        db.refresh(t)
        ef = ai_extract.extract_tender(db, t, client=fake_openai(answer()))
        assert ef.emd == Decimal("30000") and ef.turnover_req == Decimal("150000")  # portal EMD kept, gap filled
        assert ef.model == "gem-bid-document+openai:gpt-4.1-mini"


def test_budget_and_bad_key(ai_tender):
    sent: list = []
    with SessionLocal() as db:
        t = db.get(Tender, ai_tender)
        settings_store.update(db, t.org_id, "integrations", {"ai_monthly_budget_inr": 0})
        db.commit()
        with pytest.raises(ai_extract.AiError) as e:
            ai_extract.extract_tender(db, t, client=fake_openai(answer(), calls=sent))
        assert e.value.code == "ai_budget_reached" and sent == []  # no paid call made
        settings_store.update(db, t.org_id, "integrations", {"ai_monthly_budget_inr": 1000})
        db.commit()
        with pytest.raises(ai_extract.AiError) as e:
            ai_extract.extract_tender(db, t, client=fake_openai({}, status=401))
        assert e.value.code == "ai_bad_key"
        assert db.scalar(select(AiCall.ok).where(AiCall.tender_id == t.id)) is False


def test_endpoint_and_auto_job(client, analyst, admin, ai_tender, monkeypatch):
    monkeypatch.setattr(ai_extract, "call_openai", lambda cfg, messages, client=None: (answer(), 1000, 100))
    original = ai_extract.pending_query
    with SessionLocal() as db:
        assert ai_tender in {t.id for t in db.scalars(original())}
        monkeypatch.setattr(ai_extract, "pending_query", lambda org_id=None: original().where(Tender.id == ai_tender))  # leave dev data alone
        stats = ai_extract.extract_pending(db)
        assert stats["extracted"] == 1
        assert ai_tender not in {t.id for t in db.scalars(original())}
    r = client.post(f"/tenders/{ai_tender}/extract", headers=analyst)
    assert r.status_code == 200, r.text
    assert r.json()["clauses"]["warranty"].startswith("5 years") and r.json()["page_refs"]["emd"] == 1
    s = client.get("/settings/integrations", headers=admin).json()["value"]
    assert s["ai_calls_month"] >= 2 and s["ai_spent_month_inr"] > 0 and s["openai_model"] == "gpt-4.1-mini"


def test_no_document_text(client, analyst, ai_tender):
    with SessionLocal() as db:
        db.execute(delete(TenderDocument).where(TenderDocument.tender_id == ai_tender))
        db.commit()
    r = client.post(f"/tenders/{ai_tender}/extract", headers=analyst)
    assert r.status_code == 409 and "Upload the tender PDF" in r.json()["detail"]
