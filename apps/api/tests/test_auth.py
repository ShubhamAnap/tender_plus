from tests.conftest import ADMIN, DEMO_PASSWORD


def test_health(client):
    assert client.get("/health").status_code == 200


def test_login_ok_sets_refresh_cookie(client):
    r = client.post("/auth/login", json={"email": ADMIN, "password": DEMO_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["user"]["role"] == "admin"
    assert "tp_refresh" in r.cookies


def test_login_bad_password_error_shape(client):
    r = client.post("/auth/login", json={"email": ADMIN, "password": "wrong-password"})
    assert r.status_code == 401
    body = r.json()
    assert set(body) >= {"detail", "code"}


def test_unauthenticated_is_401_with_code(client):
    r = client.get("/tenders")
    assert r.status_code == 401
    assert "code" in r.json()


def test_me(client, admin):
    r = client.get("/auth/me", headers=admin)
    assert r.status_code == 200 and r.json()["email"] == ADMIN


def test_refresh_uses_cookie(client):
    client.post("/auth/login", json={"email": ADMIN, "password": DEMO_PASSWORD})
    r = client.post("/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]


def test_viewer_cannot_write(client, viewer):
    tid = client.get("/tenders", headers=viewer, params={"page_size": 1}).json()["items"][0]["id"]
    r = client.post(f"/tenders/{tid}/track", headers=viewer, json={})
    assert r.status_code == 403
    assert r.json()["code"]


def test_analyst_cannot_manage_users(client, analyst):
    r = client.post("/users", headers=analyst, json={"name": "X", "email": "x@enertech.demo", "role": "admin"})
    assert r.status_code == 403


def test_mobile_login_and_refresh_use_body_token(client):
    """The mobile app shares the API: it gets the refresh token in the body (no cookie) and sends it back."""
    client.cookies.clear()
    r = client.post("/auth/login", json={"email": ADMIN, "password": DEMO_PASSWORD}, headers={"X-Client": "mobile"})
    assert r.status_code == 200
    rt = r.json()["refresh_token"]
    assert rt and "tp_refresh" not in r.cookies
    r2 = client.post("/auth/refresh", json={"refresh_token": rt}, headers={"X-Client": "mobile"})
    assert r2.status_code == 200 and r2.json()["access_token"] and r2.json()["refresh_token"]
    assert client.post("/auth/refresh", json={"refresh_token": "garbage"}).status_code == 401


def test_web_login_never_returns_refresh_token_in_body(client):
    r = client.post("/auth/login", json={"email": ADMIN, "password": DEMO_PASSWORD})
    assert r.json()["refresh_token"] is None


def test_settings_accept_coolify_postgres_url_and_guard_production():
    import pytest

    from app.core.config import Settings

    s = Settings(database_url="postgres://u:p@db-host:5432/postgres", app_url="https://tenders.example.com", jwt_secret="x" * 40, cors_origins="")
    assert s.database_url == "postgresql+psycopg://u:p@db-host:5432/postgres"
    assert s.cookie_secure and s.cors_origin_list == ["https://tenders.example.com"]
    s.check_production()
    with pytest.raises(RuntimeError):
        Settings(app_url="https://tenders.example.com", jwt_secret="change-me").check_production()
