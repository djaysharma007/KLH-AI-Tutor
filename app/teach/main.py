"""Teach service: plan deck JSON, verify citations, synthesize TTS per bullet, build .pptx, faculty edit/publish."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.common.config import ensure_dirs, get_settings
from app.common.courses import get_course_or_404
from app.common.db import ensure_indexes, get_db, ping_mongo
from app.common.llm import generate_structured
from app.common.safety import wrap_untrusted_data
from app.common.schemas import (
    BulletSource,
    CheckQuestionItem,
    DeckJSON,
    ModelInfo,
    SlideBullet,
    SlideItem,
    TokenUser,
)
from app.common.security import (
    auth_headers_from_request,
    check_course_access,
    require_auth,
    require_roles,
)
from app.teach.pptx_builder import build_pptx


class RawBullet(BaseModel):
    text: str
    narration: str
    chunk_id: str | None = None
    file: str | None = None
    page: int | None = None


class RawSlide(BaseModel):
    slide_no: int = Field(ge=1)
    layout: Literal["title", "objectives", "bullets", "two_column", "worked_example", "summary"]
    title: str
    subtitle: str | None = None
    bullets: list[RawBullet] = Field(default_factory=list)
    left_label: str | None = None
    right_label: str | None = None
    check_question: str | None = None


class RawCheckQuestion(BaseModel):
    question: str
    expected_points: list[str] = Field(default_factory=list)
    chunk_id: str | None = None
    file: str | None = None
    page: int | None = None


class RawDeck(BaseModel):
    objectives: list[str] = Field(min_length=2, max_length=3)
    slides: list[RawSlide] = Field(min_length=5, max_length=9)
    check_questions: list[RawCheckQuestion] = Field(default_factory=list)


class CreateLessonRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=200)
    level: Literal["beginner", "intermediate", "exam"] = "intermediate"
    length_min: Literal[5, 10] = 5
    force_offline: bool = False


class EditSlideRequest(BaseModel):
    title: str | None = None
    bullets: list[dict[str, str]] | None = None  # [{"id": "...", "text": "...", "narration": "..."}]
    regenerate_audio: bool = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    try:
        await ensure_indexes()
    except Exception as exc:
        print(f"[teach] startup warning: {exc}")
    yield


app = FastAPI(title="KLH-AI Tutor Teach Service", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"service": "teach", "status": "ok" if await ping_mongo() else "degraded"}


async def _set_job(job_id: str, state: str, progress: int, message: str, lesson_id: str | None = None, error: str | None = None):
    db = get_db()
    await db.jobs.update_one(
        {"job_id": job_id},
        {
            "$set": {
                "job_id": job_id,
                "status": state,
                "progress": progress,
                "message": message,
                "lesson_id": lesson_id,
                "error": error,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        },
        upsert=True,
    )


async def _synthesize_bullet_audio(text: str, voice: str, auth_header: dict[str, str], mode: str = "auto") -> tuple[str | None, float]:
    cfg = get_settings()
    try:
        async with httpx.AsyncClient(timeout=65.0) as client:
            r = await client.post(
                f"{cfg.tts_url.rstrip('/')}/tts/synthesize",
                headers=auth_header,
                json={"text": text, "voice": voice, "mode": mode},
            )
        if r.status_code == 200:
            d = r.json()
            return d.get("audio_url"), float(d.get("duration_s", 0.0))
    except Exception:
        pass
    return None, 0.0


def _build_deck_assets(deck: DeckJSON) -> Path:
    cfg = get_settings()
    lesson_dir = Path(cfg.media_dir) / "lessons" / deck.lesson_id
    lesson_dir.mkdir(parents=True, exist_ok=True)
    deck_json_path = lesson_dir / f"{deck.lesson_id}.deck.json"
    deck_json_path.write_text(deck.model_dump_json(indent=2), encoding="utf-8")
    pptx_path = lesson_dir / f"{deck.lesson_id}.pptx"
    build_pptx(deck, pptx_path)
    return pptx_path


def _sanitize_deck(
    raw: RawDeck,
    lesson_id: str,
    course_id: str,
    course_title: str,
    topic: str,
    level: Literal["beginner", "intermediate", "exam"],
    length_min: Literal[5, 10],
    notice: str | None,
    hits: list[dict[str, Any]],
    model: ModelInfo,
) -> DeckJSON:
    hit_map = {h["chunk_id"]: h for h in hits}
    default_hit = hits[0] if hits else None

    clean_slides: list[SlideItem] = []
    for s_idx, rs in enumerate(raw.slides[:8], start=1):
        bullets: list[SlideBullet] = []
        used_cites: list[str] = []
        is_content = rs.layout in {"bullets", "two_column", "worked_example"}

        for b_idx, rb in enumerate(rs.bullets[:4], start=1):
            src: BulletSource | None = None
            if rb.chunk_id and rb.chunk_id in hit_map:
                h = hit_map[rb.chunk_id]
                src = BulletSource(file=h["file"], page=int(h["page"]), chunk_id=h["chunk_id"], excerpt=h["text"][:280])
            elif is_content:
                # Strictly drop unsupported content bullets (T3)
                continue
            elif rb.file and rb.page and default_hit:
                matched = next(
                    (h for h in hits if h["file"] == rb.file and int(h["page"]) == int(rb.page)),
                    None,
                )
                if matched:
                    src = BulletSource(file=matched["file"], page=int(matched["page"]), chunk_id=matched["chunk_id"], excerpt=matched["text"][:280])

            if src:
                cite_label = f"{src.file} p.{src.page}"
                if cite_label not in used_cites:
                    used_cites.append(cite_label)

            bullets.append(
                SlideBullet(
                    id=f"s{s_idx}-b{b_idx}",
                    text=rb.text.strip(),
                    narration=rb.narration.strip() or rb.text.strip(),
                    source=src,
                )
            )

        # Skip content slides that lost all bullets after citation filtering
        if is_content and not bullets:
            continue

        notes = "\n\n".join(b.narration for b in bullets if b.narration)
        clean_slides.append(
            SlideItem(
                slide_no=len(clean_slides) + 1,
                layout=rs.layout,
                title=rs.title.strip(),
                subtitle=rs.subtitle.strip() if rs.subtitle else (course_title if rs.layout == "title" else None),
                bullets=bullets,
                left_label=rs.left_label,
                right_label=rs.right_label,
                check_question=rs.check_question,
                citation_footer=", ".join(used_cites[:4]),
                speaker_notes=notes,
                notice=notice if rs.layout == "title" else None,
            )
        )

    # Guarantee title slide first and at least 6 slides when sources exist
    if not clean_slides or clean_slides[0].layout != "title":
        clean_slides.insert(
            0,
            SlideItem(
                slide_no=1,
                layout="title",
                title=topic,
                subtitle=course_title,
                notice=notice,
                speaker_notes=f"Welcome to this lesson on {topic} for {course_title}.",
            ),
        )
    if len(clean_slides) < 6 and default_hit:
        while len(clean_slides) < 6:
            n = len(clean_slides) + 1
            src = BulletSource(
                file=default_hit["file"],
                page=int(default_hit["page"]),
                chunk_id=default_hit["chunk_id"],
                excerpt=default_hit["text"][:280],
            )
            snippet = " ".join(default_hit["text"].split()[:11])
            clean_slides.append(
                SlideItem(
                    slide_no=n,
                    layout="bullets",
                    title=f"{topic} note {n - 1}",
                    bullets=[
                        SlideBullet(
                            id=f"s{n}-b1",
                            text=snippet,
                            narration=f"From {src.file} page {src.page}, {snippet}. Review the cited page for full detail.",
                            source=src,
                        )
                    ],
                    citation_footer=f"{src.file} p.{src.page}",
                )
            )

    for idx, sl in enumerate(clean_slides[:8], start=1):
        sl.slide_no = idx

    clean_checks: list[CheckQuestionItem] = []
    for i, rq in enumerate(raw.check_questions[:3], start=1):
        src = None
        if rq.chunk_id and rq.chunk_id in hit_map:
            h = hit_map[rq.chunk_id]
            src = BulletSource(file=h["file"], page=int(h["page"]), chunk_id=h["chunk_id"], excerpt=h["text"][:240])
        elif default_hit:
            src = BulletSource(
                file=default_hit["file"],
                page=int(default_hit["page"]),
                chunk_id=default_hit["chunk_id"],
                excerpt=default_hit["text"][:240],
            )
        clean_checks.append(
            CheckQuestionItem(
                id=f"cq-{i}",
                question=rq.question.strip(),
                expected_points=rq.expected_points,
                source=src,
            )
        )

    return DeckJSON(
        lesson_id=lesson_id,
        course_id=course_id,
        course_title=course_title,
        topic=topic,
        level=level,
        length_min=length_min,
        objectives=raw.objectives[:3],
        slides=clean_slides[:8],
        check_questions=clean_checks,
        notice=notice,
        status="draft",
        model=model,
    )


async def _run_lesson_job(
    job_id: str,
    lesson_id: str,
    course_id: str,
    body: CreateLessonRequest,
    auth_header: dict[str, str],
    created_by: str,
):
    cfg = get_settings()
    try:
        course, _ = get_course_or_404(course_id)
        await _set_job(job_id, "running", 15, "Retrieving course sources")

        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                f"{cfg.rag_url.rstrip('/')}/courses/{course_id}/retrieve",
                headers=auth_header,
                json={"query": body.topic, "top_k": 6},
            )
        if r.status_code != 200:
            raise RuntimeError(f"RAG retrieve failed: HTTP {r.status_code}")
        hits = r.json().get("hits", [])
        if not hits:
            raise RuntimeError("No indexed course chunks found. Run ingest for this course first.")

        await _set_job(job_id, "running", 35, "Planning objectives and cited slides")
        prompt_path = Path(cfg.prompts_dir) / "build_deck.v1.txt"
        tpl = prompt_path.read_text(encoding="utf-8")
        slide_count = 6 if body.length_min == 5 else 8
        system = tpl.format(
            course_title=course.title,
            persona=course.persona,
            audience=course.audience,
            topic=body.topic,
            level=body.level,
            length_min=body.length_min,
            slide_count=slide_count,
        )
        source_block = "\n\n---\n\n".join(
            f"[chunk_id={h['chunk_id']} file={h['file']} page={h['page']}]\n{h['text'][:900]}"
            for h in hits
        )
        user_prompt = (
            f"Build a {slide_count}-slide deck on topic: {body.topic}\n"
            f"Level: {body.level}\n\n"
            + wrap_untrusted_data("SOURCE_DATA", source_block)
        )

        raw_deck, llm_res = await generate_structured(
            user_prompt,
            system,
            RawDeck,
            force_offline=body.force_offline,
        )

        deck = _sanitize_deck(
            raw=raw_deck,
            lesson_id=lesson_id,
            course_id=course.id,
            course_title=course.title,
            topic=body.topic,
            level=body.level,
            length_min=body.length_min,
            notice=course.notice,
            hits=hits,
            model=llm_res.model,
        )

        await _set_job(job_id, "running", 60, "Generating narration audio per bullet")
        tts_mode = "offline" if (body.force_offline or llm_res.model.mode == "offline") else "auto"
        total_dur = 0.0
        for s in deck.slides:
            for b in s.bullets:
                url, dur = await _synthesize_bullet_audio(b.narration, course.teach.voice, auth_header, mode=tts_mode)
                b.audio_url = url
                b.duration_s = dur
                total_dur += dur

        deck.total_duration_s = round(total_dur, 2)
        deck.pptx_url = f"/lessons/{lesson_id}/pptx"

        await _set_job(job_id, "running", 88, "Building PowerPoint file")
        _build_deck_assets(deck)

        now = datetime.now(timezone.utc).isoformat()
        doc = deck.model_dump()
        doc["created_by"] = created_by
        doc["created_at"] = now
        doc["updated_at"] = now
        await get_db().lessons.update_one({"lesson_id": lesson_id}, {"$set": doc}, upsert=True)

        await _set_job(job_id, "completed", 100, "Lesson ready", lesson_id=lesson_id)
    except Exception as exc:
        await _set_job(job_id, "failed", 100, "Lesson build failed", lesson_id=lesson_id, error=str(exc)[:300])


@app.post("/courses/{course_id}/lessons", status_code=status.HTTP_202_ACCEPTED)
async def create_lesson(
    course_id: str,
    body: CreateLessonRequest,
    request: Request,
    user: TokenUser = Depends(require_auth),
):
    check_course_access(user, course_id)
    get_course_or_404(course_id)
    job_id = uuid.uuid4().hex[:16]
    lesson_id = f"lsn-{uuid.uuid4().hex[:12]}"
    await _set_job(job_id, "queued", 5, "Lesson build queued", lesson_id=lesson_id)
    asyncio.create_task(
        _run_lesson_job(job_id, lesson_id, course_id, body, auth_headers_from_request(request), user.email)
    )
    return {"job_id": job_id, "lesson_id": lesson_id, "status": "queued"}


@app.get("/courses/{course_id}/lessons")
async def list_course_lessons(course_id: str, user: TokenUser = Depends(require_auth)):
    check_course_access(user, course_id)
    db = get_db()
    query: dict[str, Any] = {"course_id": course_id}
    if user.role == "student":
        query = {
            "course_id": course_id,
            "$or": [{"status": "published"}, {"created_by": user.email}],
        }
    docs = await db.lessons.find(query, {"_id": 0}).sort("updated_at", -1).to_list(length=50)
    return {"lessons": docs}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str, user: TokenUser = Depends(require_auth)):
    doc = await get_db().jobs.find_one({"job_id": job_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return doc


@app.get("/lessons/{lesson_id}")
async def get_lesson(lesson_id: str, user: TokenUser = Depends(require_auth)):
    doc = await get_db().lessons.find_one({"lesson_id": lesson_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    check_course_access(user, doc["course_id"])
    return doc


@app.get("/lessons/{lesson_id}/pptx")
async def download_pptx(lesson_id: str, user: TokenUser = Depends(require_auth)):
    doc = await get_db().lessons.find_one({"lesson_id": lesson_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    check_course_access(user, doc["course_id"])
    pptx_path = Path(get_settings().media_dir) / "lessons" / lesson_id / f"{lesson_id}.pptx"
    if not pptx_path.is_file():
        build_pptx(DeckJSON.model_validate(doc), pptx_path)
    safe_topic = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in doc.get("topic", "lesson"))[:48]
    return FileResponse(
        str(pptx_path),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        filename=f"{doc['course_id']}-{safe_topic}.pptx",
    )


@app.patch("/lessons/{lesson_id}/slides/{slide_no}")
async def edit_slide(
    lesson_id: str,
    slide_no: int,
    body: EditSlideRequest,
    request: Request,
    user: TokenUser = Depends(require_roles("faculty", "admin")),
):
    db = get_db()
    doc = await db.lessons.find_one({"lesson_id": lesson_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    check_course_access(user, doc["course_id"])
    course, _ = get_course_or_404(doc["course_id"])

    deck = DeckJSON.model_validate(doc)
    target = next((s for s in deck.slides if s.slide_no == slide_no), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Slide {slide_no} not found.")

    if body.title is not None:
        target.title = body.title.strip()

    auth_header = auth_headers_from_request(request)
    if body.bullets is not None:
        edit_map = {item["id"]: item for item in body.bullets if "id" in item}
        for b in target.bullets:
            if b.id in edit_map:
                upd = edit_map[b.id]
                if "text" in upd and upd["text"].strip():
                    b.text = upd["text"].strip()
                if "narration" in upd and upd["narration"].strip():
                    b.narration = upd["narration"].strip()
                if body.regenerate_audio:
                    url, dur = await _synthesize_bullet_audio(b.narration, course.teach.voice, auth_header, mode="auto")
                    b.audio_url = url
                    b.duration_s = dur
        target.speaker_notes = "\n\n".join(b.narration for b in target.bullets if b.narration)

    deck.total_duration_s = round(sum(b.duration_s for s in deck.slides for b in s.bullets), 2)
    _build_deck_assets(deck)

    updated = deck.model_dump()
    updated["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.lessons.update_one({"lesson_id": lesson_id}, {"$set": updated})
    return updated


@app.post("/lessons/{lesson_id}/publish")
async def publish_lesson(
    lesson_id: str,
    user: TokenUser = Depends(require_roles("faculty", "admin")),
):
    db = get_db()
    doc = await db.lessons.find_one({"lesson_id": lesson_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    check_course_access(user, doc["course_id"])
    now = datetime.now(timezone.utc).isoformat()
    await db.lessons.update_one(
        {"lesson_id": lesson_id},
        {"$set": {"status": "published", "published_at": now, "updated_at": now}},
    )
    doc["status"] = "published"
    doc["published_at"] = now
    return doc
