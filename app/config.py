"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("rom.config")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "ROM – RANA'S Ortho MCQs"
    app_short_name: str = "ROM Ortho"
    environment: str = "production"
    debug: bool = False

    # Direct PostgreSQL / Supabase connection URL. SQLite is strictly prohibited.
    database_url: str = ""

    # Security / JWT
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    cookie_name: str = "rom_access_token"
    cookie_secure: bool = False  # Set true on Render HTTPS

    # Optional Super Admin auto-bootstrap
    super_admin_email: str = ""
    super_admin_password: str = ""
    super_admin_name: str = "Dr. Rana"

    # Startup automation
    auto_create_tables: bool = True
    auto_seed_data: bool = True

    # PDF & OCR limits
    max_upload_mb: int = 25
    ocr_dpi: int = 250
    ocr_max_pages: int = 60

    # R6 AI assistant (server-side only; never sent to the browser).
    # Any OpenAI-compatible chat completions provider works.
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: int = 90
    ai_daily_limit: int = 100  # AI requests per user per 24 hours

    # CORS
    cors_origins: str = "*"

    # Server
    port: int = 8000

    # Android TWA Digital Asset Links (optional comma-separated SHA-256 fingerprints)
    android_package_name: str = "com.rom.orthomcqs"
    android_sha256_fingerprints: str = ""

    @property
    def normalized_database_url(self) -> str:
        """Validate and normalize PostgreSQL/Supabase URL. Explicitly rejects SQLite."""
        url = (self.database_url or "").strip()
        if not url:
            raise RuntimeError(
                "DATABASE_URL is not set. Configure a PostgreSQL or Supabase connection "
                "string (SQLite is not supported)."
            )
        lowered = url.lower()
        if lowered.startswith("sqlite"):
            raise RuntimeError(
                "SQLite URLs are strictly prohibited. Please provide a PostgreSQL or "
                "Supabase DATABASE_URL (postgresql://...)."
            )
        if lowered.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://") :]
        elif lowered.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://") :]
        elif not lowered.startswith("postgresql+"):
            raise RuntimeError(
                "Unsupported DATABASE_URL scheme. Only PostgreSQL/Supabase URLs "
                "(postgres:// or postgresql://) are supported."
            )
        return url

    @property
    def effective_secret_key(self) -> str:
        if self.secret_key and len(self.secret_key.strip()) >= 16:
            return self.secret_key.strip()
        # Generate an ephemeral runtime secret if unset so deployment never uses a weak literal
        if not hasattr(self, "_runtime_secret"):
            object.__setattr__(self, "_runtime_secret", secrets.token_urlsafe(48))
            logger.warning(
                "SECRET_KEY is missing or shorter than 16 chars; using an ephemeral "
                "generated key for this process. Set SECRET_KEY in environment variables "
                "for persistent sessions across restarts."
            )
        return getattr(self, "_runtime_secret")

    @property
    def cors_origin_list(self) -> List[str]:
        raw = (self.cors_origins or "*").strip()
        if raw == "*":
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
