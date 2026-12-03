"""Encryption, signing and masking helpers for the voice procurement module.

* Phone numbers are encrypted at rest with Fernet (AES-128-CBC + HMAC) through the
  :class:`EncryptedString` SQLAlchemy type. The key comes from ``VOICE_ENCRYPTION_KEY``;
  when it is unset a key is derived from ``JWT_SECRET`` and a warning is logged once, so
  development keeps working without extra configuration.
* Per-call provider URLs (TwiML / ExoML / announcements) are signed with an HMAC so a
  third party who guesses a call id cannot drive the call or join a conference.
* Verification codes are stored as salted hashes, never in clear text.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.types import String, TypeDecorator

from app.config import settings

logger = logging.getLogger("vendora.crypto")

_NON_DIGITS = re.compile(r"\D+")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_warned_derived_key = False


class VoiceCryptoError(RuntimeError):
    """Raised when protected data cannot be encrypted, decrypted or verified."""


def _derive(material: str, label: str) -> bytes:
    digest = hashlib.sha256(f"{label}:{material}".encode()).digest()
    return base64.urlsafe_b64encode(digest)


def _key_material() -> str:
    global _warned_derived_key
    if settings.voice_encryption_key:
        return settings.voice_encryption_key
    if not _warned_derived_key:
        _warned_derived_key = True
        logger.warning(
            "voice_encryption_key_missing: deriving the phone-number encryption key from "
            "JWT_SECRET. Set VOICE_ENCRYPTION_KEY before storing production phone numbers."
        )
    return f"derived:{settings.jwt_secret}"


@lru_cache(maxsize=4)
def _fernet(material: str) -> Fernet:
    raw = material.encode("utf-8")
    try:
        return Fernet(raw)  # a proper 32-byte urlsafe-base64 key
    except (ValueError, TypeError):
        return Fernet(_derive(material, "vendora-voice-encryption"))


def encrypt(value: str | None) -> str | None:
    """Encrypt a short secret (phone number) for storage."""
    if value is None or value == "":
        return None
    return _fernet(_key_material()).encrypt(str(value).encode("utf-8")).decode("ascii")


def decrypt(value: str | None) -> str | None:
    """Decrypt a value written by :func:`encrypt`."""
    if value is None or value == "":
        return None
    try:
        return _fernet(_key_material()).decrypt(str(value).encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError) as exc:
        raise VoiceCryptoError(
            "Stored phone data cannot be decrypted with the current VOICE_ENCRYPTION_KEY"
        ) from exc


class EncryptedString(TypeDecorator):
    """A ``String`` column whose value is Fernet-encrypted on write and decrypted on read."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:  # noqa: ANN001
        return encrypt(value)

    def process_result_value(self, value: str | None, dialect) -> str | None:  # noqa: ANN001
        try:
            return decrypt(value)
        except VoiceCryptoError:
            # A rotated or missing key must not turn every request that touches the row
            # into a 500. The number reads as absent (the masked column still shows it),
            # the caller is told the phone is missing, and the misconfiguration is logged.
            logger.error(
                "voice_phone_decrypt_failed: stored phone data is unreadable with the current "
                "VOICE_ENCRYPTION_KEY"
            )
            return None


# --------------------------------------------------------------------------- #
# Phone numbers
# --------------------------------------------------------------------------- #


def normalise_e164(value: str | None, *, default_country_code: str = "91") -> str | None:
    """Return ``+<country><number>`` for a dialable number, or ``None`` when invalid."""
    if not value:
        return None
    digits = _NON_DIGITS.sub("", str(value))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10:
        digits = f"{default_country_code}{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        digits = f"{default_country_code}{digits[1:]}"
    candidate = f"+{digits}"
    return candidate if _E164_RE.match(candidate) else None


def mask_phone(value: str | None) -> str | None:
    """``+919820011001`` → ``+91••••••1001``; never reveals more than the last four digits."""
    if not value:
        return None
    digits = _NON_DIGITS.sub("", str(value))
    if len(digits) < 6:
        return "•" * len(digits)
    tail = digits[-4:]
    head = digits[: max(len(digits) - 10, 2)]
    return f"+{head}{'•' * max(len(digits) - len(head) - 4, 1)}{tail}"


# --------------------------------------------------------------------------- #
# Signed URLs and one-time codes
# --------------------------------------------------------------------------- #


def _signing_secret() -> str:
    return settings.voice_token_secret or settings.jwt_secret


def sign(payload: str) -> str:
    """Return the URL-safe HMAC-SHA256 signature of ``payload``."""
    digest = hmac.new(_signing_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256)
    return base64.urlsafe_b64encode(digest.digest()).decode("ascii").rstrip("=")


def verify(payload: str, signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(sign(payload), signature)


def hash_code(code: str) -> str:
    """Salted hash of a verification code (constant-time comparable)."""
    return hmac.new(_signing_secret().encode("utf-8"), code.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_code(code: str, code_hash: str | None) -> bool:
    if not code or not code_hash:
        return False
    return hmac.compare_digest(hash_code(code), code_hash)


def generate_code(length: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(length))


__all__ = [
    "EncryptedString",
    "VoiceCryptoError",
    "decrypt",
    "encrypt",
    "generate_code",
    "hash_code",
    "mask_phone",
    "normalise_e164",
    "sign",
    "verify",
    "verify_code",
]
