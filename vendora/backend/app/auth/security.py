"""Password hashing, JWT issuance and token primitives shared by the auth module.

Hashing is bcrypt by default (`PASSWORD_HASH_SCHEME=bcrypt`, 12 rounds) with
Argon2id available via `PASSWORD_HASH_SCHEME=argon2`. `verify_password`
transparently accepts a hash from either scheme, so switching algorithms never
locks existing users out.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from jose import JWTError, jwt

from app.config import settings

TokenType = Literal["access", "refresh"]

_BCRYPT_ROUNDS = 12
_BCRYPT_MAX_BYTES = 72
_argon2_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)


class TokenError(Exception):
    """Raised when a JWT cannot be trusted."""


def _bcrypt_bytes(password: str) -> bytes:
    # bcrypt only consumes the first 72 bytes; truncate deterministically.
    return password.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def hash_password(plain_password: str) -> str:
    if not plain_password or len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if settings.password_hash_scheme.lower() == "argon2":
        return _argon2_hasher.hash(plain_password)
    return bcrypt.hashpw(_bcrypt_bytes(plain_password), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode()


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        if password_hash.startswith("$argon2"):
            return _argon2_hasher.verify(password_hash, plain_password)
        return bcrypt.checkpw(_bcrypt_bytes(plain_password), password_hash.encode())
    except (ValueError, VerifyMismatchError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when a stored hash should be upgraded to the configured scheme."""
    scheme = settings.password_hash_scheme.lower()
    if scheme == "argon2":
        return not password_hash.startswith("$argon2")
    return password_hash.startswith("$argon2")


def _create_token(
    subject: str,
    org_id: str,
    role: str,
    token_type: TokenType,
    expires_delta: timedelta,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "org_id": org_id,
        "role": role,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": uuid.uuid4().hex,
        "iss": "vendora",
        "aud": "vendora-api",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(*, user_id: uuid.UUID | str, org_id: uuid.UUID | str, role: str) -> str:
    return _create_token(
        str(user_id),
        str(org_id),
        role,
        "access",
        timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(*, user_id: uuid.UUID | str, org_id: uuid.UUID | str, role: str) -> str:
    return _create_token(
        str(user_id),
        str(org_id),
        role,
        "refresh",
        timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str, *, expected_type: TokenType | None = None) -> dict[str, Any]:
    """Decode and validate a Vendora JWT. Raises `TokenError` when invalid."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience="vendora-api",
            issuer="vendora",
        )
    except JWTError as exc:
        raise TokenError(f"Invalid token: {exc}") from exc

    if expected_type and payload.get("type") != expected_type:
        raise TokenError(f"Expected a {expected_type} token")
    if not payload.get("sub") or not payload.get("org_id"):
        raise TokenError("Token is missing required claims")
    return payload


def access_token_expires_in() -> int:
    return settings.access_token_expire_minutes * 60
