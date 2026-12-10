"""Test harness: migrates and seeds the separate `tenderpulse_test` database, never the dev one.

Run from apps/api:  .\\.venv\\Scripts\\python.exe -m pytest
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[1]
TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://tenderpulse:tenderpulse@localhost:5434/tenderpulse_test"
)
# Must happen before anything imports app.core.config (get_settings is lru_cached).
os.environ["DATABASE_URL"] = TEST_DB
os.environ.setdefault("APP_ENV", "test")
# Tests send mail to Mailpit only, never through a real Gmail account set in .env.
os.environ["GOOGLE_REFRESH_TOKEN"] = ""

DEMO_PASSWORD = "Demo@12345"
ADMIN = "admin@enertech.demo"
MANAGER = "manager@enertech.demo"
ANALYST = "analyst@enertech.demo"


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    env = {**os.environ, "ALEMBIC_DATABASE_URL": TEST_DB}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, env=env, check=True)
    from seed import demo

    demo.run()


@pytest.fixture(scope="session")
def client(_database):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(client, email: str) -> dict[str, str]:
    r = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client) -> dict[str, str]:
    return _login(client, ADMIN)


@pytest.fixture(scope="session")
def manager(client) -> dict[str, str]:
    return _login(client, MANAGER)


@pytest.fixture(scope="session")
def analyst(client) -> dict[str, str]:
    return _login(client, ANALYST)


@pytest.fixture(scope="session")
def viewer(client, admin) -> dict[str, str]:
    email = "viewer.test@enertech.demo"
    r = client.post("/users", headers=admin, json={"name": "Test Viewer", "email": email, "role": "viewer", "password": DEMO_PASSWORD})
    assert r.status_code in (200, 201, 409), r.text
    return _login(client, email)
