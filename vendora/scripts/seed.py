#!/usr/bin/env python3
"""Seed the Vendora demo tenant.

Usage:
    python scripts/seed.py                # idempotent demo seed
    python scripts/seed.py --reset-demo   # delete + recreate the demo org

Credentials created (see README):
    admin@northforge.example    / Vendora@2026   (ADMIN)
    buyer@northforge.example    / Vendora@2026   (BUYER)
    approver@northforge.example / Vendora@2026   (APPROVER)
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import delete, select  # noqa: E402

from app.db import SessionLocal, dispose_engine  # noqa: E402
from app.models import Organization  # noqa: E402
from app.seeder import DEMO_ORG, seed_database  # noqa: E402


async def main(reset_demo: bool) -> int:
    async with SessionLocal() as session:
        if reset_demo:
            org = (
                await session.execute(
                    select(Organization).where(Organization.name == DEMO_ORG["name"])
                )
            ).scalar_one_or_none()
            if org is not None:
                await session.execute(delete(Organization).where(Organization.id == org.id))
                await session.commit()
                print(f"[seed] removed existing '{DEMO_ORG['name']}' tenant")

        result = await seed_database(session)
        org = result["organization"]
        print("[seed] organization :", org.name, f"(threshold {org.currency} {org.approval_threshold_amount:,.2f})")
        for role, user in result["users"].items():
            print(f"[seed]   {role:<8} : {user.email}")
        print(f"[seed] vendors      : {len(result['vendors'])}")
        print(f"[seed] rfqs         : {len(result['rfqs'])}")
    await dispose_engine()
    print("[seed] done")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the Vendora demo tenant")
    parser.add_argument("--reset-demo", action="store_true", help="delete the demo tenant first")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.reset_demo)))
