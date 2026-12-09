import uuid

import httpx
import pytest

PROFILE = {
    "name": "Test — lithium",
    "include_keywords": ["lithium", "battery"],
    "match_mode": "any",
    "frequency": "weekly",
    "channels": ["email", "in_app", "whatsapp"],
}


def _mailpit_up() -> bool:
    try:
        return httpx.get("http://localhost:8025/api/v1/info", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def test_profile_crud(client, analyst):
    r = client.post("/alerts/profiles", headers=analyst, json=PROFILE)
    assert r.status_code in (200, 201), r.text
    pid = r.json()["id"]
    assert "whatsapp" in r.json()["channels"]
    r = client.patch(f"/alerts/profiles/{pid}", headers=analyst, json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert client.get(f"/alerts/profiles/{pid}", headers=analyst).status_code == 200
    assert client.delete(f"/alerts/profiles/{pid}", headers=analyst).status_code in (200, 204)
    assert client.get(f"/alerts/profiles/{pid}", headers=analyst).status_code == 404


def test_preview(client, analyst):
    r = client.post("/alerts/preview", headers=analyst, json=PROFILE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["matches_open"] >= 1 and body["sample"]


def test_validation_error_shape(client, analyst):
    r = client.post("/alerts/profiles", headers=analyst, json={"name": ""})
    assert r.status_code == 422
    assert set(r.json()) >= {"detail", "code"}


@pytest.mark.skipif(not _mailpit_up(), reason="Mailpit not running (docker compose up)")
def test_send_test_email(client, analyst):
    pid = client.post("/alerts/profiles", headers=analyst, json=PROFILE).json()["id"]
    r = client.post(f"/alerts/profiles/{pid}/test", headers=analyst)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True


def test_whatsapp_never_blocks_other_channels(monkeypatch):
    """Plan §7.11: WhatsApp is optional; even a hard failure must not stop e-mail or in-app delivery."""
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import AlertLog, KeywordProfile, Notification, User
    from app.services import alerts, settings_store

    sent: list[str] = []
    monkeypatch.setattr(alerts, "send_email", lambda to, subject, html, **kw: sent.append(subject))

    def boom(*a, **kw):
        raise RuntimeError("whatsapp provider exploded")

    monkeypatch.setattr(settings_store, "get_raw", boom)

    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == "analyst@enertech.demo"))
        p = KeywordProfile(
            org_id=owner.org_id, user_id=owner.id, name=f"wa-{uuid.uuid4().hex[:6]}", include_keywords=["battery", "ups", "solar"],
            match_mode="any", frequency="weekly", channels=["email", "in_app", "whatsapp"], recipients=[], active=True, is_demo=True,
        )
        db.add(p)
        db.flush()
        n = alerts.dispatch_profile(db, p, "weekly", since_days=30)
        db.commit()
        assert n > 0, "seed should have recent matches"
        assert sent, "e-mail must still go out"
        logs = db.scalars(select(AlertLog).where(AlertLog.profile_id == p.id)).all()
        assert {lg.channel for lg in logs} >= {"email"}
        assert all(lg.status == "sent" for lg in logs if lg.channel == "email")
        assert db.scalar(select(Notification).where(Notification.user_id == owner.id, Notification.title.contains(p.name))) is not None


def test_whatsapp_unconfigured_is_logged_skipped(monkeypatch):
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import AlertLog, KeywordProfile, User
    from app.services import alerts

    monkeypatch.setattr(alerts, "send_email", lambda *a, **kw: None)
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == "analyst@enertech.demo"))
        p = KeywordProfile(
            org_id=owner.org_id, user_id=owner.id, name=f"wa2-{uuid.uuid4().hex[:6]}", include_keywords=["battery", "ups", "solar"],
            match_mode="any", frequency="weekly", channels=["whatsapp"], recipients=[], active=True, is_demo=True,
        )
        db.add(p)
        db.flush()
        alerts.dispatch_profile(db, p, "weekly", since_days=30)
        db.commit()
        logs = db.scalars(select(AlertLog).where(AlertLog.profile_id == p.id, AlertLog.channel == "whatsapp")).all()
        assert logs and all(lg.status == "skipped" for lg in logs)
