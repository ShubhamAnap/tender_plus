"""Styled Excel export (section 7.8): frozen header, autofilter, INR format, hyperlinks, filters sheet."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.config import IST

INR_FORMAT = '[$₹-4009] #,##,##0;[$₹-4009] -#,##,##0'
DATE_FORMAT = "dd mmm yyyy, h:mm AM/PM"
TEAL = "0F766E"


@dataclass
class Column:
    key: str
    header: str
    width: int = 16
    kind: str = "text"  # text|inr|date|int|pct|link
    getter: Callable[[Any], Any] | None = None


def _naive_ist(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    return v.astimezone(IST).replace(tzinfo=None)


def build_workbook(
    title: str,
    columns: list[Column],
    rows: Iterable[Any],
    filters: dict[str, Any],
    exported_by: str,
    link_key: str | None = "source_url",
) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = title[:31]
    header_fill = PatternFill("solid", fgColor=TEAL)
    header_font = Font(bold=True, color="FFFFFF", name="Calibri", size=11)
    thin = Side(style="thin", color="E2E8F0")

    for ci, col in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=ci, value=col.header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(ci)].width = col.width
    ws.row_dimensions[1].height = 28

    n = 0
    for ri, row in enumerate(rows, start=2):
        n += 1
        for ci, col in enumerate(columns, start=1):
            raw = col.getter(row) if col.getter else (row.get(col.key) if isinstance(row, dict) else getattr(row, col.key, None))
            if col.kind == "date":
                raw = _naive_ist(raw)
            cell = ws.cell(row=ri, column=ci, value=raw)
            cell.border = Border(bottom=thin)
            if col.kind == "inr":
                cell.number_format = INR_FORMAT
            elif col.kind == "date":
                cell.number_format = DATE_FORMAT
            elif col.kind == "pct":
                cell.number_format = "0.0%"
            elif col.kind == "link" and raw:
                cell.hyperlink = str(raw)
                cell.value = "Open source"
                cell.font = Font(color="2563EB", underline="single")
        if n % 2 == 0:
            for ci in range(1, len(columns) + 1):
                ws.cell(row=ri, column=ci).fill = PatternFill("solid", fgColor="F8FAFC")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(n + 1, 1)}"

    meta = wb.create_sheet("Filters")
    meta["A1"], meta["B1"] = "Exported", datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    meta["A2"], meta["B2"] = "Exported by", exported_by
    meta["A3"], meta["B3"] = "Rows", n
    meta["A5"] = "Applied filters"
    meta["A5"].font = Font(bold=True)
    r = 6
    active = {k: v for k, v in filters.items() if v not in (None, [], "", False)}
    if not active:
        meta.cell(row=r, column=1, value="(none)")
    for k, v in active.items():
        meta.cell(row=r, column=1, value=k)
        meta.cell(row=r, column=2, value=", ".join(map(str, v)) if isinstance(v, list) else str(v))
        r += 1
    meta.column_dimensions["A"].width = 22
    meta.column_dimensions["B"].width = 60
    for c in ("A1", "A2", "A3"):
        meta[c].font = Font(bold=True)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_filename(prefix: str) -> str:
    return f"{prefix}_{datetime.now(IST).strftime('%Y%m%d_%H%M')}.xlsx"
