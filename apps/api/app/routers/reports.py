"""MIS reports (addendum A19) and the 'Ask TenderPulse' assistant (A12)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy import select

from app.core.config import IST
from app.core.deps import DB, CurrentUser, audit
from app.models import BidTracking, Tender
from app.schemas.misc import AskIn, AskOut
from app.services import assistant
from app.services.export import Column, build_workbook, xlsx_filename
from app.services.formatting import inr_full, ist
from app.services.pdf import make_pdf

router = APIRouter(tags=["reports"])

STAGE_LABEL = {
    "identified": "Identified", "reviewing": "Reviewing", "go": "Go", "no_go": "No-go", "preparing": "Preparing",
    "submitted": "Submitted", "tech_eval": "Tech eval", "fin_eval": "Fin eval", "won": "Won", "lost": "Lost", "cancelled": "Cancelled",
}


def _mis_rows(db: DB, org_id: Any) -> list[dict[str, Any]]:
    rows = db.execute(
        select(BidTracking, Tender).join(Tender, Tender.id == BidTracking.tender_id).where(BidTracking.org_id == org_id).order_by(BidTracking.stage, Tender.bid_end_at)
    ).all()
    out = []
    now = datetime.now(IST)
    for tr, t in rows:
        done = sum(1 for c in tr.checklist or [] if c.get("done"))
        total = len(tr.checklist or [])
        our = next((r for r in t.results if r.bidder.is_us), None)
        winner = next((r for r in t.results if r.is_winner), None)
        out.append({
            "stage": STAGE_LABEL.get(tr.stage, tr.stage), "ref_no": t.ref_no, "title": t.title, "buyer": t.buyer.name if t.buyer else None,
            "portal": t.portal.name, "state": t.state, "tender_value": float(t.tender_value) if t.tender_value else None,
            "emd_amount": float(t.emd_amount) if t.emd_amount else None, "bid_end_at": t.bid_end_at,
            "days_left": (t.bid_end_at.astimezone(IST).date() - now.date()).days if t.bid_end_at else None,
            "owner": tr.owner.name if tr.owner else None, "our_quote": float(tr.our_quote) if tr.our_quote else None,
            "checklist": f"{done}/{total}", "our_rank": f"L{our.rank}" if our and our.rank else "",
            "winner": winner.bidder.name if winner else "", "decision_reason": tr.decision_reason or "", "updated_at": tr.updated_at,
            "source_url": t.source_url, "is_demo": t.is_demo,
        })
    return out


@router.get("/reports/mis.xlsx", response_class=Response)
def mis_xlsx(user: CurrentUser, db: DB, request: Request) -> Response:
    rows = _mis_rows(db, user.org_id)
    cols = [
        Column("stage", "Stage", 12), Column("ref_no", "Ref no", 22), Column("title", "Tender", 55), Column("buyer", "Buyer", 32),
        Column("portal", "Portal", 14), Column("state", "State", 14), Column("tender_value", "Value (₹)", 16, "inr"),
        Column("emd_amount", "EMD (₹)", 14, "inr"), Column("bid_end_at", "Deadline (IST)", 20, "date"), Column("days_left", "Days left", 9, "int"),
        Column("owner", "Owner", 16), Column("our_quote", "Our quote (₹)", 16, "inr"), Column("checklist", "Checklist", 10),
        Column("our_rank", "Our rank", 9), Column("winner", "Winner", 28), Column("decision_reason", "Reason / notes", 32),
        Column("updated_at", "Last update", 20, "date"), Column("source_url", "Official link", 14, "link"),
        Column("is_demo", "Demo", 8, getter=lambda r: "DEMO" if r["is_demo"] else ""),
    ]
    data = build_workbook("MIS - Bid tracker", cols, rows, {"report": "Standard MIS (tracked tenders + status)"}, user.email)
    audit(db, user, "export.mis", "report", None, {"rows": len(rows), "format": "xlsx"}, request)
    db.commit()
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{xlsx_filename("mis_report")}"'})


@router.get("/reports/mis.pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def mis_pdf(user: CurrentUser, db: DB, request: Request) -> Response:
    rows = _mis_rows(db, user.org_id)
    head = [f"TenderPulse MIS report - {datetime.now(IST).strftime('%d %b %Y, %I:%M %p')} IST", f"Tracked tenders: {len(rows)}", ""]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    head.append("By stage: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    head.append("")
    body = []
    for r in rows:
        value = inr_full(r["tender_value"]).replace("₹", "Rs ")
        body.append(f"[{r['stage']}] {r['title'][:70]}")
        body.append(f"    {r['buyer'] or '-'} | {value} | deadline {ist(r['bid_end_at'])} | owner {r['owner'] or '-'} | checklist {r['checklist']}"[:110])
    lines = head + body
    pages = [lines[:46]] + [lines[i:i + 46] for i in range(46, len(lines), 46)]
    data = make_pdf(pages, watermark="DEMO DATA" if any(r["is_demo"] for r in rows) else "TenderPulse MIS")
    audit(db, user, "export.mis", "report", None, {"rows": len(rows), "format": "pdf"}, request)
    db.commit()
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="mis_report_{datetime.now(IST):%Y%m%d}.pdf"'})


@router.post("/assistant/ask", response_model=AskOut)
def ask(body: AskIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    return assistant.ask(db, user.org_id, user.id, body.question)
