"""MongoDB connection helper, index setup, and shared kill-switch state."""

from __future__ import annotations

from datetime import datetime, timezone
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.common.config import get_settings

_client: AsyncIOMotorClient | None = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        cfg = get_settings()
        _client = AsyncIOMotorClient(cfg.mongo_url, serverSelectionTimeoutMS=4000)
    return _client


def get_db() -> AsyncIOMotorDatabase:
    cfg = get_settings()
    return get_client()[cfg.mongo_db]


async def ensure_indexes() -> None:
    db = get_db()
    await db.users.create_index("email", unique=True)
    await db.chunks.create_index("chunk_id", unique=True)
    await db.chunks.create_index([("course_id", 1), ("file", 1), ("page", 1)])
    await db.lessons.create_index("lesson_id", unique=True)
    await db.lessons.create_index([("course_id", 1), ("status", 1)])
    await db.jobs.create_index("job_id", unique=True)
    await db.attempts.create_index([("user_id", 1), ("course_id", 1), ("created_at", -1)])
    await db.progress.create_index([("user_id", 1), ("course_id", 1)], unique=True)
    await db.traces.create_index([("created_at", -1)])
    await db.settings.create_index("key", unique=True)


async def ping_mongo() -> bool:
    try:
        await get_client().admin.command("ping")
        return True
    except Exception:
        return False


async def get_kill_switch() -> bool:
    try:
        db = get_db()
        doc = await db.settings.find_one({"key": "kill_switch"})
        if doc is None:
            return get_settings().kill_switch_initial
        return bool(doc.get("enabled", False))
    except Exception:
        return get_settings().kill_switch_initial


async def set_kill_switch(enabled: bool, updated_by: str) -> dict:
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "key": "kill_switch",
        "enabled": bool(enabled),
        "updated_by": updated_by,
        "updated_at": now,
    }
    await db.settings.update_one({"key": "kill_switch"}, {"$set": doc}, upsert=True)
    return doc
