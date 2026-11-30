"""Deterministic demo dataset for Vendora.

Used by `scripts/seed.py` and by the integration test-suite so both produce the
same organisation, users, vendors, RFQs and quotes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import hash_password
from app.enums import (
    DispatchChannel,
    DispatchStatus,
    QuoteStatus,
    RfqStatus,
    UserRole,
)
from app.models import Organization, Quote, Rfq, RfqVendor, User, Vendor
from app.services import scoring_service
from app.services.costing import compute_landed_cost

DEMO_ORG = {
    "name": "Northforge Industries",
    "gstin": "27AABCN1234F1Z5",
    "address": "Plot 42, MIDC Bhosari, Pune, Maharashtra 411026",
    "approval_threshold_amount": Decimal("200000.00"),
    "currency": "INR",
}

DEMO_USERS = [
    ("admin@northforge.example", "Aarav Menon", UserRole.ADMIN, "Vendora@2026"),
    ("buyer@northforge.example", "Priya Sharma", UserRole.BUYER, "Vendora@2026"),
    ("approver@northforge.example", "Rahul Iyer", UserRole.APPROVER, "Vendora@2026"),
]

VENDOR_SEED = [
    # company, contact, email, whatsapp, gstin, category, city, rating, avg_delivery_days
    (
        "Shreeji Metals Pvt Ltd",
        "Nikhil Patel",
        "sales@shreejimetals.example",
        "+919820011001",
        "27AAACS1111A1Z2",
        "Raw Material",
        "Mumbai",
        "4.6",
        6,
    ),
    (
        "Deccan Steel Traders",
        "Farhan Qureshi",
        "quotes@deccansteel.example",
        "+919820011002",
        "29AAACD2222B1Z3",
        "Raw Material",
        "Bengaluru",
        "4.1",
        9,
    ),
    (
        "Bharat Alloys & Co",
        "Meera Deshpande",
        "info@bharatalloys.example",
        "+919820011003",
        "24AAACB3333C1Z4",
        "Raw Material",
        "Ahmedabad",
        "3.8",
        12,
    ),
    (
        "PackWell Industries",
        "Sanjay Rao",
        "rnfq@packwell.example",
        "+919820011004",
        "33AAACP4444D1Z5",
        "Packaging",
        "Chennai",
        "4.4",
        7,
    ),
    (
        "EcoCarton Solutions",
        "Divya Nair",
        "supply@ecocarton.example",
        "+919820011005",
        "36AAACE5555E1Z6",
        "Packaging",
        "Hyderabad",
        "4.2",
        8,
    ),
    (
        "TransLink Logistics",
        "Vikram Sethi",
        "ops@translink.example",
        "+919820011006",
        "07AAACT6666F1Z7",
        "Services",
        "Delhi",
        "3.9",
        5,
    ),
    (
        "Precision Fasteners Ltd",
        "Anita Kulkarni",
        "desk@precisionfast.example",
        "+919820011007",
        "27AAACF7777G1Z8",
        "Components",
        "Pune",
        "4.7",
        10,
    ),
    (
        "Gujarat Polymers LLP",
        "Harsh Mehta",
        "sales@gujpolymers.example",
        "+919820011008",
        "24AAACG8888H1Z9",
        "Raw Material",
        "Surat",
        "4.0",
        11,
    ),
]

RFQ_SEED = [
    {
        "key": "steel",
        "title": "MS Angle 50x50x5 for Fabrication Bay",
        "item_name": "MS Angle 50x50x5mm",
        "quantity": Decimal("1200"),
        "unit": "KG",
        "specs": "IS 2062 E250A, hot rolled, mill test certificate required, tolerance +/- 2%",
        "target_budget": Decimal("98000.00"),
        "deadline_days": 12,
        "status": RfqStatus.UNDER_REVIEW,
        "vendors": ["Shreeji Metals Pvt Ltd", "Deccan Steel Traders", "Bharat Alloys & Co"],
        "quotes": [
            (
                "Shreeji Metals Pvt Ltd",
                "72.50",
                "18.00",
                "1800.00",
                15,
                7,
                0.94,
                [
                    {
                        "code": "LEAD_TIME_TIGHT",
                        "severity": "warning",
                        "message": "Delivery is 3 days before the deadline",
                    }
                ],
            ),
            (
                "Deccan Steel Traders",
                "68.90",
                "18.00",
                "4600.00",
                30,
                11,
                0.91,
                [
                    {
                        "code": "HIGH_FREIGHT",
                        "severity": "danger",
                        "message": "Freight is 5.6% of subtotal, 25% above the 4.5% category benchmark",
                    },
                    {
                        "code": "LEAD_TIME_TIGHT",
                        "severity": "warning",
                        "message": "Delivery cuts the deadline window to 1 day",
                    },
                ],
            ),
            (
                "Bharat Alloys & Co",
                "79.00",
                "12.00",
                "900.00",
                21,
                14,
                0.72,
                [
                    {
                        "code": "MISSING_GST",
                        "severity": "danger",
                        "message": "GST quoted at 12% but MS angle attracts 18%",
                    },
                    {
                        "code": "OVER_TARGET_BUDGET",
                        "severity": "warning",
                        "message": "Landed cost exceeds the target budget",
                    },
                ],
            ),
        ],
    },
    {
        "key": "packaging",
        "title": "5-Ply Printed Export Cartons - Q1 Cycle",
        "item_name": "5-Ply Printed Export Carton 600x400x400mm",
        "quantity": Decimal("8000"),
        "unit": "NOS",
        "specs": "5-ply virgin kraft, 3-colour flexo print, 150 kg burst strength, ISTA-3A drop tested",
        "target_budget": Decimal("420000.00"),
        "deadline_days": 20,
        "status": RfqStatus.COLLECTING_QUOTES,
        "vendors": ["PackWell Industries", "EcoCarton Solutions"],
        "quotes": [
            ("PackWell Industries", "46.20", "18.00", "7500.00", 45, 14, 0.88, []),
            # no quote -> demonstrates the pending-quote state in the UI
        ],
    },
]


async def seed_database(session: AsyncSession, *, with_quotes: bool = True) -> dict[str, object]:
    """Seed the demo tenant. Idempotent: re-running returns existing records."""
    org = (
        await session.execute(select(Organization).where(Organization.name == DEMO_ORG["name"]))
    ).scalar_one_or_none()
    if org is None:
        org = Organization(**DEMO_ORG)
        session.add(org)
        await session.flush()

    users: dict[str, User] = {}
    for email, full_name, role, password in DEMO_USERS:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(
                org_id=org.id,
                email=email,
                full_name=full_name,
                role=role,
                password_hash=hash_password(password),
                is_active=True,
            )
            session.add(user)
            await session.flush()
        users[role.value] = user

    vendors: dict[str, Vendor] = {}
    for company, contact, email, wa, gstin, category, city, rating, avg_days in VENDOR_SEED:
        vendor = (
            await session.execute(
                select(Vendor).where(Vendor.org_id == org.id, Vendor.company_name == company)
            )
        ).scalar_one_or_none()
        if vendor is None:
            vendor = Vendor(
                org_id=org.id,
                company_name=company,
                contact_name=contact,
                email=email,
                whatsapp_number=wa,
                gstin=gstin,
                category=category,
                city=city,
                rating=Decimal(rating),
                avg_delivery_days=avg_days,
            )
            session.add(vendor)
            await session.flush()
        vendors[company] = vendor

    today = datetime.now(UTC).date()
    created_rfqs: list[Rfq] = []
    for index, spec in enumerate(RFQ_SEED, start=1):
        code = f"VND-RFQ-{today.year}-{index:04d}"
        rfq = (
            await session.execute(select(Rfq).where(Rfq.org_id == org.id, Rfq.rfq_code == code))
        ).scalar_one_or_none()
        if rfq is None:
            rfq = Rfq(
                org_id=org.id,
                created_by=users[UserRole.BUYER.value].id,
                rfq_code=code,
                title=spec["title"],
                item_name=spec["item_name"],
                quantity=spec["quantity"],
                unit=spec["unit"],
                specs=spec["specs"],
                target_budget=spec["target_budget"],
                deadline=today + timedelta(days=spec["deadline_days"]),
                status=spec["status"],
            )
            session.add(rfq)
            await session.flush()

            for vendor_name in spec["vendors"]:
                session.add(
                    RfqVendor(
                        org_id=org.id,
                        rfq_id=rfq.id,
                        vendor_id=vendors[vendor_name].id,
                        dispatch_channel=DispatchChannel.BOTH,
                        dispatch_status=DispatchStatus.SENT,
                        dispatch_reference=f"MOCK-SENT-{vendor_name[:6].upper()}",
                    )
                )
            await session.flush()

            seeded_quotes: list[Quote] = []
            if with_quotes:
                for row in spec["quotes"]:
                    vendor_name, unit_price, gst, freight, credit, delivery, confidence, anomalies = row
                    unit_price_d = Decimal(unit_price)
                    vendor_obj = vendors[vendor_name]
                    landed = compute_landed_cost(
                        unit_price=unit_price_d,
                        quantity=rfq.quantity,
                        freight_cost=Decimal(freight),
                        gst_percent=Decimal(gst),
                    )
                    quote_row = Quote(
                        org_id=org.id,
                        rfq_id=rfq.id,
                        vendor_id=vendor_obj.id,
                        unit_price=unit_price_d,
                        gst_percent=Decimal(gst),
                        freight_cost=Decimal(freight),
                        quantity=rfq.quantity,
                        total_landed_cost=landed,
                        credit_days=credit,
                        delivery_days=delivery,
                        validity_date=today + timedelta(days=21),
                        ai_score=Decimal("0.00"),
                        confidence_score=Decimal(str(confidence)),
                        anomalies_json=anomalies,
                        raw_text=(
                            f"Quotation from {vendor_name} for {rfq.item_name}: "
                            f"rate {unit_price}/unit, freight {freight}, GST {gst}%, "
                            f"payment {credit} days, delivery {delivery} days."
                        ),
                        status=QuoteStatus.PARSED,
                        source_channel=DispatchChannel.EMAIL,
                    )
                    quote_row.vendor = vendor_obj
                    session.add(quote_row)
                    seeded_quotes.append(quote_row)
            await session.flush()
            if seeded_quotes:
                await scoring_service.recalculate_rfq_scores(session, rfq, seeded_quotes)
        created_rfqs.append(rfq)

    await session.commit()
    return {
        "organization": org,
        "users": users,
        "vendors": vendors,
        "rfqs": created_rfqs,
    }
