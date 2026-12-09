"""Authentication endpoints: register, login, refresh, logout, me, and org/team.

`/auth/register` provisions an Organization and its first ADMIN atomically.
Every subsequent query is scoped to the authenticated user's `org_id`.
"""

from __future__ import annotations

import logging
import secrets
import uuid

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    ACCESS_COOKIE_NAME,
    AdminUser,
    CurrentOrg,
    CurrentUser,
    DbSession,
)
from app.auth.security import (
    TokenError,
    access_token_expires_in,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.config import settings
from app.enums import AuditAction, UserRole
from app.models import Organization, User
from app.schemas.auth import AuthSession, LoginRequest, MeResponse, RefreshRequest, RegisterRequest
from app.schemas.common import ListEnvelope, OkResponse, page_bounds
from app.schemas.org import (
    OrganizationOut,
    OrgUpdateRequest,
    UserInviteRequest,
    UserInviteResponse,
    UserOut,
    UserUpdateRequest,
)
from app.services.audit_service import log_audit
from app.services.errors import VendoraHTTPError, conflict, not_found
from app.utils import utcnow

logger = logging.getLogger("vendora.auth")

router = APIRouter(prefix="/auth", tags=["auth"])
org_router = APIRouter(prefix="/org", tags=["organization"])

_ACCESS_COOKIE_MAX_AGE = 60 * 60 * 24 * 7  # refresh-window; access token itself expires sooner
_REFRESH_COOKIE_NAME = "vendora_refresh_token"
_COOKIE_COMMON = {
    "httponly": True,
    "secure": settings.is_production,
    "samesite": "lax",
    "path": "/",
}


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def _set_session_cookie(response: Response, access_token: str, request: Request) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=_ACCESS_COOKIE_MAX_AGE,
        **_COOKIE_COMMON,
    )


def _set_refresh_cookie(response: Response, refresh_token: str, request: Request) -> None:
    response.set_cookie(
        key=_REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=_ACCESS_COOKIE_MAX_AGE,
        **_COOKIE_COMMON,
    )


def _issue_session(user: User, org: Organization, response: Response, request: Request) -> AuthSession:
    access_token = create_access_token(user_id=user.id, org_id=user.org_id, role=user.role.value)
    refresh_token = create_refresh_token(user_id=user.id, org_id=user.org_id, role=user.role.value)
    # Both tokens travel as HttpOnly cookies, so client-side JavaScript (and
    # therefore any XSS payload) never sees them. The tokens are still returned
    # in the body for API clients that prefer Bearer auth.
    _set_session_cookie(response, access_token, request)
    _set_refresh_cookie(response, refresh_token, request)
    return AuthSession(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=access_token_expires_in(),
        user=UserOut.model_validate(user),
        organization=OrganizationOut.model_validate(org),
    )


def _temporary_password() -> str:
    """Deterministic-strength temporary password: 3 blocks + digits."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    block = lambda n: "".join(secrets.choice(alphabet) for _ in range(n))  # noqa: E731
    return f"{block(4)}-{block(4)}-{''.join(secrets.choice(digits) for _ in range(3))}"


async def _email_exists(db: AsyncSession, email: str) -> bool:
    stmt = select(func.count()).select_from(User).where(func.lower(User.email) == email.lower())
    return bool((await db.execute(stmt)).scalar_one())


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #


@router.post("/register", response_model=AuthSession, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthSession:
    """Create an Organization plus its first ADMIN user, then sign them in."""
    if await _email_exists(db, payload.email):
        raise conflict("An account with this email already exists", code="EMAIL_TAKEN")

    organization = Organization(
        name=payload.org_name.strip(),
        gstin=payload.gstin,
        address=payload.address,
        approval_threshold_amount=payload.approval_threshold_amount,
        currency=payload.currency,
    )
    db.add(organization)
    await db.flush()

    user = User(
        org_id=organization.id,
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise conflict("An account with this email already exists", code="EMAIL_TAKEN") from None

    await log_audit(
        db,
        org_id=organization.id,
        user_id=user.id,
        action=AuditAction.ORG_REGISTERED,
        entity_type="organization",
        entity_id=organization.id,
        metadata={"org_name": organization.name, "email": user.email},
        ip_address=_client_ip(request),
    )
    await db.commit()
    await db.refresh(user)
    await db.refresh(organization)

    logger.info("org_registered", extra={"org_id": str(organization.id), "user_id": str(user.id)})
    return _issue_session(user, organization, response, request)


@router.post("/login", response_model=AuthSession)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthSession:
    user = (
        await db.execute(select(User).where(func.lower(User.email) == payload.email.lower()))
    ).scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise VendoraHTTPError(401, "Incorrect email or password", code="INVALID_CREDENTIALS")
    if not user.is_active:
        raise VendoraHTTPError(403, "This account has been deactivated", code="USER_INACTIVE")

    # Lift legacy hashes (e.g. an older bcrypt cost, or Argon2 after switching
    # schemes) to the configured scheme on the next successful login.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    organization = (
        await db.execute(select(Organization).where(Organization.id == user.org_id))
    ).scalar_one_or_none()
    if organization is None or not organization.is_active:
        raise VendoraHTTPError(403, "Organization is not active", code="ORG_INACTIVE")

    user.last_login_at = utcnow()
    await log_audit(
        db,
        org_id=user.org_id,
        user_id=user.id,
        action=AuditAction.USER_LOGIN,
        entity_type="user",
        entity_id=user.id,
        metadata={"email": user.email},
        ip_address=_client_ip(request),
    )
    await db.commit()
    await db.refresh(user)

    return _issue_session(user, organization, response, request)


@router.post("/refresh", response_model=AuthSession)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthSession:
    token = payload.refresh_token or request.cookies.get("vendora_refresh_token")
    if not token:
        raise VendoraHTTPError(401, "Refresh token is required", code="REFRESH_TOKEN_MISSING")
    try:
        claims = decode_token(token, expected_type="refresh")
    except TokenError as exc:
        raise VendoraHTTPError(401, "Invalid or expired refresh token", code="INVALID_REFRESH_TOKEN") from exc

    try:
        user_id = uuid.UUID(str(claims["sub"]))
        org_id = uuid.UUID(str(claims["org_id"]))
    except (KeyError, ValueError) as exc:
        raise VendoraHTTPError(401, "Malformed refresh token", code="INVALID_REFRESH_TOKEN") from exc

    user = (
        await db.execute(select(User).where(User.id == user_id, User.org_id == org_id))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise VendoraHTTPError(401, "User is no longer active", code="USER_INACTIVE")

    organization = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one_or_none()
    if organization is None or not organization.is_active:
        raise VendoraHTTPError(403, "Organization is not active", code="ORG_INACTIVE")

    return _issue_session(user, organization, response, request)


@router.post("/logout", response_model=OkResponse)
async def logout(response: Response) -> OkResponse:
    for key in (ACCESS_COOKIE_NAME, _REFRESH_COOKIE_NAME):
        response.delete_cookie(
            key,
            path="/",
            httponly=True,
            secure=settings.is_production,
            samesite="lax",
        )
    return OkResponse(ok=True)


@router.get("/me", response_model=MeResponse)
async def me(user: CurrentUser, organization: CurrentOrg) -> MeResponse:
    return MeResponse(
        user=UserOut.model_validate(user), organization=OrganizationOut.model_validate(organization)
    )


# --------------------------------------------------------------------------- #
# Organization + team management
# --------------------------------------------------------------------------- #


@org_router.get("", response_model=OrganizationOut)
async def get_organization(organization: CurrentOrg) -> OrganizationOut:
    return OrganizationOut.model_validate(organization)


@org_router.patch("", response_model=OrganizationOut)
async def update_organization(
    payload: OrgUpdateRequest,
    organization: CurrentOrg,
    actor: AdminUser,
    db: DbSession,
) -> OrganizationOut:
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None and field in {"name", "approval_threshold_amount", "currency"}:
            continue
        setattr(organization, field, value)

    await log_audit(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.ORG_SETTINGS_UPDATED,
        entity_type="organization",
        entity_id=organization.id,
        metadata={"changed_fields": sorted(changes)},
    )
    await db.commit()
    await db.refresh(organization)
    return OrganizationOut.model_validate(organization)


@org_router.get("/users", response_model=ListEnvelope[UserOut])
async def list_users(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[UserOut]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    total = (
        await db.execute(select(func.count()).select_from(User).where(User.org_id == organization.id))
    ).scalar_one()
    rows = (
        (
            await db.execute(
                select(User)
                .where(User.org_id == organization.id)
                .order_by(User.created_at.asc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )
    return ListEnvelope[UserOut](
        items=[UserOut.model_validate(row) for row in rows],
        total=int(total),
        limit=safe_limit,
        offset=safe_offset,
    )


@org_router.post("/users", response_model=UserInviteResponse, status_code=status.HTTP_201_CREATED)
async def invite_user(
    payload: UserInviteRequest,
    organization: CurrentOrg,
    actor: AdminUser,
    db: DbSession,
) -> UserInviteResponse:
    if await _email_exists(db, payload.email):
        raise conflict("A user with this email already exists", code="EMAIL_TAKEN")

    generated: str | None = None
    password = payload.password
    if not password:
        generated = _temporary_password()
        password = generated

    user = User(
        org_id=organization.id,
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise conflict("A user with this email already exists", code="EMAIL_TAKEN") from None

    await log_audit(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.USER_INVITED,
        entity_type="user",
        entity_id=user.id,
        metadata={"email": user.email, "role": user.role.value},
    )
    await db.commit()
    await db.refresh(user)

    response = UserInviteResponse.model_validate(user)
    response.temporary_password = generated
    return response


@org_router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    organization: CurrentOrg,
    actor: AdminUser,
    db: DbSession,
) -> UserOut:
    target = (
        await db.execute(select(User).where(User.id == user_id, User.org_id == organization.id))
    ).scalar_one_or_none()
    if target is None:
        raise not_found("User")

    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if target.id == actor.id and changes.get("role") not in (None, UserRole.ADMIN):
        raise conflict("You cannot remove your own ADMIN role", code="LAST_ADMIN_SELF_DEMOTE")
    if target.id == actor.id and changes.get("is_active") is False:
        raise conflict("You cannot deactivate your own account", code="SELF_DEACTIVATION")

    password = changes.pop("password", None)
    if password:
        target.password_hash = hash_password(password)

    demoting_admin = target.role == UserRole.ADMIN and changes.get("role") not in (None, UserRole.ADMIN)
    deactivating_admin = target.role == UserRole.ADMIN and changes.get("is_active") is False
    if demoting_admin or deactivating_admin:
        active_admins = (
            await db.execute(
                select(func.count())
                .select_from(User)
                .where(
                    User.org_id == organization.id,
                    User.role == UserRole.ADMIN,
                    User.is_active.is_(True),
                )
            )
        ).scalar_one()
        if active_admins <= 1:
            raise conflict("The organization must keep at least one active ADMIN", code="LAST_ADMIN")

    for field, value in changes.items():
        setattr(target, field, value)

    await log_audit(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.USER_UPDATED,
        entity_type="user",
        entity_id=target.id,
        metadata={"changed_fields": sorted(changes) + (["password"] if password else [])},
    )
    await db.commit()
    await db.refresh(target)
    return UserOut.model_validate(target)


@org_router.delete("/users/{user_id}", response_model=OkResponse)
async def deactivate_user(
    user_id: uuid.UUID,
    organization: CurrentOrg,
    actor: AdminUser,
    db: DbSession,
) -> OkResponse:
    target = (
        await db.execute(select(User).where(User.id == user_id, User.org_id == organization.id))
    ).scalar_one_or_none()
    if target is None:
        raise not_found("User")
    if target.id == actor.id:
        raise conflict("You cannot deactivate your own account", code="SELF_DEACTIVATION")
    if target.role == UserRole.ADMIN:
        active_admins = (
            await db.execute(
                select(func.count())
                .select_from(User)
                .where(
                    User.org_id == organization.id,
                    User.role == UserRole.ADMIN,
                    User.is_active.is_(True),
                )
            )
        ).scalar_one()
        if active_admins <= 1:
            raise conflict("The organization must keep at least one active ADMIN", code="LAST_ADMIN")

    target.is_active = False
    await log_audit(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.USER_DEACTIVATED,
        entity_type="user",
        entity_id=target.id,
        metadata={"email": target.email},
    )
    await db.commit()
    return OkResponse(ok=True)


__all__ = ["router", "org_router"]
