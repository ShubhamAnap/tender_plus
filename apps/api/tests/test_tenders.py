from datetime import datetime, timezone


def _list(client, h, **params):
    r = client.get("/tenders", headers=h, params={"page_size": 500, **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_seeded_and_demo_flagged(client, admin):
    data = _list(client, admin, tab="all")
    assert data["total"] >= 100
    assert all(t["is_demo"] for t in data["items"])


def test_tabs(client, admin):
    now = datetime.now(timezone.utc)
    live = _list(client, admin, tab="live")["items"]
    assert live and all(datetime.fromisoformat(t["bid_end_at"]) > now for t in live if t["bid_end_at"])
    archive = _list(client, admin, tab="archive")["items"]
    assert archive and not {t["id"] for t in live} & {t["id"] for t in archive}
    fresh = _list(client, admin, tab="fresh")
    assert fresh["total"] <= _list(client, admin, tab="all")["total"]


def test_gem_filter(client, admin):
    gem = _list(client, admin, gem="true")["items"]
    non = _list(client, admin, gem="false")["items"]
    assert gem and non
    assert all(t["portal"]["family"] == "gem" for t in gem)
    assert all(t["portal"]["family"] != "gem" for t in non)


def test_tender_type_filter(client, admin):
    rows = _list(client, admin, tender_type="limited")["items"]
    assert all(t["tender_type"] == "limited" for t in rows)


def test_text_search(client, admin):
    rows = _list(client, admin, q="battery")["items"]
    assert rows
    assert all("batter" in (t["title"] + " ".join(t["product_tags"])).lower() for t in rows[:20])


def test_value_filter(client, admin):
    rows = _list(client, admin, min_value=1_000_000)["items"]
    assert all((t["tender_value"] or 0) >= 1_000_000 for t in rows)


def test_facets(client, admin):
    r = client.get("/tenders/facets", headers=admin)
    assert r.status_code == 200
    f = r.json()
    assert f["portal"] and f["state"] and f["category"]
    assert all(b["count"] > 0 for b in f["portal"])


def test_detail_and_404(client, admin):
    tid = _list(client, admin)["items"][0]["id"]
    r = client.get(f"/tenders/{tid}", headers=admin)
    assert r.status_code == 200 and r.json()["id"] == tid
    r = client.get("/tenders/00000000-0000-0000-0000-000000000000", headers=admin)
    assert r.status_code == 404 and r.json()["code"]
