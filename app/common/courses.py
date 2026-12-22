"""Dynamic course pack loader reading courses/*/course.yaml at request time."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import yaml
from fastapi import HTTPException, status

from app.common.config import get_settings
from app.common.schemas import CourseConfig

SAFETY_NOTICE_CLUSTERS = {"A", "B"}
SAFETY_NOTICE_SDP_NOS = {12, 26, 27, 28}
DEFAULT_SAFETY_NOTICE = (
    "Educational guidance only, not professional medical, legal, or financial advice. "
    "Consult a qualified professional for personal decisions or urgent symptoms."
)

ALLOWED_SOURCE_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}


def get_courses_root() -> Path:
    return Path(get_settings().courses_dir)


def _apply_safety_notice(course: CourseConfig) -> CourseConfig:
    if course.notice and course.notice.strip():
        return course
    if course.cluster.strip().upper() in SAFETY_NOTICE_CLUSTERS or course.sdp_no in SAFETY_NOTICE_SDP_NOS:
        course.notice = DEFAULT_SAFETY_NOTICE
    return course


def load_course_from_dir(course_dir: Path) -> CourseConfig | None:
    yaml_path = course_dir / "course.yaml"
    if not yaml_path.is_file():
        return None
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{yaml_path} must contain a YAML mapping")
    course = CourseConfig.model_validate(raw)
    course = _apply_safety_notice(course)
    course.folder_name = course_dir.name
    sources_dir = course_dir / "sources"
    if sources_dir.is_dir():
        course.source_files = sorted(
            p.name
            for p in sources_dir.iterdir()
            if p.is_file() and p.suffix.lower() in ALLOWED_SOURCE_EXTENSIONS
        )
    return course


def list_all_courses() -> list[CourseConfig]:
    root = get_courses_root()
    if not root.is_dir():
        return []
    courses: list[CourseConfig] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith(".") or child.name.startswith("_"):
            continue
        cfg = load_course_from_dir(child)
        if cfg is not None:
            courses.append(cfg)
    return courses


def list_courses_for_user(allowed_ids: Iterable[str], is_admin: bool = False) -> list[CourseConfig]:
    all_courses = list_all_courses()
    if is_admin:
        return all_courses
    allowed = set(allowed_ids)
    if "*" in allowed:
        return all_courses
    return [c for c in all_courses if c.id in allowed]


def get_course_or_404(course_id: str) -> tuple[CourseConfig, Path]:
    root = get_courses_root()
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or child.name.startswith("_"):
                continue
            cfg = load_course_from_dir(child)
            if cfg is not None and cfg.id == course_id:
                return cfg, child
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Course '{course_id}' not found in {root}. Check courses/*/course.yaml.",
    )


def chroma_collection_name(course_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", course_id).strip("_")
    if len(cleaned) < 3:
        cleaned = f"course_{cleaned}"
    return f"klh_{cleaned}"[:63]
