"""Phase 3: AI relevance check of keyword matches (OpenAI faked)."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.db import SessionLocal
from app.models import AiCall, AppSetting, Tender
from app.services import relevance_ai, settings_store
from app.services.filters import profile_to_filters, search_tenders
from app.services.ingest import ensure_portals, upsert_tender
from app.services.relevance import combined_score

TITLES = ["Supply of 10 kVA online UPS with SMF batteries (2099 RT)", "AMC of computers incl. UPS for 200 PCs at district offices (2099 RT)",
          "Construction of hostel building with UPS room (2099 RT)"]


def fake(verdicts: list[tuple[bool, int, str]], seen: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        items = [{"n": i, "relevant": r, "score": s, "reason": why} for i, (r, s, why) in enumerate(verdicts, 1)]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"items": items})}}],
                                         "usage": {"prompt_tokens": 900, "completion_tokens": 150}})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture()
def rt(client):
    with SessionLocal() as db:
        portal = ensure_portals(db)["manual"]
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "integrations"))
        saved = dict(row.value) if row else None
        settings_store.update(db, portal.org_id, "integrations", {"openai_api_key": "sk-test", "ai_monthly_budget_inr": 1000})
        ids = []
        for i, title in enumerate(TITLES):
            t, _, _ = upsert_tender(db, portal, f"2099-RT-{i}", {"ref_no": f"2099-RT-{i}", "title": title, "status": "open",
                                                                  "relevance_score": 70, "source_url": ""})
            ids.append(t.id)
        db.commit()
        yield portal, ids
        db.execute(delete(AiCall).where(AiCall.purpose == "relevance", AiCall.tender_id.is_(None), AiCall.tokens_in == 900))
        db.execute(delete(Tender).where(Tender.id.in_(ids)))
        row = db.scalar(select(AppSetting).where(AppSetting.org_id == portal.org_id, AppSetting.key == "integrations"))
        if saved is None:
            db.delete(row)
        else:
            row.value = saved
        db.commit()


def test_combined_score():
    assert combined_score(70, None, None) == 70
    assert combined_score(70, False, 10) == 10 and combined_score(5, False, 10) == 5
    assert combined_score(50, True, 95) == 77


def test_batch_verdicts_scores_and_alerts(rt):
    portal, ids = rt
    seen: list = []
    with SessionLocal() as db:
        tenders = [db.get(Tender, i) for i in ids]
        n = relevance_ai.check_batch(db, tenders, fake([(True, 95, "Core product: online UPS"), (False, 20, "UPS only part of computer AMC"),
                                                        (False, 5, "Civil construction")], seen))
        assert n == 3
        a, b, c = (db.get(Tender, i) for i in ids)
        assert a.ai_relevant is True and a.relevance_score == round(0.4 * 70 + 0.6 * 95)
        assert b.ai_relevant is False and b.relevance_score == 10 and "computer AMC" in b.ai_reason
        # a crawl re-scoring by keywords keeps the AI verdict
        upsert_tender(db, portal, "2099-RT-1", {"title": TITLES[1], "relevance_score": 70})
        assert b.relevance_score == 10 and b.keyword_score == 70
        # alert matching leaves out the rejected ones
        from types import SimpleNamespace

        prof = SimpleNamespace(include_keywords=["UPS"], match_mode="any", exclude_keywords=[], states=[], portals=[], buyers=[],
                               categories=[], min_value=None, max_value=None, max_emd=None, min_days_to_deadline=None)
        items, _ = search_tenders(db, profile_to_filters(prof), portal.org_id, page_size=200)
        got = {i.id for i in items}
        assert a.id in got and b.id not in got and c.id not in got
        db.commit()
    prompt = seen[0]["messages"][1]["content"]
    assert "#1 | Supply of 10 kVA online UPS" in prompt and "Products we track:" in prompt


def test_user_verdict_wins_and_endpoint(client, analyst, rt):
    _, ids = rt
    r = client.post(f"/tenders/{ids[1]}/relevance", headers=analyst, json={"relevant": True})
    assert r.status_code == 200 and r.json()["ai_relevant"] is True and r.json()["ai_reason"].startswith("Marked by")
    with SessionLocal() as db:
        tenders = [db.get(Tender, i) for i in ids]
        relevance_ai.check_batch(db, tenders, fake([(True, 90, "x"), (False, 5, "AI says no"), (False, 5, "no")]))
        assert db.get(Tender, ids[1]).ai_relevant is True  # the user's verdict was kept
    r = client.post(f"/tenders/{ids[1]}/relevance", headers=analyst, json={"relevant": None})
    assert r.json()["ai_relevant"] is None and r.json()["relevance_score"] == 70


def test_pending_job_respects_switch_and_budget(rt, monkeypatch):
    portal, ids = rt
    original = relevance_ai.pending
    monkeypatch.setattr(relevance_ai, "pending", lambda db, org_id, limit: [t for t in original(db, org_id, limit) if t.id in ids])
    with SessionLocal() as db:
        settings_store.update(db, portal.org_id, "integrations", {"ai_relevance_check": False})
        db.commit()
        assert relevance_ai.check_pending(db, fake([(True, 90, "x")] * 3))["checked"] == 0
        settings_store.update(db, portal.org_id, "integrations", {"ai_relevance_check": True, "ai_monthly_budget_inr": 0})
        db.commit()
        assert relevance_ai.check_pending(db, fake([(True, 90, "x")] * 3))["failed"] == 1
        settings_store.update(db, portal.org_id, "integrations", {"ai_monthly_budget_inr": 1000})
        db.commit()
        stats = relevance_ai.check_pending(db, fake([(True, 90, "x")] * 3))
        assert stats["checked"] == 3 and all(db.get(Tender, i).ai_checked_at for i in ids)
