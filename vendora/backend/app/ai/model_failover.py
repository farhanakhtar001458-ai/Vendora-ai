"""Automatic AI model failover — priority-based Gemini model chain.

The chain is ordered (primary first, fallbacks after). Each model has an
independent circuit breaker:

* A model that returns a retryable error (HTTP 429/5xx, timeout, transport
  failure, empty response) is marked **unavailable** for a cooldown window.
* Requests skip unavailable models and go straight to the next one — no
  manual user retry.
* A successful response closes the breaker, and the model returns to the
  pool automatically when the cooldown elapses.

Every transition is logged with structured fields so operations can see
which model was attempted, which failed (and why), which fallback served
the request, and the response time.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from app.config import settings

logger = logging.getLogger("vendora.ai.failover")

# Model IDs verified as currently supported (stable, no announced shutdown)
# by the Gemini API as of 2026-11. Only these may appear in a configured
# chain; anything else is rejected at load time so an unsupported ID can
# never be hardcoded into a request.
KNOWN_SUPPORTED_GEMINI_MODELS: frozenset[str] = frozenset(
    {
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    }
)

# Deprecated / shut-down models that must never be requested again.
DEPRECATED_GEMINI_MODELS: frozenset[str] = frozenset(
    {
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash-001",
        "gemini-2.0-flash-lite-001",
    }
)


@dataclass(slots=True)
class ModelState:
    """Circuit-breaker state for a single model in the chain."""

    name: str
    consecutive_failures: int = 0
    unavailable_until: float = 0.0  # epoch seconds; 0 = available
    last_error: str | None = None
    last_status_code: int | None = None
    total_successes: int = 0
    total_failures: int = 0
    total_requests: int = 0
    last_success_latency_ms: int = 0

    @property
    def is_available(self) -> bool:
        if self.unavailable_until <= 0:
            return True
        return time.monotonic() >= self.unavailable_until

    @property
    def cooldown_remaining_seconds(self) -> float:
        return max(0.0, self.unavailable_until - time.monotonic())


@dataclass
class ModelChain:
    """Ordered model chain with per-model circuit breakers."""

    models: list[ModelState] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.models:
            self.models = [ModelState(name=m) for m in default_chain()]

    def available_models(self) -> list[ModelState]:
        """Chain order, skipping models whose breaker is open."""
        return [m for m in self.models if m.is_available]

    def next_model(self, preferred: ModelState | None = None) -> ModelState | None:
        """First available model, preferring `preferred` when available."""
        if preferred is not None and preferred.is_available:
            return preferred
        for model in self.models:
            if model.is_available:
                return model
        return None

    def mark_failure(self, model: ModelState, *, status_code: int | None = None, error: str | None = None) -> None:
        model.consecutive_failures += 1
        model.total_failures += 1
        model.last_error = error
        model.last_status_code = status_code
        cooldown = max(0.0, float(settings.ai_model_cooldown_seconds))
        if cooldown > 0:
            model.unavailable_until = time.monotonic() + cooldown
        logger.warning(
            "ai_model_failover model=%s event=failed status_code=%s error=%s cooldown_s=%.1f",
            model.name,
            status_code,
            error or "unknown",
            cooldown,
        )

    def mark_success(self, model: ModelState, *, latency_ms: int) -> None:
        model.consecutive_failures = 0
        model.unavailable_until = 0.0
        model.last_error = None
        model.last_status_code = None
        model.total_successes += 1
        model.total_requests += 1
        model.last_success_latency_ms = latency_ms

    def status(self) -> list[dict[str, object]]:
        """Monitoring snapshot — model names and state only, never keys."""
        return [
            {
                "model": m.name,
                "available": m.is_available,
                "cooldown_remaining_s": round(m.cooldown_remaining_seconds, 1),
                "consecutive_failures": m.consecutive_failures,
                "total_successes": m.total_successes,
                "total_failures": m.total_failures,
                "last_status_code": m.last_status_code,
                "last_error": m.last_error,
                "last_success_latency_ms": m.last_success_latency_ms,
            }
            for m in self.models
        ]


_chain: ModelChain | None = None


def default_chain() -> list[str]:
    """Verified-current Gemini model chain, primary first."""
    return ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def _validate_model_id(model_id: str) -> bool:
    model_id = model_id.strip().lower()
    if model_id in DEPRECATED_GEMINI_MODELS:
        logger.error("ai_model_invalid model=%s reason=deprecated", model_id)
        return False
    if model_id in KNOWN_SUPPORTED_GEMINI_MODELS:
        return True
    # Unknown IDs are rejected: only verified-supported models may be used.
    logger.error("ai_model_invalid model=%s reason=unknown_or_unsupported", model_id)
    return False


def configured_chain() -> list[str]:
    """Parse + validate the configured chain; fall back to the default."""
    raw = (settings.ai_model_chain or "").strip()
    if not raw:
        return default_chain()
    candidates = [part.strip().lower() for part in raw.split(",") if part.strip()]
    valid = [m for m in candidates if _validate_model_id(m)]
    if not valid:
        logger.error("ai_model_chain invalid chain=%s reason=no_valid_models; using default chain", raw)
        return default_chain()
    if len(valid) != len(candidates):
        logger.warning(
            "ai_model_chain filtered invalid_models=%s kept=%s",
            [c for c in candidates if c not in valid],
            valid,
        )
    # De-duplicate while keeping order, never re-adding a primary.
    seen: set[str] = set()
    ordered: list[str] = []
    for model in valid:
        if model not in seen:
            seen.add(model)
            ordered.append(model)
    return ordered


def get_chain() -> ModelChain:
    """Process-wide singleton chain, built from the validated config."""
    global _chain
    if _chain is None:
        _chain = ModelChain(models=[ModelState(name=m) for m in configured_chain()])
        logger.info(
            "ai_model_chain configured models=%s timeout_s=%.1f cooldown_s=%.1f",
            [m.name for m in _chain.models],
            settings.ai_model_timeout_seconds,
            settings.ai_model_cooldown_seconds,
        )
    return _chain


def reset_chain() -> None:
    """Test hook: rebuild the singleton from current settings."""
    global _chain
    _chain = None


def primary_model() -> str:
    chain = get_chain()
    return chain.models[0].name if chain.models else default_chain()[0]


def log_request(
    *, attempted: list[str], failed: dict[str, int | None], succeeded: str | None, total_latency_ms: int
) -> None:
    """Structured monitoring log for one request across the whole chain."""
    if succeeded is None:
        logger.error(
            "ai_model_request_failed attempted=%s failed=%s latency_ms=%s",
            attempted,
            {k: (v if v is not None else "timeout_or_error") for k, v in failed.items()},
            total_latency_ms,
        )
    else:
        logger.info(
            "ai_model_request_succeeded attempted=%s failed=%s succeeded=%s latency_ms=%s",
            attempted,
            {k: (v if v is not None else "timeout_or_error") for k, v in failed.items()},
            succeeded,
            total_latency_ms,
        )


__all__ = [
    "KNOWN_SUPPORTED_GEMINI_MODELS",
    "ModelChain",
    "ModelState",
    "configured_chain",
    "default_chain",
    "get_chain",
    "log_request",
    "primary_model",
    "reset_chain",
]
