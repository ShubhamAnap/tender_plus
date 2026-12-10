from __future__ import annotations

import uuid
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = API_DIR.parents[1]

IST = ZoneInfo("Asia/Kolkata")

# Single organisation for now; every business row carries org_id so SaaS is possible later.
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Settings(BaseSettings):
    """Only DATABASE_URL, JWT_SECRET and APP_URL need setting. Everything else has a safe default."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(API_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Accepts Coolify's "postgres://user:pass@host:5432/db" as-is; normalised to the psycopg driver below.
    database_url: str = "postgresql+psycopg://tenderpulse:tenderpulse@localhost:5434/tenderpulse"
    jwt_secret: str = "change-me"
    app_url: str = "http://localhost:3200"

    # E-mail is normally set up in the app (Settings -> Integrations -> Connect Gmail).
    # Optional headless alternative: GOOGLE_* (refresh token via `python -m seed.google_auth`).
    # Fallback SMTP defaults = Mailpit in local dev.
    google_client_id: str = ""
    google_client_secret: str = ""
    google_refresh_token: str = ""
    mail_from: str = "TenderPulse <alerts@example.com>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""

    # Defaults that rarely need changing. In Docker, REDIS_URL is set by docker-compose.
    redis_url: str = "redis://localhost:6380/0"
    fernet_key: str = ""  # empty = derived from JWT_SECRET
    anthropic_api_key: str = ""  # optional, Phase 3 document AI
    documents_dir: str = str(API_DIR / "data" / "documents")  # tender PDFs; Docker: a volume shared by api + worker
    tesseract_cmd: str = ""  # OCR for scanned pages; empty = `tesseract` on PATH (installed in the Docker image)
    cors_origins: str = ""  # extra origins; APP_URL and local dev ports are always allowed

    access_token_minutes: int = 15
    refresh_token_days: int = 7

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def use_gmail(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.google_refresh_token)

    @property
    def is_production(self) -> bool:
        return self.app_url.startswith("https://")

    @property
    def cookie_secure(self) -> bool:
        return self.is_production

    @property
    def cors_origin_list(self) -> list[str]:
        extra = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        local = [] if self.is_production else ["http://localhost:3200", "http://localhost:3210"]
        return list(dict.fromkeys([self.app_url.rstrip("/"), *local, *extra]))

    def check_production(self) -> None:
        """Refuse to start a live (https) deployment with the default or a short JWT secret."""
        if self.is_production and (self.jwt_secret in ("", "change-me") or len(self.jwt_secret) < 32):
            raise RuntimeError("JWT_SECRET must be a random string of at least 32 characters in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
