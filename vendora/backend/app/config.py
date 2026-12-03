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
    whatsapp_token: str = Field(default="", validation_alias=AliasChoices("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_TOKEN"))
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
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

    # --- AI voice procurement -------------------------------------------
    # `voice_enabled=None` means "enabled outside production"; a production boot with no
    # telephony credentials therefore keeps working exactly as before.
    voice_enabled: bool | None = None
    #: Run the durable job worker inside the API process (None = on outside tests).
    voice_worker_enabled: bool | None = None
    voice_provider: str = "mock"  # mock | twilio | exotel
    voice_agent_name: str = "Vendora AI"
    voice_agent_model: str = ""  # blank = use AI_MODEL
    voice_agent_language: str = "en-IN"  # en-IN | hi-IN | hinglish
    voice_call_timeout: int = 30  # ring timeout, seconds
    voice_hold_timeout: int = 120  # max seconds a vendor waits on hold
    voice_max_concurrent_calls: int = 5
    voice_max_call_attempts: int = 2
    voice_retry_delay_seconds: int = 300
    voice_daily_call_limit: int = 200  # per organisation
    voice_campaign_start_limit_per_hour: int = 10
    voice_recording_enabled: bool = False
    voice_recording_consent_required: bool = True
    voice_live_transcription_enabled: bool = False
    voice_speech_mode: str = "provider"  # provider | media_stream
    voice_stt_provider: str = "openai"  # openai | mock
    voice_tts_provider: str = "openai"  # openai | mock | provider
    voice_stt_model: str = "whisper-1"
    voice_tts_model: str = "tts-1"
    voice_tts_voice: str = "nova"
    voice_calling_window_start: int = 9  # local hour, inclusive
    voice_calling_window_end: int = 21  # local hour, exclusive
    voice_timezone: str = "Asia/Kolkata"
    voice_data_retention_days: int = 180
    voice_webhook_secret: str = "dev-voice-webhook-secret"
    voice_token_secret: str = ""  # blank = derive from JWT_SECRET
    voice_encryption_key: str = ""  # blank = derive from JWT_SECRET (development only)
    voice_buyer_summary_max_chars: int = 900

    # --- Telephony: Twilio -------------------------------------------------
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_speech_model: str = "phone_call"
    twilio_voice: str = "Polly.Aditi"
    twilio_hold_music_url: str = ""

    # --- Telephony: Exotel -------------------------------------------------
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_account_sid: str = ""
    exotel_subdomain: str = "api.in.exotel.com"
    exotel_cpaas_base_url: str = "https://cpaas-api.in.exotel.com"
    exotel_caller_id: str = ""
    #: ExoML legs require a gRPC endpoint for leg events; see docs/voice_procurement_architecture.md
    exotel_leg_event_endpoint: str = ""
    exotel_hold_music_url: str = ""
    #: S3/HTTPS destination Exotel pushes recordings to (required for recording).
    exotel_recording_storage_url: str = ""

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
    def sync_database_url(self) -> str:
        """Alembic / script friendly sync DSN derived from the async DSN."""
        return self.database_url.replace("+asyncpg", "").replace("+aiosqlite", "")

    # --- Voice procurement helpers ---------------------------------------

    @property
    def voice_provider_name(self) -> str:
        return (self.voice_provider or "mock").strip().lower()

    @property
    def voice_is_enabled(self) -> bool:
        """Voice procurement is on by default everywhere except production."""
        if self.voice_enabled is not None:
            return self.voice_enabled
        return not self.is_production

    @property
    def voice_is_mock(self) -> bool:
        return self.voice_provider_name == "mock"

    @property
    def voice_worker_is_enabled(self) -> bool:
        if self.voice_worker_enabled is not None:
            return self.voice_worker_enabled
        return self.voice_is_enabled and not self.is_test

    def voice_missing_credentials(self) -> list[str]:
        """Names of the environment variables the selected provider still needs."""
        provider = self.voice_provider_name
        if provider == "twilio":
            required = {
                "TWILIO_ACCOUNT_SID": self.twilio_account_sid,
                "TWILIO_AUTH_TOKEN": self.twilio_auth_token,
                "TWILIO_PHONE_NUMBER": self.twilio_phone_number,
            }
        elif provider == "exotel":
            required = {
                "EXOTEL_API_KEY": self.exotel_api_key,
                "EXOTEL_API_TOKEN": self.exotel_api_token,
                "EXOTEL_ACCOUNT_SID": self.exotel_account_sid,
                "EXOTEL_CALLER_ID": self.exotel_caller_id,
                "EXOTEL_LEG_EVENT_ENDPOINT": self.exotel_leg_event_endpoint,
            }
        else:
            return []
        return sorted(name for name, value in required.items() if not value)

    def voice_public_url(self, path: str) -> str:
        """Absolute provider-facing URL for `path` (webhooks, TwiML, media streams)."""
        base = self.app_base_url.rstrip("/")
        return f"{base}{path if path.startswith('/') else '/' + path}"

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
        if not (self.resend_api_key or self.smtp_host):
            errors.append("Configure RESEND_API_KEY or SMTP_HOST to send RFQs in production")

        # Voice procurement: only enforced when it is switched on, so an existing
        # production deployment keeps booting until a provider is deliberately configured.
        if self.voice_is_enabled:
            provider = self.voice_provider_name
            if provider not in {"mock", "twilio", "exotel"}:
                errors.append("VOICE_PROVIDER must be one of: mock, twilio, exotel")
            elif provider == "mock":
                errors.append(
                    "VOICE_PROVIDER=mock cannot place calls in production; configure twilio "
                    "or exotel, or set VOICE_ENABLED=false"
                )
            else:
                missing = self.voice_missing_credentials()
                if missing:
                    errors.append("Voice provider credentials missing: " + ", ".join(missing))
                if not self.voice_encryption_key:
                    errors.append(
                        "VOICE_ENCRYPTION_KEY must be set when voice calling is enabled "
                        "(phone numbers are encrypted at rest)"
                    )
                if not self.voice_token_secret:
                    errors.append(
                        "VOICE_TOKEN_SECRET must be set when voice calling is enabled "
                        "(signs per-call provider URLs)"
                    )
                if (
                    not self.voice_webhook_secret
                    or self.voice_webhook_secret.startswith("dev-")
                    or len(self.voice_webhook_secret) < 24
                ):
                    errors.append("VOICE_WEBHOOK_SECRET must be a random value of at least 24 characters")
                if self.voice_speech_mode == "media_stream" and self.voice_stt_provider == "openai":
                    if not self.openai_api_key:
                        errors.append("OPENAI_API_KEY is required for VOICE_STT_PROVIDER=openai")
        return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
