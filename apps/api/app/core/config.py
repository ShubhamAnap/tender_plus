from __future__ import annotations

import uuid
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = API_DIR.parents[1]

IST = ZoneInfo("Asia/Kolkata")

# Single organisation for now; every business row carries org_id so SaaS is possible later.
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(API_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://tenderpulse:tenderpulse@localhost:5434/tenderpulse"
    test_database_url: str = "postgresql+psycopg://tenderpulse:tenderpulse@localhost:5434/tenderpulse_test"
    redis_url: str = "redis://localhost:6380/0"
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "tenderpulse"
    jwt_secret: str = "change-me"
    fernet_key: str = "change-me"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "TenderPulse <alerts@example.com>"
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    claude_fast_model: str = "claude-haiku-5-5"
    apify_token: str = ""
    app_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000,http://localhost:3100"

    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
