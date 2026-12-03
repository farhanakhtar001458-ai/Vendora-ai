"""Tenant-scoped vendor directory CRUD."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.config import settings
from app.crypto import mask_phone, normalise_e164
from app.enums import AuditAction
from app.models import Vendor
from app.schemas.common import ListEnvelope, OkResponse, page_bounds
from app.schemas.vendor import VendorCategories, VendorCreate, VendorOut, VendorUpdate
from app.services.errors import (
    bad_request,
    conflict,
    forbidden,
    not_found,
    service_unavailable,
    unprocessable,
)
from app.services.rfq_service import audit_quietly
from app.utils import utcnow

router = APIRouter(prefix="/vendors", tags=["vendors"])

_VENDOR_MANAGER_ROLES = {"ADMIN", "BUYER"}


def _assert_can_manage_vendors(actor) -> None:  # noqa: ANN001 - User row
    if actor.role.value not in _VENDOR_MANAGER_ROLES:
        raise forbidden("Only ADMIN or BUYER can manage vendors", code="ROLE_FORBIDDEN")


@router.get("", response_model=ListEnvelope[VendorOut])
async def list_vendors(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    search: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=80),
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[VendorOut]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    conditions = [Vendor.org_id == organization.id]
    if not include_archived:
        conditions.append(Vendor.is_archived.is_(False))
    if search:
        term = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Vendor.company_name).like(term),
                func.lower(func.coalesce(Vendor.contact_name, "")).like(term),
                func.lower(func.coalesce(Vendor.city, "")).like(term),
                func.lower(func.coalesce(Vendor.category, "")).like(term),
            )
        )
    if category:
        conditions.append(func.lower(Vendor.category) == category.strip().lower())

    total = (await db.execute(select(func.count()).select_from(Vendor).where(*conditions))).scalar_one()
    rows = (
        (
            await db.execute(
                select(Vendor)
                .where(*conditions)
                .order_by(Vendor.rating.desc(), Vendor.company_name.asc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )
    return ListEnvelope[VendorOut](
        items=[VendorOut.model_validate(row) for row in rows],
        total=int(total),
        limit=safe_limit,
        offset=safe_offset,
    )


@router.get("/categories", response_model=VendorCategories)
async def list_categories(organization: CurrentOrg, _user: CurrentUser, db: DbSession) -> VendorCategories:
    rows = (
        (
            await db.execute(
                select(Vendor.category)
                .where(Vendor.org_id == organization.id, Vendor.category.is_not(None))
                .distinct()
                .order_by(Vendor.category.asc())
            )
        )
        .scalars()
        .all()
    )
    return VendorCategories(items=[r for r in rows if r])


def _apply_consent(vendor: Vendor, consent: bool) -> None:
    """Record when and how the vendor's permission to be called was obtained."""
    vendor.voice_consent = consent
    vendor.voice_consent_at = utcnow() if consent else None
    vendor.voice_consent_source = "buyer_record" if consent else None


def _voice_fields(phone: str | None, consent: bool | None) -> dict[str, object]:
    """Validate the voice number and build the encrypted + masked pair."""
    fields: dict[str, object] = {"phone": None, "phone_masked": None}
    if phone:
        if settings.is_production and not settings.voice_encryption_key:
            # Never fall back to a JWT_SECRET-derived key in production: numbers written
            # that way could not be read again once a real key is configured.
            raise service_unavailable(
                "Phone numbers cannot be stored until VOICE_ENCRYPTION_KEY is configured",
                code="VOICE_ENCRYPTION_KEY_MISSING",
            )
        normalised = normalise_e164(phone)
        if normalised is None:
            raise unprocessable(
                "Phone number must be a 10-digit Indian mobile or an international number with country code",
                code="INVALID_PHONE",
            )
        fields = {"phone": normalised, "phone_masked": mask_phone(normalised)}
    if consent is not None:
        fields.update(_consent_fields(consent))
    return fields


def _consent_fields(consent: bool) -> dict[str, object]:
    return {
        "voice_consent": consent,
        "voice_consent_at": utcnow() if consent else None,
        "voice_consent_source": "buyer_record" if consent else None,
    }


@router.post("", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
async def create_vendor(
    payload: VendorCreate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> VendorOut:
    _assert_can_manage_vendors(actor)

    duplicate = (
        await db.execute(
            select(func.count())
            .select_from(Vendor)
            .where(
                Vendor.org_id == organization.id,
                func.lower(Vendor.company_name) == payload.company_name.strip().lower(),
                Vendor.is_archived.is_(False),
            )
        )
    ).scalar_one()
    if duplicate:
        raise conflict("A vendor with this company name already exists", code="VENDOR_EXISTS")

    vendor = Vendor(
        org_id=organization.id,
        company_name=payload.company_name.strip(),
        contact_name=payload.contact_name,
        email=str(payload.email).lower() if payload.email else None,
        whatsapp_number=payload.whatsapp_number,
        gstin=payload.gstin,
        category=payload.category,
        city=payload.city,
        rating=payload.rating,
        avg_delivery_days=payload.avg_delivery_days,
        **_voice_fields(payload.phone, payload.voice_consent),
        min_order_quantity=payload.min_order_quantity,
        availability_status=payload.availability_status,
    )
    db.add(vendor)
    await db.flush()
    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.VENDOR_CREATED,
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"company_name": vendor.company_name, "category": vendor.category},
    )
    await db.commit()
    await db.refresh(vendor)
    return VendorOut.model_validate(vendor)


@router.get("/{vendor_id}", response_model=VendorOut)
async def get_vendor(
    vendor_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession
) -> VendorOut:
    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == organization.id))
    ).scalar_one_or_none()
    if vendor is None:
        raise not_found("Vendor")
    return VendorOut.model_validate(vendor)


@router.patch("/{vendor_id}", response_model=VendorOut)
async def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> VendorOut:
    _assert_can_manage_vendors(actor)

    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == organization.id))
    ).scalar_one_or_none()
    if vendor is None:
        raise not_found("Vendor")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise bad_request("No fields supplied", code="EMPTY_UPDATE")
    if "company_name" in changes and changes["company_name"] is not None:
        cleaned_name = changes["company_name"].strip()
        duplicate = (
            await db.execute(
                select(func.count())
                .select_from(Vendor)
                .where(
                    Vendor.org_id == organization.id,
                    Vendor.id != vendor.id,
                    func.lower(Vendor.company_name) == cleaned_name.lower(),
                    Vendor.is_archived.is_(False),
                )
            )
        ).scalar_one()
        if duplicate:
            raise conflict("A vendor with this company name already exists", code="VENDOR_EXISTS")
        changes["company_name"] = cleaned_name
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"]).lower()
    if "phone" in changes or "voice_consent" in changes:
        consent = changes.pop("voice_consent", None)
        phone = changes.pop("phone", None)
        # An explicit `phone: null` clears the number; omitting the field leaves it alone.
        if "phone" in payload.model_fields_set:
            changes.update(_voice_fields(phone, consent))
        elif consent is not None:
            _apply_consent(vendor, consent)
    for field, value in changes.items():
        if value is None and field in {"company_name", "rating", "avg_delivery_days", "is_archived"}:
            continue
        setattr(vendor, field, value)

    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.VENDOR_UPDATED,
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"changed_fields": sorted(changes)},
    )
    await db.commit()
    await db.refresh(vendor)
    return VendorOut.model_validate(vendor)


@router.delete("/{vendor_id}", response_model=OkResponse)
async def archive_vendor(
    vendor_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> OkResponse:
    _assert_can_manage_vendors(actor)

    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == vendor_id, Vendor.org_id == organization.id))
    ).scalar_one_or_none()
    if vendor is None:
        raise not_found("Vendor")

    vendor.is_archived = True
    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.VENDOR_ARCHIVED,
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"company_name": vendor.company_name},
    )
    await db.commit()
    return OkResponse(ok=True)


__all__ = ["router"]
