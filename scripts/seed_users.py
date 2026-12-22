#!/usr/bin/env python3
"""Idempotently seed demo student, faculty, and admin accounts from .env."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth.main import seed_demo_users
from app.common.db import ensure_indexes


async def main() -> None:
    await ensure_indexes()
    await seed_demo_users()
    print("Demo users seeded successfully.")


if __name__ == "__main__":
    asyncio.run(main())
