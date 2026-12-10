"""Run a portal crawl in the foreground — `python -m app.scrapers.run gem [--steps bids,details,results] [--pages N]`.

The schedule normally does this in the worker; use this to test or troubleshoot. Progress goes to the
Sources page run history as usual.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import SourcePortal
from app.services import crawl_gem
from app.services.ingest import ensure_portals


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("portal", help="portal code from scrapers/portals.yaml, e.g. gem")
    ap.add_argument("--steps", default="bids,details,results", help="comma list: bids,details,results")
    ap.add_argument("--pages", type=int, default=None, help="max search pages per keyword (default 80)")
    ap.add_argument("--details", type=int, default=None, help="max bid documents to read (default 200)")
    a = ap.parse_args()
    if a.pages:
        crawl_gem.MAX_PAGES_PER_TERM = a.pages
    if a.details is not None:
        crawl_gem.DETAIL_LIMIT = a.details
    with SessionLocal() as db:
        ensure_portals(db)
        db.commit()
        portal = db.scalar(select(SourcePortal).where(SourcePortal.code == a.portal))
        if portal is None or portal.family != "gem":
            raise SystemExit(f"Unknown or unsupported portal '{a.portal}'. Supported now: gem")
        cr = crawl_gem.run(db, portal.id, steps=tuple(x.strip() for x in a.steps.split(",") if x.strip()))
        print(cr.log)
        print(f"\nStatus: {cr.status} — {cr.items_new} new, {cr.items_updated} updated, {cr.errors} errors")


if __name__ == "__main__":
    main()
