"""Vendora application settings (Pydantic v2 + pydantic-settings).

Every value has a safe, zero-credential local default so `docker-compose up`
works with no external accounts. Production overrides are supplied via `.env`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -----------------------------------------------------
    app_name: str = "Vendora"
    api_title: str = "Vendora API"
    api_version: str = "1.0.0"
    env: str = "development"
    api_v1_prefix: str = "/api/v1"
    app_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- Persistence -----------------------------------------------------
    database_url: str = "postgresql+asyncpg://vendora:vendora@localhost:5432/vendora"
    redis_url: str = "redis://localhost:6379/0"

    # --- Auth ------------------------------------------------------------
    jwt_secret: str = "dev-only-change-me-vendora-jwt-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    password_hash_scheme: str = "bcrypt"

    # --- Sandbox switches ------------------------------------------------
    mock_ai: bool = True
    mock_external: bool = True
    storage_backend: str = "local"
    local_storage_dir: str = "./var/storage"

    # --- Uploads / limits ------------------------------------------------
    max_upload_mb: int = 10
    rate_limit_per_minute: int = 240
    default_currency: str = "INR"

    # --- AI --------------------------------------------------------------
    ai_provider: str = "gemini"
    ai_model: str = "gemini-2.0-flash"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    ai_timeout_seconds: float = 45.0
    ai_max_retries: int = 3

    # --- Email -----------------------------------------------------------
    resend_api_key: str = ""
    email_from: str = "Vendora Procurement <rfq@vendora.local>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True

    # --- WhatsApp --------------------------------------------------------
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_webhook_secret: str = "dev-whatsapp-webhook-secret"
    whatsapp_verify_token: str = "vendora-verify-token"
    whatsapp_api_version: str = "v21.0"

    # --- Inbound email ---------------------------------------------------
    inbound_email_secret: str = "dev-inbound-email-secret"

    # --- Object storage --------------------------------------------------
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "auto"
    s3_presign_expires_seconds: int = 3600

    # --- Seed / demo -----------------------------------------------------
    seed_admin_email: str = "admin@northforge.example"
    seed_admin_password: str = "Vendora@2026"
    seed_org_name: str = "Northforge Industries"

    @field_validator("env")
    @classmethod
    def _normalise_env(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"production", "prod"}

    @property
    def is_test(self) -> bool:
        return self.env.lower() in {"test", "testing"}

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://localhost:3000"]

    @property
    def local_storage_path(self) -> Path:
        path = Path(self.local_storage_dir)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def sync_database_url(self) -> str:
        """Alembic / script friendly sync DSN derived from the async DSN."""
        return self.database_url.replace("+asyncpg", "").replace("+aiosqlite", "")

    def assert_production_safe(self) -> list[str]:
        """Return configuration warnings that matter for a production boot."""
        warnings: list[str] = []
        if not self.is_production:
            return warnings
        if "change-me" in self.jwt_secret or len(self.jwt_secret) < 32:
            warnings.append("JWT_SECRET is weak/placeholder in production")
        if any(o == "*" for o in self.cors_origin_list):
            warnings.append("CORS_ORIGINS must not be '*' in production")
        if self.storage_backend == "local":
            warnings.append("STORAGE_BACKEND=local in production (ephemeral disk)")
        for name, value in (
            ("WHATSAPP_WEBHOOK_SECRET", self.whatsapp_webhook_secret),
            ("INBOUND_EMAIL_SECRET", self.inbound_email_secret),
        ):
            if not value or value.startswith("dev-"):
                warnings.append(f"{name} is a development placeholder")
        return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
