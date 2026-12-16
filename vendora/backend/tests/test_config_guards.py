"""Production configuration must fail loudly, never silently weaken security."""

from __future__ import annotations

from app.config import Settings

SAFE_PRODUCTION = {
    "env": "production",
    "jwt_secret": "x" * 48,
    "frontend_url": "https://app.vendora.example",
    "app_base_url": "https://api.vendora.example",
    "cors_origins": "https://app.vendora.example",
    "mock_ai": False,
    "mock_external": False,
    "storage_backend": "s3",
    "whatsapp_webhook_secret": "w" * 32,
    "inbound_email_secret": "e" * 32,
    "resend_api_key": "re_live_example",
}


def _settings(**overrides) -> Settings:
    return Settings(**{**SAFE_PRODUCTION, **overrides})


def test_safe_production_config_has_no_errors():
    assert _settings().assert_production_safe() == []


def test_development_config_is_never_blocked():
    assert Settings(env="development").assert_production_safe() == []


def test_placeholder_jwt_secret_blocks_boot():
    problems = _settings(jwt_secret="dev-only-change-me-vendora-jwt-secret").assert_production_safe()
    assert any("JWT_SECRET" in problem for problem in problems)


def test_wildcard_cors_blocks_boot():
    problems = _settings(cors_origins="*").assert_production_safe()
    assert any("CORS_ORIGINS" in problem for problem in problems)


def test_mock_integrations_block_boot():
    problems = _settings(mock_ai=True).assert_production_safe()
    assert any("MOCK_AI" in problem for problem in problems)
    problems = _settings(mock_external=True).assert_production_safe()
    assert any("MOCK_EXTERNAL" in problem for problem in problems)


def test_local_storage_and_http_block_boot():
    assert any("STORAGE_BACKEND" in p for p in _settings(storage_backend="local").assert_production_safe())
    assert any(
        "FRONTEND_URL" in p for p in _settings(frontend_url="http://localhost:3000").assert_production_safe()
    )


def test_webhook_secrets_must_be_real():
    problems = _settings(whatsapp_webhook_secret="dev-whatsapp-webhook-secret").assert_production_safe()
    assert any("WHATSAPP_WEBHOOK_SECRET" in problem for problem in problems)


def test_email_provider_required():
    problems = _settings(resend_api_key="", brevo_api_key="", smtp_host="").assert_production_safe()
    assert any("RESEND_API_KEY" in problem for problem in problems)


def test_brevo_api_key_is_a_valid_production_email_provider():
    problems = _settings(resend_api_key="", brevo_api_key="xkeysib-example", smtp_host="").assert_production_safe()
    assert not any("email" in problem.lower() for problem in problems)
