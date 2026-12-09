"""Create (or reset) a real admin user — `python -m seed.create_admin <email> <name> <password>`."""

from __future__ import annotations

import sys

from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User


def main() -> None:
    if len(sys.argv) != 4 or len(sys.argv[3]) < 8:
        print("Usage: python -m seed.create_admin <email> <name> <password (min 8 chars)>")
        raise SystemExit(2)
    email, name, password = sys.argv[1].lower(), sys.argv[2], sys.argv[3]
    with SessionLocal() as db:
        u = db.scalar(select(User).where(func.lower(User.email) == email))
        if u is None:
            u = User(email=email, name=name, role="admin", password_hash=hash_password(password), notification_prefs={}, preferences={})
            db.add(u)
        else:
            u.name, u.role, u.password_hash, u.is_active = name, "admin", hash_password(password), True
            u.token_version += 1
        db.commit()
    print(f"Admin ready: {email}")


if __name__ == "__main__":
    main()
