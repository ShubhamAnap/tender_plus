"""Remove every DEMO row — `python -m seed.wipe_demo` (from apps/api)."""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models import (
    AlertLog,
    AppSetting,
    AuditLog,
    Bidder,
    BidResult,
    BidTracking,
    Corrigendum,
    CrawlRun,
    ExtractedFields,
    KeywordProfile,
    Notification,
    Organisation,
    ResultsQueueItem,
    SavedView,
    SourcePortal,
    Tender,
    TenderDocument,
    TenderDuplicate,
    TenderFavourite,
    TenderNote,
    User,
)

# Children before parents.
ORDER = [
    AlertLog, Notification, TenderFavourite, TenderNote, SavedView, AuditLog, ResultsQueueItem, BidTracking, BidResult, ExtractedFields,
    Corrigendum, TenderDocument, TenderDuplicate, Tender, KeywordProfile, CrawlRun, Bidder, Organisation, AppSetting, User,
]


def wipe(db: Session, reset_portals: bool = True) -> dict[str, int]:
    counts: dict[str, int] = {}
    # Rows that point to demo users/profiles must go first even if they are not demo themselves.
    demo_users = select(User.id).where(User.is_demo.is_(True))
    demo_profiles = select(KeywordProfile.id).where(KeywordProfile.user_id.in_(demo_users))
    db.execute(delete(AlertLog).where(AlertLog.profile_id.in_(demo_profiles)))
    db.execute(delete(KeywordProfile).where(KeywordProfile.user_id.in_(demo_users)))
    db.execute(delete(SavedView).where(SavedView.user_id.in_(demo_users)))
    db.execute(delete(Notification).where(Notification.user_id.in_(demo_users)))
    db.execute(delete(TenderFavourite).where(TenderFavourite.user_id.in_(demo_users)))
    for model in ORDER:
        res = db.execute(delete(model).where(model.is_demo.is_(True)))
        counts[model.__tablename__] = res.rowcount or 0
    if reset_portals:
        db.execute(update(SourcePortal).values(last_run_at=None, last_status=None, last_count=None, health="ok"))
    db.commit()
    return counts


def main() -> None:
    with SessionLocal() as db:
        counts = wipe(db)
    total = sum(counts.values())
    print(f"Removed {total} demo rows:")
    for k, v in counts.items():
        if v:
            print(f"  {k:<22} {v}")
    print("Note: if no non-demo admin exists, create one with: python -m seed.create_admin <email> <name> <password>")


if __name__ == "__main__":
    main()
