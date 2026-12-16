"""Vendora application settings (Pydantic v2 + pydantic-settings).

Every value has a safe, zero-credential local default so `docker-compose up`
works with no external accounts. Production overrides are supplied via `.env`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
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
    # Stricter per-IP ceiling for auth endpoints (brute-force protection).
    auth_rate_limit_per_minute: int = 15
    # Hard cap on request body size for non-multipart requests (DoS guard).
    # Multipart uploads are capped at `max_upload_mb + 1 MB` of overhead instead.
    max_body_mb: int = 1
    default_currency: str = "INR"

    # --- AI --------------------------------------------------------------
    ai_provider: str = "gemini"
    ai_model: str = "gemini-3.8-flash"
    # Ordered failover chain: primary first, then fallbacks. Every ID must
    # be a currently-supported Gemini model (validated at load time).
    ai_model_chain: str = "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    # Gemini API base (override only for testing against a stub endpoint).
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/models"
    # Short per-model request timeout so a stalled model fails over fast.
    ai_model_timeout_seconds: float = 20.0
    # Overall request budget across the whole chain (hard ceiling).
    ai_timeout_seconds: float = 45.0
    # Circuit-breaker cooldown: a failed model is skipped for this many
    # seconds before it is retried again (automatic recovery, no manual reset).
    ai_model_cooldown_seconds: float = 30.0
    ai_max_retries: int = 3

    # --- Email -----------------------------------------------------------
    resend_api_key: str = ""
    brevo_api_key: str = ""
    email_from: str = "Vendora Procurement <rfq@vendora.local>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True

    # --- WhatsApp --------------------------------------------------------
    whatsapp_token: str = Field(default="", validation_alias=AliasChoices("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_TOKEN"))
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_webhook_secret: str = "dev-whatsapp-webhook-secret"
    whatsapp_verify_token: str = "vendora-verify-token"
    whatsapp_api_version: str = "v21.0"

    # --- Inbound email ---------------------------------------------------
    inbound_email_secret: str = "dev-inbound-email-secret"

    # --- AI phone agent (telephony transport) ----------------------------
    # The AI parts (script, summary, extraction) run on the real LLM client.
    # The actual voice transport is delegated to a telephony provider; leave
    # these empty until a provider (e.g. Twilio) is configured.
    telephony_provider: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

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

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalise_database_url(cls, value: str) -> str:
        """Use asyncpg for plain Postgres URLs because the app engine is async."""
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+asyncpg://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                return "postgresql+asyncpg://" + value[len("postgresql://"):]
        return value

    @property
    def is_https(self) -> bool:
        """True when the app is served over TLS (drives cookie/HSTS behaviour)."""
        return self.app_base_url.lower().startswith("https://")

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
    def max_body_bytes(self) -> int:
        """Hard cap for non-multipart request bodies."""
        return self.max_body_mb * 1024 * 1024

    @property
    def multipart_body_bytes(self) -> int:
        """Cap for multipart/form-data bodies: one upload + form overhead."""
        return self.max_upload_bytes + (1024 * 1024)

    @property
    def sync_database_url(self) -> str:
        """Alembic / script friendly sync DSN derived from the async DSN."""
        return self.database_url.replace("+asyncpg", "").replace("+aiosqlite", "")

    #: Configuration that must never reach a production boot.
    def assert_production_safe(self) -> list[str]:
        """Return configuration problems that must block a production boot.

        Anything that would silently weaken security (placeholder signing keys,
        wildcard CORS, mock integrations, ephemeral storage) is a hard failure:
        the API refuses to start rather than serving traffic insecurely.
        """
        errors: list[str] = []
        if not self.is_production:
            return errors

        if "change-me" in self.jwt_secret or len(self.jwt_secret) < 32:
            errors.append("JWT_SECRET must be set to a random value of at least 32 characters")
        if not self.is_https or "localhost" in self.frontend_url or "127.0.0.1" in self.frontend_url:
            errors.append("FRONTEND_URL must be a public https URL")
        if any(o == "*" for o in self.cors_origin_list):
            errors.append("CORS_ORIGINS must list explicit origins, never '*'")
        if self.mock_ai or self.mock_external:
            errors.append("MOCK_AI and MOCK_EXTERNAL must be false in production")
        if self.storage_backend == "local":
            errors.append("STORAGE_BACKEND must be s3 in production (local disk is ephemeral)")
        for name, value in (
            ("WHATSAPP_WEBHOOK_SECRET", self.whatsapp_webhook_secret),
            ("INBOUND_EMAIL_SECRET", self.inbound_email_secret),
        ):
            if not value or value.startswith("dev-") or len(value) < 24:
                errors.append(f"{name} must be a random value of at least 24 characters")
        if not (self.resend_api_key or self.brevo_api_key or self.smtp_host):
            errors.append(
                "Configure RESEND_API_KEY, BREVO_API_KEY, or SMTP_HOST to send RFQs in production"
            )
        return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
