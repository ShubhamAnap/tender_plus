"""Phase 3 step 1: tender documents — stored PDFs, page text, OCR for scanned pages, uploads."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import DocumentPage, Tender, TenderDocument
from app.services import documents
from app.services.ingest import ensure_portals
from app.services.pdf import make_pdf

TEXT_PAGE = ["NOTICE INVITING TENDER", "Supply, installation and commissioning of 10 kVA online UPS with SMF batteries",
             "EMD: Rs 25,000. Last date of bid submission: 21-12-2099 15:00", "Average annual turnover of last 3 years: Rs 50 lakh"]
SCANNED = [""]  # only the small watermark: treated as a scan


def fake_ocr(page, langs):
    return "Scanned page: technical specification of the online UPS, 230 V output, battery backup 30 minutes"


@pytest.fixture(autouse=True)
def _storage(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "documents_dir", str(tmp_path))


@pytest.fixture()
def tender(client):
    with SessionLocal() as db:
        portal = ensure_portals(db)["manual"]
        t = Tender(org_id=portal.org_id, portal_id=portal.id, portal_tender_id="2099/DOC/1", ref_no="2099/DOC/1",
                   title="Online UPS 10 kVA (document test)", status="open", is_demo=False)
        db.add(t)
        db.commit()
        yield t.id
        db.execute(delete(Tender).where(Tender.id == t.id))
        db.commit()


def test_text_pdf_is_read_page_by_page():
    pages, count, unread = documents.read_pages(make_pdf([TEXT_PAGE, TEXT_PAGE[:2]]))
    assert count == 2 and unread == 0
    assert pages[0][0] == 1 and "online UPS" in pages[0][1] and pages[0][2] is False


def test_scanned_page_uses_ocr(tender):
    with SessionLocal() as db:
        doc = TenderDocument(org_id=db.get(Tender, tender).org_id, tender_id=tender, name="nit.pdf", kind="nit", is_demo=False)
        db.add(doc)
        documents.save_and_extract(db, doc, make_pdf([TEXT_PAGE, SCANNED]), ocr=fake_ocr)
        db.commit()
        assert doc.text_status == "done" and doc.pages == 2 and doc.ocr_pages == 1 and doc.text_extracted
        texts = documents.full_text(db, doc.id)
        assert [p.ocr for p in texts] == [False, True] and "battery backup" in texts[1].text
        assert documents.read_file(doc) is not None


def test_scan_without_ocr_needs_ocr(tender, monkeypatch):
    monkeypatch.setattr(documents, "ocr_languages", lambda: None)
    with SessionLocal() as db:
        doc = TenderDocument(org_id=db.get(Tender, tender).org_id, tender_id=tender, name="scan.pdf", kind="nit", is_demo=False)
        db.add(doc)
        documents.save_and_extract(db, doc, make_pdf([SCANNED, SCANNED]))
        assert doc.text_status == "needs_ocr" and not doc.text_extracted and "OCR" in doc.text_error


def test_not_a_pdf_fails_cleanly(tender):
    with SessionLocal() as db:
        doc = TenderDocument(org_id=db.get(Tender, tender).org_id, tender_id=tender, name="x.pdf", kind="other", is_demo=False)
        db.add(doc)
        documents.save_and_extract(db, doc, b"<html>login page</html>")
        assert doc.text_status == "failed" and doc.text_error == "Not a PDF file"


def test_upload_view_text_and_file(client, analyst, viewer, tender, monkeypatch):
    from app.workers import tasks

    def no_queue(*a, **k):
        raise ConnectionError("no redis in this test")

    monkeypatch.setattr(tasks.read_document, "apply_async", no_queue)  # falls back to reading in the API process
    pdf = make_pdf([TEXT_PAGE])
    r = client.post(f"/tenders/{tender}/documents", headers=analyst, files={"file": ("NIT UPS.pdf", pdf, "application/pdf")},
                    data={"kind": "nit"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["has_file"] is True and doc["kind"] == "nit"
    text = client.get(f"/documents/{doc['id']}/text", headers=viewer).json()
    assert text["text_status"] == "done" and text["pages"][0]["page_no"] == 1 and "turnover" in text["pages"][0]["text"]
    f = client.get(f"/documents/{doc['id']}/file", headers=viewer)
    assert f.status_code == 200 and f.content == pdf
    detail = client.get(f"/tenders/{tender}", headers=viewer).json()
    assert any(d["id"] == doc["id"] and d["text_status"] == "done" for d in detail["documents"])

    bad = client.post(f"/tenders/{tender}/documents", headers=analyst, files={"file": ("a.pdf", b"hello", "application/pdf")})
    assert bad.status_code == 422
    assert client.post(f"/tenders/{tender}/documents", headers=viewer, files={"file": ("a.pdf", pdf, "application/pdf")}).status_code == 403


def test_portal_only_document_is_not_faked(client, viewer, tender):
    with SessionLocal() as db:
        doc = TenderDocument(org_id=db.get(Tender, tender).org_id, tender_id=tender, name="Tender document", kind="nit",
                             url="https://etender.up.nic.in/#/x", is_demo=False)
        db.add(doc)
        db.commit()
        doc_id = doc.id
    r = client.get(f"/documents/{doc_id}/file", headers=viewer)
    assert r.status_code == 404 and "only available on the portal" in r.json()["detail"]


def test_pending_job_downloads_direct_pdfs_and_skips_portal_links(tender):
    pdf = make_pdf([TEXT_PAGE])
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})

    with SessionLocal() as db:
        org = db.get(Tender, tender).org_id
        direct = TenderDocument(org_id=org, tender_id=tender, name="a.pdf", kind="nit", url="https://agency.example/files/A%20B.pdf", is_demo=False)
        gem = TenderDocument(org_id=org, tender_id=tender, name="gem.pdf", kind="bid_doc", url="https://bidplus.gem.gov.in/showbidDocument/1",
                             is_demo=False)
        db.add_all([direct, gem])
        db.commit()
        # other pending documents in the dev DB must not be touched by this test: only ours are pending + non-demo here
        others = db.scalars(select(TenderDocument.id).where(TenderDocument.text_status == "pending", TenderDocument.tender_id != tender)).all()
        db.execute(TenderDocument.__table__.update().where(TenderDocument.id.in_(others)).values(text_status="hold")) if others else None
        db.commit()
        try:
            with httpx.Client(transport=httpx.MockTransport(handler)) as http:
                stats = documents.process_pending(db, client=http, ocr=fake_ocr)
        finally:
            if others:
                db.execute(TenderDocument.__table__.update().where(TenderDocument.id.in_(others)).values(text_status="pending"))
                db.commit()
        db.refresh(direct)
        db.refresh(gem)
        assert stats["downloaded"] == 1 and calls == ["https://agency.example/files/A%20B.pdf"]
        assert direct.text_status == "done" and direct.storage_key and gem.text_status == "no_file"
        assert db.scalar(select(DocumentPage.text).where(DocumentPage.document_id == direct.id)).find("NOTICE INVITING TENDER") >= 0
