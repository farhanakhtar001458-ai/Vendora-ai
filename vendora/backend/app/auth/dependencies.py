"""Tenant-aware FastAPI auth dependencies.

`get_current_user`  -> authenticated `User` row (Bearer token or HttpOnly cookie)
`get_current_org`   -> the caller's `Organization` row (tenant boundary)
`require_roles([…])`-> role gate factory raising 403 for other roles
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import TokenError, decode_token
from app.config import settings
from app.db import get_db
from app.enums import UserRole
from app.models import Organization, User

bearer_scheme = HTTPBearer(auto_error=False)
ACCESS_COOKIE_NAME = "vendora_access_token"


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _extract_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    if credentials and credentials.scheme.lower() == "bearer":
        return credentials.credentials
    cookie = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie:
        return cookie
    return None


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    token = await _extract_token(request, credentials)
    if not token:
        raise _unauthorized()

    try:
        payload = decode_token(token, expected_type="access")
    except TokenError as exc:
        raise _unauthorized(str(exc)) from exc

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        org_id = uuid.UUID(str(payload["org_id"]))
    except (KeyError, ValueError) as exc:
        raise _unauthorized("Malformed token claims") from exc

    stmt = select(User).where(User.id == user_id, User.org_id == org_id)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise _unauthorized("User not found or inactive")

    # Expose the tenant on the request for logging / middleware.
    request.state.org_id = str(org_id)
    request.state.user_id = str(user.id)
    request.state.user_role = user.role.value
    return user


async def get_current_org(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Organization:
    org = (
        await db.execute(select(Organization).where(Organization.id == user.org_id))
    ).scalar_one_or_none()
    if org is None or not org.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Organization is not active"
        )
    return org


def require_roles(
    roles: Sequence[UserRole | str],
) -> Callable[..., Awaitable[User]]:
    """Dependency factory enforcing that the caller holds one of `roles`."""
    allowed = {r.value if isinstance(r, UserRole) else str(r) for r in roles}

    async def _guard(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role.value not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(sorted(allowed))}",
            )
        return user

    return _guard


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentOrg = Annotated[Organization, Depends(get_current_org)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_roles([UserRole.ADMIN]))]
BuyerUser = Annotated[User, Depends(require_roles([UserRole.ADMIN, UserRole.BUYER]))]
ApproverUser = Annotated[User, Depends(require_roles([UserRole.ADMIN, UserRole.APPROVER]))]

__all__ = [
    "ACCESS_COOKIE_NAME",
    "AdminUser",
    "ApproverUser",
    "BuyerUser",
    "CurrentOrg",
    "CurrentUser",
    "DbSession",
    "bearer_scheme",
    "get_current_org",
    "get_current_user",
    "require_roles",
    "settings",
]
