import httpx
import pytest


def _open_tender(client, h):
    return client.get("/tenders", headers=h, params={"tab": "live", "page_size": 50, "tracked": "false"}).json()["items"][0]


def test_favourite_roundtrip(client, analyst):
    t = _open_tender(client, analyst)
    assert client.post(f"/tenders/{t['id']}/favourite", headers=analyst).status_code in (200, 201, 204)
    favs = client.get("/tenders", headers=analyst, params={"tab": "favourite"}).json()["items"]
    assert t["id"] in {x["id"] for x in favs}
    assert client.delete(f"/tenders/{t['id']}/favourite", headers=analyst).status_code in (200, 204)
    favs = client.get("/tenders", headers=analyst, params={"tab": "favourite"}).json()["items"]
    assert t["id"] not in {x["id"] for x in favs}


def test_track_and_move_stage(client, admin):
    t = _open_tender(client, admin)
    r = client.post(f"/tenders/{t['id']}/track", headers=admin, json={"stage": "identified"})
    assert r.status_code in (200, 201), r.text
    tracking_id = r.json()["id"]
    r = client.patch(f"/tracking/{tracking_id}", headers=admin, json={"stage": "reviewing", "our_quote": 125000})
    assert r.status_code == 200 and r.json()["stage"] == "reviewing"
    board = client.get("/tracking", headers=admin).json()
    rows = board["items"] if isinstance(board, dict) else board
    assert tracking_id in {x["id"] for x in rows}


def _mailpit_up() -> bool:
    try:
        return httpx.get("http://localhost:8025/api/v1/info", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(not _mailpit_up(), reason="Mailpit not running (docker compose up)")
def test_share_by_email(client, admin):
    t = _open_tender(client, admin)
    r = client.post(f"/tenders/{t['id']}/share", headers=admin, json={"to": ["Colleague@Example.com"], "message": "Look"})
    assert r.status_code == 200, r.text
    assert r.json()["sent_to"] == ["colleague@example.com"]


def test_share_needs_valid_address(client, admin):
    t = _open_tender(client, admin)
    r = client.post(f"/tenders/{t['id']}/share", headers=admin, json={"to": ["not-an-email"]})
    assert r.status_code == 422 and r.json()["code"]


def test_assign_to_user(client, admin):
    t = _open_tender(client, admin)
    users = client.get("/users", headers=admin).json()
    users = users["items"] if isinstance(users, dict) else users
    analyst = next(u for u in users if u["role"] == "analyst")
    r = client.post(f"/tenders/{t['id']}/assign", headers=admin, json={"user_id": analyst["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["owner"]["id"] == analyst["id"]
