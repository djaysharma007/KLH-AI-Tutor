"""Upload validation, sanitization, and secret-scrubbing helpers."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.common.config import get_settings

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".webm", ".ogg", ".m4a"}
DOC_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}

SECRET_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|gsk_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,})")


def scrub_secrets(text: str) -> str:
    return SECRET_RE.sub("[REDACTED]", text or "")


def safe_filename(name: str) -> str:
    base = Path(name or "upload").name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return cleaned[:120] or "upload"


async def read_validated_upload(
    file: UploadFile,
    allowed_extensions: set[str],
    label: str = "file",
) -> tuple[bytes, str, str]:
    cfg = get_settings()
    fname = safe_filename(file.filename or "")
    ext = Path(fname).suffix.lower()
    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported {label} type '{ext or 'unknown'}'. Allowed: {', '.join(sorted(allowed_extensions))}.",
        )

    data = await file.read(cfg.max_upload_bytes + 1)
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Uploaded {label} is empty.",
        )
    if len(data) > cfg.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded {label} exceeds the 10 MB limit.",
        )
    mime = file.content_type or _guess_mime(ext)
    return data, fname, mime


def _guess_mime(ext: str) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".webm": "audio/webm",
        ".ogg": "audio/ogg",
        ".m4a": "audio/mp4",
        ".pdf": "application/pdf",
        ".txt": "text/plain",
        ".md": "text/markdown",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }.get(ext, "application/octet-stream")


def wrap_untrusted_data(tag: str, text: str) -> str:
    safe_tag = re.sub(r"[^A-Z_]", "", tag.upper()) or "SOURCE_DATA"
    cleaned = text.replace(f"</{safe_tag}>", f"[end {safe_tag}]")
    return f"<{safe_tag}>\n{cleaned}\n</{safe_tag}>"
