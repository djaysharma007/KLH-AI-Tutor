"""Request trace logging to MongoDB for admin observability."""

from __future__ import annotations

from datetime import datetime, timezone
from app.common.db import get_db


async def log_trace(
    *,
    service: str,
    path: str,
    method: str,
    status_code: int,
    latency_ms: int,
    user_email: str = "",
    user_role: str = "",
    course_id: str = "",
    mode: str = "online",
    model_provider: str = "",
    model_name: str = "",
    tokens_in: int = 0,
    tokens_out: int = 0,
    audio_seconds: float = 0.0,
    cost_usd: float = 0.0,
    error: str | None = None,
) -> None:
    try:
        db = get_db()
        await db.traces.insert_one(
            {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "service": service,
                "path": path,
                "method": method,
                "status_code": status_code,
                "latency_ms": latency_ms,
                "user_email": user_email,
                "user_role": user_role,
                "course_id": course_id,
                "mode": mode,
                "model_provider": model_provider,
                "model_name": model_name,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "audio_seconds": round(float(audio_seconds), 2),
                "cost_usd": round(float(cost_usd), 6),
                "error": error,
            }
        )
    except Exception:
        # Tracing must never break the primary user request.
        pass
