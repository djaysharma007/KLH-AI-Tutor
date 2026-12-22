#!/usr/bin/env python3
"""CLI helper to ingest one or all courses in courses/*/."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.common.courses import list_all_courses
from app.common.db import ensure_indexes
from app.rag.main import ingest_course


async def main(argv: list[str]) -> int:
    await ensure_indexes()
    if len(argv) > 1:
        ids = argv[1:]
    else:
        ids = [c.id for c in list_all_courses()]
    if not ids:
        print("No courses found under courses/.")
        return 1
    for cid in ids:
        res = await ingest_course(cid)
        print(f"Ingested {cid}: {res['files_processed']} files, {res['pages_extracted']} pages, {res['chunks_upserted']} chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv)))
