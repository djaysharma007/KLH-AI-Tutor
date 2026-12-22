#!/usr/bin/env python3
"""Offline unit verification of course loader, JWT checks, PPTX builder, and slopcheck."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("COURSES_DIR", str(ROOT / "courses"))
os.environ.setdefault("JWT_SECRET", "unit-test-secret-not-for-production-use-123456")

from fastapi import HTTPException
from pptx import Presentation

from app.common.courses import list_all_courses, get_course_or_404
from app.common.schemas import BulletSource, DeckJSON, ModelInfo, SlideBullet, SlideItem
from app.common.security import check_course_access, check_role, create_access_token, decode_token
from app.common.schemas import TokenUser
from app.teach.pptx_builder import build_pptx


def test_courses() -> None:
    courses = list_all_courses()
    assert len(courses) >= 3, f"Expected >=3 courses, got {len(courses)}"
    for c in courses:
        if c.cluster in {"A", "B"} or c.sdp_no in {12, 26, 27, 28}:
            assert c.notice and len(c.notice) > 20, f"Course {c.id} missing required safety notice"
    print(f"[OK] course loader found {len(courses)} courses with valid schemas and notices")


def test_jwt() -> None:
    tok = create_access_token("u1", "student@test.edu", "Student", "student", ["sdp41-sql-coach"])
    payload = decode_token(tok, expected_type="access")
    assert payload["sub"] == "u1"
    user = TokenUser(sub="u1", email="student@test.edu", name="Student", role="student", courses=["sdp41-sql-coach"])
    check_course_access(user, "sdp41-sql-coach")
    try:
        check_course_access(user, "other-course")
        raise AssertionError("Should have rejected unenrolled course")
    except HTTPException as exc:
        assert exc.status_code == 403
    try:
        check_role(user, ("faculty", "admin"))
        raise AssertionError("Should have rejected student role on faculty endpoint")
    except HTTPException as exc:
        assert exc.status_code == 403
    print("[OK] shared JWT token claims, role 403, and course 403 checks passed")


def test_pptx() -> None:
    src = BulletSource(file="pg16_sql_tutorial.md", page=1, chunk_id="abc123", excerpt="Sample excerpt")
    deck = DeckJSON(
        lesson_id="lsn-test",
        course_id="sdp41-sql-coach",
        course_title="SQL and Relational Databases",
        topic="SELECT queries and filtering",
        level="beginner",
        length_min=5,
        objectives=["Write basic SELECT queries", "Filter rows with WHERE"],
        slides=[
            SlideItem(slide_no=1, layout="title", title="SELECT queries and filtering", subtitle="SQL and Relational Databases"),
            SlideItem(
                slide_no=2,
                layout="objectives",
                title="Learning objectives",
                bullets=[SlideBullet(id="s2-b1", text="Write basic SELECT queries", narration="In this lesson we learn SELECT queries.")],
            ),
            SlideItem(
                slide_no=3,
                layout="bullets",
                title="Filtering rows",
                bullets=[SlideBullet(id="s3-b1", text="WHERE restricts returned rows", narration="The WHERE clause filters rows before projection.", source=src)],
                citation_footer="pg16_sql_tutorial.md p.1",
            ),
            SlideItem(
                slide_no=4,
                layout="worked_example",
                title="Worked example",
                left_label="Input query",
                right_label="Result",
                bullets=[
                    SlideBullet(id="s4-b1", text="SELECT city FROM weather", narration="This reads the city column from weather.", source=src),
                    SlideBullet(id="s4-b2", text="Returns matching city names", narration="Only rows passing WHERE appear in output.", source=src),
                ],
                citation_footer="pg16_sql_tutorial.md p.1",
            ),
            SlideItem(
                slide_no=5,
                layout="bullets",
                title="Ordering results",
                bullets=[SlideBullet(id="s5-b1", text="ORDER BY sorts output rows", narration="Use ORDER BY to sort results cleanly.", source=src)],
                citation_footer="pg16_sql_tutorial.md p.1",
            ),
            SlideItem(
                slide_no=6,
                layout="summary",
                title="Summary and check",
                bullets=[SlideBullet(id="s6-b1", text="Combine SELECT, WHERE, and ORDER BY", narration="These clauses form the core read query.", source=src)],
                check_question="Which clause filters rows before sorting?",
                citation_footer="pg16_sql_tutorial.md p.1",
            ),
        ],
        model=ModelInfo(provider="test", name="unit", mode="offline"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "test.pptx"
        build_pptx(deck, out)
        assert out.is_file() and out.stat().st_size > 10000
        prs = Presentation(str(out))
        assert len(prs.slides) == 6
        assert round(prs.slide_width.inches, 2) == 13.33
        assert round(prs.slide_height.inches, 2) == 7.5
        assert prs.slides[2].notes_slide.notes_text_frame.text.strip() != ""
    print("[OK] python-pptx produced a valid 16:9 6-slide deck with speaker notes")


def main() -> None:
    test_courses()
    test_jwt()
    test_pptx()
    print("ALL OFFLINE UNIT CHECKS PASSED")


if __name__ == "__main__":
    main()
