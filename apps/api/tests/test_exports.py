import io

from openpyxl import load_workbook


def _wb(content: bytes):
    return load_workbook(io.BytesIO(content))


def test_tender_export_xlsx(client, admin):
    r = client.get("/tenders/export.xlsx", headers=admin, params={"tab": "all"})
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    assert ".xlsx" in r.headers.get("content-disposition", "")
    wb = _wb(r.content)
    ws = wb.worksheets[0]
    headers = [c.value for c in ws[1]]
    assert headers[:2] == ["Ref no", "Title"]
    assert "Tender value (₹)" in headers
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref and ws.auto_filter.ref.startswith("A1:")
    col = headers.index("Tender value (₹)") + 1
    fmts = {ws.cell(row=i, column=col).number_format for i in range(2, min(ws.max_row, 30) + 1) if ws.cell(row=i, column=col).value is not None}
    assert fmts and all("#,##,##0" in f for f in fmts)
    assert "Filters" in wb.sheetnames


def test_export_respects_filters(client, admin):
    total = client.get("/tenders", headers=admin, params={"gem": "true", "page_size": 1}).json()["total"]
    ws = _wb(client.get("/tenders/export.xlsx", headers=admin, params={"gem": "true"}).content).worksheets[0]
    assert ws.max_row - 1 == total


def test_results_export(client, admin):
    r = client.get("/results/export.xlsx", headers=admin)
    assert r.status_code == 200
    assert _wb(r.content).worksheets[0].max_row > 1


def test_mis_xlsx_and_pdf(client, admin):
    r = client.get("/reports/mis.xlsx", headers=admin)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = client.get("/reports/mis.pdf", headers=admin)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_single_tender_exports(client, admin):
    tid = client.get("/tenders", headers=admin, params={"page_size": 1}).json()["items"][0]["id"]
    assert client.get(f"/tenders/{tid}/export.xlsx", headers=admin).content[:2] == b"PK"
    assert client.get(f"/tenders/{tid}/export.pdf", headers=admin).content[:4] == b"%PDF"
