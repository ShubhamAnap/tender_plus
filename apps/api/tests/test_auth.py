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
