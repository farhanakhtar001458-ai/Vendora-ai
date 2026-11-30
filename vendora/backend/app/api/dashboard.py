"""Dashboard KPIs, savings analytics and approval queue."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import PoStatus, QuoteStatus, RfqStatus
from app.models import PurchaseOrder, Quote, Rfq, User, Vendor
from app.schemas.dashboard import DashboardSummaryOut, PendingApprovalItem, SavingsPoint
from app.services import rfq_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_ACTIVE = [
    RfqStatus.DRAFT,
    RfqStatus.DISPATCHED,
    RfqStatus.COLLECTING_QUOTES,
    RfqStatus.UNDER_REVIEW,
    RfqStatus.NEGOTIATING,
    RfqStatus.APPROVED,
]


def _month_labels(count: int = 6) -> list[tuple[str, int, int]]:
    """Last `count` months as `(label, year, month)` oldest first."""
    today = date.today()
    labels: list[tuple[str, int, int]] = []
    year, month = today.year, today.month
    for _ in range(count):
        labels.append((date(year, month, 1).strftime("%b"), year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(labels))


@router.get("/summary", response_model=DashboardSummaryOut)
async def summary(organization: CurrentOrg, _user: CurrentUser, db: DbSession) -> DashboardSummaryOut:
    org_id = organization.id

    active_rfqs = (
        await db.execute(
            select(func.count()).select_from(Rfq).where(Rfq.org_id == org_id, Rfq.status.in_(_ACTIVE))
        )
    ).scalar_one()

    quotes_received = (
        await db.execute(
            select(func.count())
            .select_from(Quote)
            .where(Quote.org_id == org_id, Quote.status != QuoteStatus.REJECTED)
        )
    ).scalar_one()

    avg_confidence = (
        await db.execute(
            select(func.avg(Quote.confidence_score)).where(
                Quote.org_id == org_id, Quote.status != QuoteStatus.REJECTED
            )
        )
    ).scalar_one_or_none()

    pending_pos = list(
        (
            await db.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.org_id == org_id,
                    PurchaseOrder.status == PoStatus.PENDING_APPROVAL,
                )
            )
        )
        .scalars()
        .all()
    )

    issued_pos = list(
        (
            await db.execute(
                select(PurchaseOrder)
                .where(
                    PurchaseOrder.org_id == org_id,
                    PurchaseOrder.status == PoStatus.ISSUED,
                    PurchaseOrder.approved_at.is_not(None),
                )
                .order_by(PurchaseOrder.approved_at.desc())
            )
        )
        .scalars()
        .all()
    )
    total_po_value = sum((Decimal(str(po.total_amount)) for po in issued_pos), Decimal("0"))

    vendors_count = (
        await db.execute(
            select(func.count())
            .select_from(Vendor)
            .where(Vendor.org_id == org_id, Vendor.is_archived.is_(False))
        )
    ).scalar_one()

    status_rows = (
        await db.execute(select(Rfq.status, func.count()).where(Rfq.org_id == org_id).group_by(Rfq.status))
    ).all()
    status_breakdown = {
        (status.value if hasattr(status, "value") else str(status)): int(count)
        for status, count in status_rows
    }

    # ---- Savings: per decided RFQ compare highest vs winning landed cost -----
    savings_amount = Decimal("0")
    savings_percent_total = Decimal("0")
    decided_count = 0
    month_savings: dict[tuple[int, int], Decimal] = defaultdict(lambda: Decimal("0"))

    rfqs_with_pos = list(
        (
            await db.execute(
                select(Rfq).where(
                    Rfq.org_id == org_id,
                    Rfq.id.in_(
                        select(PurchaseOrder.rfq_id).where(
                            PurchaseOrder.org_id == org_id,
                            PurchaseOrder.status.in_([PoStatus.ISSUED, PoStatus.APPROVED]),
                        )
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    for rfq in rfqs_with_pos:
        quotes = list(
            (
                await db.execute(
                    select(Quote).where(Quote.rfq_id == rfq.id, Quote.status != QuoteStatus.REJECTED)
                )
            )
            .scalars()
            .all()
        )
        if len(quotes) < 2:
            decided_count += 1
            continue
        po = (
            (
                await db.execute(
                    select(PurchaseOrder).where(
                        PurchaseOrder.rfq_id == rfq.id,
                        PurchaseOrder.status.in_([PoStatus.ISSUED, PoStatus.APPROVED]),
                    )
                )
            )
            .scalars()
            .first()
        )
        highest_landed = max(Decimal(str(q.total_landed_cost)) for q in quotes)
        lowest_landed = min(Decimal(str(q.total_landed_cost)) for q in quotes)
        winning_landed = Decimal(str(po.total_amount)) if po is not None else lowest_landed
        saving = highest_landed - winning_landed
        if saving <= Decimal("0"):
            saving = max(Decimal("0"), highest_landed - lowest_landed)
        if highest_landed > 0:
            savings_percent_total += (saving / highest_landed) * Decimal("100")
        savings_amount += saving
        decided_count += 1

        when = (po.approved_at or po.created_at) if po is not None else rfq.created_at
        month_savings[(when.year, when.month)] += saving

    avg_savings_percent = (
        (savings_percent_total / Decimal(decided_count)).quantize(Decimal("0.01"))
        if decided_count
        else Decimal("0")
    )

    savings_series = [
        SavingsPoint(label=label, saved=float(month_savings.get((year, month), Decimal("0"))))
        for label, year, month in _month_labels(6)
    ]

    # ---- Recent RFQs --------------------------------------------------------
    recent = list(
        (await db.execute(select(Rfq).where(Rfq.org_id == org_id).order_by(Rfq.created_at.desc()).limit(5)))
        .scalars()
        .all()
    )
    quote_counts = dict(
        (
            await db.execute(
                select(Quote.rfq_id, func.count()).where(Quote.org_id == org_id).group_by(Quote.rfq_id)
            )
        ).all()
    )
    lowest = dict(
        (
            await db.execute(
                select(Quote.rfq_id, func.min(Quote.total_landed_cost))
                .where(Quote.org_id == org_id, Quote.status != QuoteStatus.REJECTED)
                .group_by(Quote.rfq_id)
            )
        ).all()
    )
    from app.models import RfqVendor

    vendor_counts = dict(
        (
            await db.execute(
                select(RfqVendor.rfq_id, func.count())
                .where(RfqVendor.org_id == org_id)
                .group_by(RfqVendor.rfq_id)
            )
        ).all()
    )
    creator_names = dict(
        (await db.execute(select(User.id, User.full_name).where(User.org_id == org_id))).all()
    )

    recent_rfqs = [
        rfq_service.build_rfq_out(
            row,
            vendor_count=int(vendor_counts.get(row.id, 0)),
            quote_count=int(quote_counts.get(row.id, 0)),
            lowest_landed_cost=lowest.get(row.id),
            currency=organization.currency,
            created_by_name=creator_names.get(row.created_by),
        )
        for row in recent
    ]

    pending_items: list[PendingApprovalItem] = []
    for po in pending_pos[:6]:
        rfq = (await db.execute(select(Rfq).where(Rfq.id == po.rfq_id))).scalar_one_or_none()
        vendor = (await db.execute(select(Vendor).where(Vendor.id == po.vendor_id))).scalar_one_or_none()
        pending_items.append(
            PendingApprovalItem(
                po_id=po.id,
                po_number=po.po_number,
                rfq_code=rfq.rfq_code if rfq else "—",
                vendor_name=vendor.company_name if vendor else "—",
                total_amount=float(po.total_amount),
                created_at=po.created_at,
                status=po.status.value,
            )
        )

    return DashboardSummaryOut(
        active_rfqs=int(active_rfqs),
        quotes_received=int(quotes_received),
        pending_approvals=len(pending_pos),
        total_po_value=float(total_po_value),
        approved_po_count=len(issued_pos),
        avg_savings_percent=float(avg_savings_percent),
        savings_amount=float(savings_amount),
        vendors_count=int(vendors_count),
        currency=organization.currency,
        avg_quote_confidence=float(avg_confidence or 0),
        status_breakdown=status_breakdown,
        savings_series=savings_series,
        recent_rfqs=recent_rfqs,
        pending_approval_items=pending_items,
    )


__all__ = ["router"]
