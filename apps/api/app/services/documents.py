"""Tender documents (Phase 3, step 1): keep the PDF, read its text page by page, OCR scanned pages.

Text comes from the PDF itself (pdfium). A page with (almost) no text is a scan: it is rendered at 200 dpi and read
with Tesseract (English + Hindi when the Hindi language pack is installed). Tesseract is free and runs on our own
server; without it, scanned pages are marked "needs OCR" and the rest of the document is still read.

Where files come from: GeM bid PDFs (saved by the GeM crawl), direct PDF links on agency sites (UPNEDA), and files
users upload on the tender page. State NIC portal downloads need a CAPTCHA, so those are upload-only.
"""

from __future__ import annotations

import io
import re
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DocumentPage, TenderDocument

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 300
OCR_MAX_PAGES = 60  # per document; the rest of a long scan stays "needs OCR"
MIN_CHARS = 40  # letters/digits on a page below which the page is treated as a scan
OCR_DPI = 200
USER_AGENT = "Mozilla/5.0 (compatible; TenderPulse/1.0; tender alerts)"
# Hosts whose document links only work in the portal's own browser session (fetched by their crawler instead).
NO_DIRECT_DOWNLOAD = ("gem.gov.in",)


class DocumentError(RuntimeError):
    pass


# ------------------------------------------------------------------ storage


def storage_key(doc: TenderDocument) -> str:
    return f"{doc.org_id}/{doc.tender_id}/{doc.id}.pdf"


def _path(key: str) -> Path:
    root = Path(get_settings().documents_dir).resolve()
    p = (root / key).resolve()
    if root not in p.parents:
        raise DocumentError("Invalid storage key")
    return p


def store(doc: TenderDocument, data: bytes) -> None:
    if doc.id is None:
        raise DocumentError("Flush the document before storing its file")
    key = storage_key(doc)
    p = _path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    doc.storage_key, doc.size_bytes = key, len(data)


def read_file(doc: TenderDocument) -> bytes | None:
    if not doc.storage_key:
        return None
    p = _path(doc.storage_key)
    return p.read_bytes() if p.exists() else None


def remove_file(doc: TenderDocument) -> None:
    if doc.storage_key:
        _path(doc.storage_key).unlink(missing_ok=True)


# ------------------------------------------------------------------ reading


def _clean(text: str) -> str:
    text = text.replace("\x00", "").replace("\r", "\n")
    lines = (re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _meaningful(text: str) -> int:
    return len(re.findall(r"[^\W_]", text))


@lru_cache(maxsize=1)
def ocr_languages() -> str | None:
    """'eng+hin', 'eng', or None when Tesseract is not installed."""
    try:
        import pytesseract

        if get_settings().tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = get_settings().tesseract_cmd
        langs = set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001 - not installed / not on PATH
        return None
    if "eng" not in langs:
        return None
    return "eng+hin" if "hin" in langs else "eng"


def _ocr_page(page: object, langs: str) -> str:
    import pytesseract

    image = page.render(scale=OCR_DPI / 72).to_pil()  # type: ignore[attr-defined]
    try:
        return pytesseract.image_to_string(image, lang=langs, config="--psm 3", timeout=120)
    finally:
        image.close()


def read_pages(data: bytes, ocr: Callable[[object, str], str] | None = None) -> tuple[list[tuple[int, str, bool]], int, int]:
    """PDF bytes → ([(page_no, text, by_ocr)], page_count, scanned pages left unread)."""
    import pypdfium2 as pdfium

    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise DocumentError("Not a PDF file")
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise DocumentError(f"The PDF could not be opened ({exc})") from exc
    langs = ocr_languages() if ocr is None else "eng"
    run_ocr = ocr or (_ocr_page if langs else None)
    out: list[tuple[int, str, bool]] = []
    ocr_done = unread = 0
    try:
        count = len(pdf)
        for i in range(min(count, MAX_PAGES)):
            page = pdf[i]
            try:
                tp = page.get_textpage()
                text = _clean(tp.get_text_bounded())
                tp.close()
                by_ocr = False
                if _meaningful(text) < MIN_CHARS:
                    if run_ocr and langs and ocr_done < OCR_MAX_PAGES:
                        ocr_text = _clean(run_ocr(page, langs))
                        ocr_done += 1
                        if _meaningful(ocr_text) > _meaningful(text):
                            text, by_ocr = ocr_text, True
                    else:
                        unread += 1
                out.append((i + 1, text, by_ocr))
            finally:
                page.close()
    finally:
        pdf.close()
    return out, count, unread


def extract(db: Session, doc: TenderDocument, data: bytes, ocr: Callable[[object, str], str] | None = None) -> TenderDocument:
    """Read the text of a stored/downloaded PDF into document_page rows and set the document's status."""
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
    try:
        pages, count, unread = read_pages(data, ocr)
    except DocumentError as exc:
        doc.text_status, doc.text_error, doc.text_extracted = "failed", str(exc)[:300], False
        db.flush()
        return doc
    for no, text, by_ocr in pages:
        db.add(DocumentPage(org_id=doc.org_id, document_id=doc.id, page_no=no, text=text, ocr=by_ocr, is_demo=doc.is_demo))
    has_text = any(_meaningful(t) >= MIN_CHARS for _, t, _ in pages)
    doc.pages = count
    doc.ocr_pages = sum(1 for p in pages if p[2])
    doc.text_extracted = has_text
    doc.size_bytes = doc.size_bytes or len(data)
    if unread and not has_text:
        doc.text_status, doc.text_error = "needs_ocr", "Scanned document: text recognition (OCR) is not installed on this server"
    elif unread:
        doc.text_status, doc.text_error = "done", f"{unread} scanned page(s) not read (OCR unavailable or page limit reached)"
    elif not has_text:
        doc.text_status, doc.text_error = "failed", "No readable text in this document"
    else:
        doc.text_status, doc.text_error = "done", None
    db.flush()
    return doc


def save_and_extract(db: Session, doc: TenderDocument, data: bytes, ocr: Callable[[object, str], str] | None = None) -> TenderDocument:
    if len(data) > MAX_BYTES:
        doc.text_status, doc.text_error = "failed", f"File is larger than {MAX_BYTES // (1024 * 1024)} MB"
        db.flush()
        return doc
    db.flush()  # make sure doc.id exists
    store(doc, data)
    return extract(db, doc, data, ocr)


def full_text(db: Session, doc_id: object) -> list[DocumentPage]:
    return list(db.scalars(select(DocumentPage).where(DocumentPage.document_id == doc_id).order_by(DocumentPage.page_no)))


# ------------------------------------------------------------------ direct downloads (agency PDFs)


def downloadable(url: str | None) -> bool:
    if not url or not url.lower().startswith(("http://", "https://")):
        return False
    u = urlparse(url)
    if any(u.netloc.endswith(h) for h in NO_DIRECT_DOWNLOAD):
        return False
    return u.path.lower().endswith(".pdf")


def download(url: str, client: httpx.Client) -> bytes:
    with client.stream("GET", url) as r:
        if r.status_code in (403, 429):
            raise DocumentError(f"{urlparse(url).netloc} refused the download (HTTP {r.status_code})")
        if r.status_code != 200:
            raise DocumentError(f"Download failed (HTTP {r.status_code})")
        buf = io.BytesIO()
        for chunk in r.iter_bytes():
            buf.write(chunk)
            if buf.tell() > MAX_BYTES:
                raise DocumentError(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB")
        return buf.getvalue()


def process_pending(db: Session, limit: int = 30, client: httpx.Client | None = None,
                    ocr: Callable[[object, str], str] | None = None) -> dict[str, int]:
    """Beat job: read documents waiting for text. Downloads are ≤1 per second and skipped while crawling is paused;
    a host that refuses (403/429) is left alone for the rest of the run."""
    from app.services.crawl_guard import scraping_settings

    docs = db.scalars(select(TenderDocument).where(TenderDocument.text_status == "pending", TenderDocument.is_demo.is_(False))
                      .order_by(TenderDocument.created_at.desc()).limit(limit)).all()
    stats = {"read": 0, "downloaded": 0, "no_file": 0, "failed": 0}
    refused: set[str] = set()
    own = client is None
    http = client or httpx.Client(timeout=60, follow_redirects=True, verify=False, headers={"User-Agent": USER_AGENT})
    last = 0.0
    try:
        for doc in docs:
            data = read_file(doc)
            if data is None:
                host = urlparse(doc.url or "").netloc
                if not downloadable(doc.url):
                    doc.text_status, doc.text_error = "no_file", None
                    stats["no_file"] += 1
                    db.commit()
                    continue
                if host in refused or scraping_settings(db, doc.org_id).get("paused"):
                    continue
                wait = 1.0 - (time.monotonic() - last)
                if wait > 0:
                    time.sleep(wait)
                last = time.monotonic()
                try:
                    data = download(doc.url, http)
                    stats["downloaded"] += 1
                except (DocumentError, httpx.HTTPError) as exc:
                    if "refused" in str(exc):
                        refused.add(host)
                        continue
                    doc.text_status, doc.text_error = "failed", str(exc)[:300]
                    stats["failed"] += 1
                    db.commit()
                    continue
                if len(data) > MAX_BYTES:
                    continue
                store(doc, data)
            extract(db, doc, data, ocr)
            stats["read" if doc.text_status == "done" else "failed"] += 1
            db.commit()
    finally:
        if own:
            http.close()
    return stats
