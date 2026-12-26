"""RAG service: course loader, ingestion, ChromaDB retrieval, cited Q&A, refusal, and eval."""

from __future__ import annotations

import hashlib
import json
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chromadb
from docx import Document as DocxDocument
from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

from app.common.config import get_settings
from app.common.courses import (
    ALLOWED_SOURCE_EXTENSIONS,
    chroma_collection_name,
    get_course_or_404,
    list_all_courses,
    list_courses_for_user,
)
from app.common.db import ensure_indexes, get_db, get_kill_switch, ping_mongo
from app.common.llm import generate_structured
from app.common.safety import wrap_untrusted_data
from app.common.schemas import MetricsInfo, ModelInfo, ResponseEnvelope, SourceRef, TokenUser
from app.common.security import check_course_access, require_auth, require_roles

REFUSAL_TEXT = "Not found in this course's sources"
MIN_SIMILARITY_THRESHOLD = 0.24
CHUNK_WORDS = 360  # ~500 tokens
CHUNK_OVERLAP_WORDS = 60  # ~80 tokens

_embedder: SentenceTransformer | None = None
_chroma_client: chromadb.HttpClient | None = None


def get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        cfg = get_settings()
        _embedder = SentenceTransformer(cfg.embedding_model)
    return _embedder


def get_chroma() -> chromadb.HttpClient:
    global _chroma_client
    if _chroma_client is None:
        cfg = get_settings()
        _chroma_client = chromadb.HttpClient(host=cfg.chroma_host, port=cfg.chroma_port)
    return _chroma_client


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pages(file_path: Path) -> list[tuple[int, str]]:
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(str(file_path))
        pages: list[tuple[int, str]] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = _clean_text(page.extract_text() or "")
            if txt:
                pages.append((idx, txt))
        return pages
    if ext == ".docx":
        doc = DocxDocument(str(file_path))
        full = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        # Group into ~450-word pseudo-pages for stable page numbers
        words = _clean_text(full).split()
        pages = []
        step = 450
        for i in range(0, len(words), step):
            pages.append((i // step + 1, " ".join(words[i : i + step])))
        return pages
    if ext in {".txt", ".md"}:
        raw = _clean_text(file_path.read_text(encoding="utf-8", errors="ignore"))
        words = raw.split()
        pages = []
        step = 450
        for i in range(0, len(words), step):
            pages.append((i // step + 1, " ".join(words[i : i + step])))
        return pages
    return []


def _chunk_page_text(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    if len(words) <= CHUNK_WORDS:
        return [" ".join(words)]
    chunks: list[str] = []
    start = 0
    step = max(1, CHUNK_WORDS - CHUNK_OVERLAP_WORDS)
    while start < len(words):
        end = start + CHUNK_WORDS
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start += step
    return chunks


def _chunk_id(course_id: str, filename: str, page: int, idx: int) -> str:
    digest = hashlib.sha256(f"{course_id}|{filename}|{page}|{idx}".encode("utf-8")).hexdigest()
    return digest[:16]


async def ingest_course(course_id: str) -> dict[str, Any]:
    course, course_dir = get_course_or_404(course_id)
    sources_dir = course_dir / "sources"
    if not sources_dir.is_dir():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Sources folder missing for '{course_id}'. Add files under {sources_dir}.",
        )

    cfg = get_settings()
    files = sorted(
        p for p in sources_dir.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_SOURCE_EXTENSIONS
    )
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No supported source files found in {sources_dir}.",
        )

    skipped: list[str] = []
    records: list[dict[str, Any]] = []
    total_pages = 0

    for fp in files:
        size = fp.stat().st_size
        if size > cfg.max_upload_bytes:
            skipped.append(f"{fp.name} (exceeds 10 MB)")
            continue
        pages = _extract_pages(fp)
        total_pages += len(pages)
        for page_no, page_text in pages:
            for c_idx, chunk_text in enumerate(_chunk_page_text(page_text)):
                cid = _chunk_id(course.id, fp.name, page_no, c_idx)
                records.append(
                    {
                        "chunk_id": cid,
                        "course_id": course.id,
                        "file": fp.name,
                        "page": page_no,
                        "chunk_index": c_idx,
                        "text": chunk_text,
                        "word_count": len(chunk_text.split()),
                    }
                )

    if not records:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No readable text could be extracted from course sources.",
        )

    embedder = get_embedder()
    texts = [r["text"] for r in records]
    embeddings = embedder.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    chroma = get_chroma()
    col_name = chroma_collection_name(course.id)
    col = chroma.get_or_create_collection(name=col_name, metadata={"hnsw:space": "cosine", "course_id": course.id})

    batch_size = 100
    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        col.upsert(
            ids=[b["chunk_id"] for b in batch],
            documents=[b["text"] for b in batch],
            embeddings=embeddings[i : i + batch_size],
            metadatas=[
                {
                    "course_id": b["course_id"],
                    "file": b["file"],
                    "page": int(b["page"]),
                    "chunk_index": int(b["chunk_index"]),
                }
                for b in batch
            ],
        )

    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    for r in records:
        await db.chunks.update_one(
            {"chunk_id": r["chunk_id"]},
            {"$set": {**r, "updated_at": now}},
            upsert=True,
        )

    return {
        "course_id": course.id,
        "collection": col_name,
        "files_processed": len(files) - len(skipped),
        "skipped_files": skipped,
        "pages_extracted": total_pages,
        "chunks_upserted": len(records),
    }


def retrieve_chunks(course_id: str, query: str, top_k: int = 5) -> list[dict[str, Any]]:
    chroma = get_chroma()
    col_name = chroma_collection_name(course_id)
    try:
        col = chroma.get_collection(name=col_name)
    except Exception:
        return []
    count = col.count()
    if count == 0:
        return []
    embedder = get_embedder()
    q_emb = embedder.encode([query], normalize_embeddings=True, show_progress_bar=False).tolist()
    n = min(top_k, count)
    res = col.query(query_embeddings=q_emb, n_results=n, include=["documents", "metadatas", "distances"])
    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    hits: list[dict[str, Any]] = []
    for cid, doc, meta, dist in zip(ids, docs, metas, dists):
        similarity = round(max(0.0, min(1.0, 1.0 - float(dist))), 4)
        hits.append(
            {
                "chunk_id": cid,
                "text": doc,
                "file": str(meta.get("file", "")),
                "page": int(meta.get("page", 1)),
                "score": similarity,
            }
        )
    return hits


def _nearest_topic(course_topics: list[str], query: str, hits: list[dict[str, Any]]) -> str:
    if not course_topics:
        return hits[0]["file"] if hits else "course overview"
    embedder = get_embedder()
    q_vec = embedder.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]
    t_vecs = embedder.encode(course_topics, normalize_embeddings=True, show_progress_bar=False)
    best_idx = 0
    best_sim = -1.0
    for i, vec in enumerate(t_vecs):
        sim = float((q_vec * vec).sum())
        if sim > best_sim:
            best_sim = sim
            best_idx = i
    return course_topics[best_idx]


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=10)
    force_offline: bool = False


class AskLLMOutput(BaseModel):
    supported: bool
    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)
    nearest_topic: str = ""


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=15)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await ensure_indexes()
    except Exception as exc:
        print(f"[rag] startup warning: {exc}")
    yield


app = FastAPI(title="KLH-AI Tutor RAG Service", lifespan=lifespan)


@app.get("/health")
async def health():
    mongo_ok = await ping_mongo()
    chroma_ok = False
    try:
        get_chroma().heartbeat()
        chroma_ok = True
    except Exception:
        chroma_ok = False
    return {
        "service": "rag",
        "status": "ok" if (mongo_ok and chroma_ok) else "degraded",
        "mongo": mongo_ok,
        "chroma": chroma_ok,
        "courses_loaded": len(list_all_courses()),
    }


@app.get("/courses")
async def get_courses(user: TokenUser = Depends(require_auth)):
    courses = list_courses_for_user(user.courses, is_admin=(user.role == "admin"))
    db = get_db()
    enriched: list[dict[str, Any]] = []
    for c in courses:
        chunk_count = await db.chunks.count_documents({"course_id": c.id})
        item = c.model_dump()
        item["chunk_count"] = chunk_count
        enriched.append(item)
    return {"courses": enriched}


@app.get("/courses/{course_id}")
async def get_course(course_id: str, user: TokenUser = Depends(require_auth)):
    check_course_access(user, course_id)
    course, course_dir = get_course_or_404(course_id)
    db = get_db()
    chunk_count = await db.chunks.count_documents({"course_id": course.id})
    eval_path = course_dir / "eval" / "questions.jsonl"
    eval_count = 0
    if eval_path.is_file():
        eval_count = sum(1 for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip())
    data = course.model_dump()
    data["chunk_count"] = chunk_count
    data["eval_count"] = eval_count
    return data


@app.get("/courses/{course_id}/chunks/{chunk_id}")
async def get_chunk(course_id: str, chunk_id: str, user: TokenUser = Depends(require_auth)):
    check_course_access(user, course_id)
    db = get_db()
    doc = await db.chunks.find_one({"course_id": course_id, "chunk_id": chunk_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Chunk not found.")
    return doc


@app.post("/courses/{course_id}/ingest")
async def ingest_endpoint(course_id: str, user: TokenUser = Depends(require_roles("faculty", "admin"))):
    check_course_access(user, course_id)
    start = time.monotonic()
    res = await ingest_course(course_id)
    res["latency_ms"] = int((time.monotonic() - start) * 1000)
    return ResponseEnvelope(
        course_id=course_id,
        task="ingest",
        modality="text",
        result=res,
        metrics=MetricsInfo(latency_ms=res["latency_ms"]),
    ).model_dump()


@app.post("/courses/{course_id}/retrieve")
async def retrieve_endpoint(
    course_id: str,
    body: RetrieveRequest,
    user: TokenUser = Depends(require_auth),
):
    check_course_access(user, course_id)
    get_course_or_404(course_id)
    hits = retrieve_chunks(course_id, body.query, top_k=body.top_k)
    return {"course_id": course_id, "query": body.query, "hits": hits}


@app.post("/courses/{course_id}/ask")
async def ask_endpoint(
    course_id: str,
    body: AskRequest,
    user: TokenUser = Depends(require_auth),
):
    check_course_access(user, course_id)
    course, _ = get_course_or_404(course_id)
    start = time.monotonic()

    hits = retrieve_chunks(course.id, body.question, top_k=body.top_k)
    nearest = _nearest_topic(course.topics, body.question, hits)
    max_score = hits[0]["score"] if hits else 0.0

    if not hits or max_score < MIN_SIMILARITY_THRESHOLD:
        latency = int((time.monotonic() - start) * 1000)
        is_off = body.force_offline or (await get_kill_switch())
        return ResponseEnvelope(
            course_id=course.id,
            task=course.tasks.text.name,
            modality="text",
            result={
                "supported": False,
                "answer": REFUSAL_TEXT,
                "nearest_topic": nearest,
                "suggestion": f"Try: {nearest}.",
                "chunks": hits,
                "max_score": max_score,
            },
            sources=[],
            notice=course.notice,
            model=ModelInfo(provider="local-retrieval", name=get_settings().embedding_model, mode="offline" if is_off else "online"),
            metrics=MetricsInfo(latency_ms=latency),
        ).model_dump()

    # Load prompt template
    prompt_path = Path(get_settings().prompts_dir) / "ask.v1.txt"
    system_tpl = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else (
        'Answer strictly from <SOURCE_DATA>. Return JSON {"supported": bool, "answer": str, "cited_chunk_ids": [], "nearest_topic": str}.'
    )
    system = system_tpl.format(
        course_title=course.title,
        persona=course.persona,
        audience=course.audience,
        refuse_when="; ".join(course.refuse_when) or "Off-course or unsafe questions",
    )

    data_lines = [
        f"[chunk_id={h['chunk_id']} file={h['file']} page={h['page']} score={h['score']}]\n{h['text']}"
        for h in hits
    ]
    user_prompt = (
        f"Course topics: {', '.join(course.topics)}\n"
        f"Extra fields requested by course: {', '.join(course.tasks.text.extra_fields)}\n"
        f"Student question: {body.question}\n\n"
        + wrap_untrusted_data("SOURCE_DATA", "\n\n---\n\n".join(data_lines))
    )

    parsed, llm_res = await generate_structured(
        user_prompt,
        system,
        AskLLMOutput,
        force_offline=body.force_offline,
    )

    hit_map = {h["chunk_id"]: h for h in hits}
    if not parsed.supported or REFUSAL_TEXT.lower() in parsed.answer.lower():
        return ResponseEnvelope(
            course_id=course.id,
            task=course.tasks.text.name,
            modality="text",
            result={
                "supported": False,
                "answer": REFUSAL_TEXT,
                "nearest_topic": parsed.nearest_topic or nearest,
                "suggestion": f"Try: {parsed.nearest_topic or nearest}.",
                "chunks": hits,
                "max_score": max_score,
            },
            sources=[],
            notice=course.notice,
            model=llm_res.model,
            metrics=MetricsInfo(
                latency_ms=int((time.monotonic() - start) * 1000),
                tokens_in=llm_res.tokens_in,
                tokens_out=llm_res.tokens_out,
                cost_usd=llm_res.cost_usd,
            ),
        ).model_dump()

    cited_refs: list[SourceRef] = []
    seen_ids: set[str] = set()
    for cid in parsed.cited_chunk_ids:
        if cid in hit_map and cid not in seen_ids:
            seen_ids.add(cid)
            h = hit_map[cid]
            cited_refs.append(
                SourceRef(
                    file=h["file"],
                    page=h["page"],
                    chunk_id=h["chunk_id"],
                    excerpt=h["text"][:320],
                    score=h["score"],
                )
            )
    if not cited_refs and hits:
        h = hits[0]
        cited_refs.append(
            SourceRef(file=h["file"], page=h["page"], chunk_id=h["chunk_id"], excerpt=h["text"][:320], score=h["score"])
        )

    return ResponseEnvelope(
        course_id=course.id,
        task=course.tasks.text.name,
        modality="text",
        result={
            "supported": True,
            "answer": parsed.answer.strip(),
            "nearest_topic": parsed.nearest_topic or nearest,
            "chunks": hits,
            "max_score": max_score,
        },
        sources=cited_refs,
        notice=course.notice,
        model=llm_res.model,
        metrics=MetricsInfo(
            latency_ms=int((time.monotonic() - start) * 1000),
            tokens_in=llm_res.tokens_in,
            tokens_out=llm_res.tokens_out,
            cost_usd=llm_res.cost_usd,
        ),
    ).model_dump()


@app.post("/courses/{course_id}/eval")
async def eval_course(
    course_id: str,
    top_k: int = Query(default=5, ge=1, le=10),
    user: TokenUser = Depends(require_auth),
):
    check_course_access(user, course_id)
    course, course_dir = get_course_or_404(course_id)
    eval_file = course_dir / "eval" / "questions.jsonl"
    if not eval_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"No eval file found at {eval_file}.",
        )

    start = time.monotonic()
    items: list[dict[str, Any]] = []
    for line in eval_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))

    if not items:
        raise HTTPException(status_code=400, detail="eval/questions.jsonl is empty.")

    hits_count = 0
    rr_sum = 0.0
    details: list[dict[str, Any]] = []

    for q_item in items:
        question = str(q_item.get("question", "")).strip()
        exp_file = str(q_item.get("expected_file", "")).strip().lower()
        exp_page = q_item.get("expected_page")
        exp_keywords = [str(k).lower() for k in q_item.get("expected_keywords", [])]

        retrieved = retrieve_chunks(course.id, question, top_k=top_k)
        rank = None
        for idx, h in enumerate(retrieved, start=1):
            file_match = (not exp_file) or (exp_file in h["file"].lower())
            page_match = (exp_page is None) or (abs(int(h["page"]) - int(exp_page)) <= 1)
            kw_match = (not exp_keywords) or any(k in h["text"].lower() for k in exp_keywords)
            if file_match and (page_match or (exp_keywords and kw_match)):
                rank = idx
                break

        if rank is not None:
            hits_count += 1
            rr_sum += 1.0 / rank

        details.append(
            {
                "question": question,
                "expected_file": q_item.get("expected_file"),
                "expected_page": exp_page,
                "hit": rank is not None,
                "rank": rank,
                "top_hit": (
                    {"file": retrieved[0]["file"], "page": retrieved[0]["page"], "score": retrieved[0]["score"]}
                    if retrieved
                    else None
                ),
            }
        )

    total = len(items)
    hit_rate = round(hits_count / total, 4)
    mrr = round(rr_sum / total, 4)

    return ResponseEnvelope(
        course_id=course.id,
        task="eval",
        modality="eval",
        result={
            "course_id": course.id,
            "course_title": course.title,
            "questions": total,
            "hits_at_5": hits_count,
            "hit_rate_at_5": hit_rate,
            "mrr": mrr,
            "details": details,
        },
        metrics=MetricsInfo(latency_ms=int((time.monotonic() - start) * 1000)),
    ).model_dump()
