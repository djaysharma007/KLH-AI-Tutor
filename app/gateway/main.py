"""API Gateway (only published port): routing, JWT check, tracing, kill switch, admin course upload, /health."""

from __future__ import annotations

import json
import mimetypes
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from app.common.config import ensure_dirs, get_settings
from app.common.courses import ALLOWED_SOURCE_EXTENSIONS, list_all_courses
from app.common.db import ensure_indexes, get_db, get_kill_switch, ping_mongo, set_kill_switch
from app.common.llm import check_cloud_reachable
from app.common.safety import safe_filename, scrub_secrets
from app.common.schemas import CourseConfig, TokenUser
from app.common.security import auth_headers_from_request, decode_token, extract_bearer_token, require_auth, require_roles
from app.common.tracing import log_trace


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    try:
        await ensure_indexes()
    except Exception as exc:
        print(f"[gateway] startup warning: {exc}")
    yield


app = FastAPI(title="KLH-AI Tutor Gateway", lifespan=lifespan)


class KillSwitchRequest(BaseModel):
    enabled: bool


async def _probe_service(url: str) -> dict[str, Any]:
    start = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            r = await client.get(url)
        return {
            "ok": r.status_code == 200,
            "status_code": r.status_code,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "detail": r.json() if "application/json" in r.headers.get("content-type", "") else "ok",
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_code": 0,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "detail": type(exc).__name__,
        }


@app.get("/health")
async def gateway_health():
    cfg = get_settings()
    kill = await get_kill_switch()
    cloud_ok, cloud_detail = await check_cloud_reachable()
    mongo_ok = await ping_mongo()

    services = {
        "auth": await _probe_service(f"{cfg.auth_url.rstrip('/')}/health"),
        "rag": await _probe_service(f"{cfg.rag_url.rstrip('/')}/health"),
        "teach": await _probe_service(f"{cfg.teach_url.rstrip('/')}/health"),
        "practice": await _probe_service(f"{cfg.practice_url.rstrip('/')}/health"),
        "tts": await _probe_service(f"{cfg.tts_url.rstrip('/')}/health"),
        "web": await _probe_service(f"{cfg.web_url.rstrip('/')}/health"),
        "ollama": await _probe_service(f"{cfg.ollama_base_url.rstrip('/')}/api/tags"),
        "chroma": await _probe_service(f"http://{cfg.chroma_host}:{cfg.chroma_port}/api/v1/heartbeat"),
        "mongo": {"ok": mongo_ok, "detail": "ok" if mongo_ok else "unreachable"},
    }
    all_core_ok = all(services[k]["ok"] for k in ("auth", "rag", "teach", "practice", "tts", "mongo", "chroma"))
    effective_mode = "offline" if (kill or not cloud_ok) else "online"

    return {
        "service": "gateway",
        "status": "ok" if all_core_ok else "degraded",
        "mode": effective_mode,
        "kill_switch": kill,
        "cloud_api_reachable": cloud_ok,
        "cloud_detail": cloud_detail,
        "provider": cfg.online_provider,
        "online_model": cfg.gemini_model if cfg.online_provider.lower() == "gemini" else cfg.groq_model,
        "offline_model": cfg.ollama_model,
        "services": services,
    }


@app.get("/admin/killswitch")
async def get_killswitch_state(admin: TokenUser = Depends(require_roles("admin"))):
    return {"enabled": await get_kill_switch()}


@app.post("/admin/killswitch")
async def update_killswitch(body: KillSwitchRequest, admin: TokenUser = Depends(require_roles("admin"))):
    doc = await set_kill_switch(body.enabled, updated_by=admin.email)
    await check_cloud_reachable(force=True)
    await log_trace(
        service="gateway",
        path="/admin/killswitch",
        method="POST",
        status_code=200,
        latency_ms=1,
        user_email=admin.email,
        user_role=admin.role,
        mode="offline" if body.enabled else "online",
    )
    return {"enabled": doc["enabled"], "updated_by": doc["updated_by"], "updated_at": doc["updated_at"]}


@app.get("/admin/traces")
async def get_traces(admin: TokenUser = Depends(require_roles("admin"))):
    db = get_db()
    docs = await db.traces.find({}, {"_id": 0}).sort("created_at", -1).to_list(length=50)
    per_course: dict[str, dict[str, Any]] = {}
    for t in docs:
        cid = t.get("course_id") or "system"
        agg = per_course.setdefault(
            cid,
            {"course_id": cid, "requests": 0, "tokens_in": 0, "tokens_out": 0, "audio_seconds": 0.0, "cost_usd": 0.0, "avg_latency_ms": 0},
        )
        agg["requests"] += 1
        agg["tokens_in"] += int(t.get("tokens_in", 0))
        agg["tokens_out"] += int(t.get("tokens_out", 0))
        agg["audio_seconds"] = round(agg["audio_seconds"] + float(t.get("audio_seconds", 0.0)), 2)
        agg["cost_usd"] = round(agg["cost_usd"] + float(t.get("cost_usd", 0.0)), 6)
        agg["avg_latency_ms"] += int(t.get("latency_ms", 0))
    for agg in per_course.values():
        if agg["requests"]:
            agg["avg_latency_ms"] = round(agg["avg_latency_ms"] / agg["requests"])
    return {"traces": docs, "by_course": list(per_course.values())}


@app.post("/admin/courses", status_code=status.HTTP_201_CREATED)
async def upload_course_pack(
    request: Request,
    course_yaml: str = Form(...),
    eval_jsonl: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    admin: TokenUser = Depends(require_roles("admin")),
):
    """Upload, ingest, and enroll demo student/faculty for a surprise course pack (zero code changes)."""
    cfg = get_settings()
    try:
        parsed = yaml.safe_load(course_yaml)
        course = CourseConfig.model_validate(parsed)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid course.yaml: {exc}")

    folder = re.sub(r"[^a-zA-Z0-9_-]", "-", course.id).strip("-")
    course_dir = Path(cfg.courses_dir) / folder
    sources_dir = course_dir / "sources"
    eval_dir = course_dir / "eval"
    sources_dir.mkdir(parents=True, exist_ok=True)
    eval_dir.mkdir(parents=True, exist_ok=True)
    (course_dir / "course.yaml").write_text(course_yaml, encoding="utf-8")

    saved_files = []
    for f in files:
        fname = safe_filename(f.filename or "")
        ext = Path(fname).suffix.lower()
        if ext not in ALLOWED_SOURCE_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"Unsupported source type '{ext}'.")
        content = await f.read(cfg.max_upload_bytes + 1)
        if len(content) > cfg.max_upload_bytes:
            raise HTTPException(status_code=413, detail=f"File '{fname}' exceeds 10 MB.")
        (sources_dir / fname).write_bytes(content)
        saved_files.append(fname)

    if eval_jsonl.strip():
        (eval_dir / "questions.jsonl").write_text(eval_jsonl.strip() + "\n", encoding="utf-8")

    # Enroll demo student and faculty accounts in MongoDB so they can access immediately
    enrolled_users: list[str] = []
    try:
        db = get_db()
        for email in (cfg.demo_student_email.lower().strip(), cfg.demo_faculty_email.lower().strip()):
            if email:
                res = await db.users.update_one(
                    {"email": email},
                    {"$addToSet": {"courses": course.id}},
                )
                if res.matched_count:
                    enrolled_users.append(email)
    except Exception as exc:
        print(f"[gateway] enroll warning for {course.id}: {exc}")

    # Trigger RAG ingestion immediately when source files are included
    ingest_result: dict[str, Any] | None = None
    ingest_error: str | None = None
    if saved_files:
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                r = await client.post(
                    f"{cfg.rag_url.rstrip('/')}/courses/{course.id}/ingest",
                    headers=auth_headers_from_request(request),
                )
            if r.status_code == 200:
                ingest_result = r.json().get("result", r.json())
            else:
                ingest_error = f"Ingest returned HTTP {r.status_code}: {scrub_secrets(r.text[:200])}"
        except Exception as exc:
            ingest_error = f"Ingest request failed: {type(exc).__name__}"

    return {
        "course_id": course.id,
        "folder": folder,
        "saved_files": saved_files,
        "enrolled_users": enrolled_users,
        "ingest": ingest_result,
        "ingest_error": ingest_error,
    }


def _extract_course_id(path: str) -> str:
    m = re.match(r"^/courses/([^/]+)", path)
    return m.group(1) if m else ""


def _resolve_backend(path: str, method: str) -> tuple[str, bool]:
    """Return (target_base_url, requires_jwt)."""
    cfg = get_settings()
    if path in {"/auth/login", "/auth/refresh"}:
        return cfg.auth_url, False
    if path.startswith("/auth/"):
        return cfg.auth_url, True
    if path == "/courses" or re.match(r"^/courses/[^/]+$", path):
        return cfg.rag_url, True
    if re.match(r"^/courses/[^/]+/(ingest|ask|retrieve|eval|chunks/.+)$", path):
        return cfg.rag_url, True
    if re.match(r"^/courses/[^/]+/lessons/watched$", path):
        return cfg.practice_url, True
    if re.match(r"^/courses/[^/]+/lessons$", path) or path.startswith("/jobs/") or path.startswith("/lessons/"):
        return cfg.teach_url, True
    if (
        re.match(r"^/courses/[^/]+/(practice/.+|raise-hand|class)$", path)
        or path == "/progress"
    ):
        return cfg.practice_url, True
    if path.startswith("/tts/"):
        return cfg.tts_url, True
    return "", False


async def _proxy(request: Request, target_base: str, requires_jwt: bool) -> Response:
    start = time.monotonic()
    path = request.url.path
    query = request.url.query
    url = f"{target_base.rstrip('/')}{path}" + (f"?{query}" if query else "")

    user: TokenUser | None = None
    if requires_jwt:
        tok = extract_bearer_token(request, None) if not request.headers.get("authorization") else request.headers["authorization"].split(" ", 1)[-1]
        payload = decode_token(tok, expected_type="access")
        role = payload.get("role", "")
        if role not in {"student", "faculty", "admin"}:
            raise HTTPException(status_code=401, detail="Invalid role claim.")
        user = TokenUser(
            sub=str(payload["sub"]),
            email=str(payload.get("email", "")),
            name=str(payload.get("name", "")),
            role=role,  # type: ignore[arg-type]
            courses=[str(c) for c in payload.get("courses", [])],
        )

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length", "connection"}
    }
    body = await request.body()

    try:
        async with httpx.AsyncClient(timeout=150.0) as client:
            resp = await client.request(
                method=request.method,
                url=url,
                headers=headers,
                content=body,
            )
    except Exception as exc:
        latency = int((time.monotonic() - start) * 1000)
        await log_trace(
            service="gateway",
            path=path,
            method=request.method,
            status_code=502,
            latency_ms=latency,
            user_email=user.email if user else "",
            user_role=user.role if user else "",
            course_id=_extract_course_id(path),
            error=type(exc).__name__,
        )
        return JSONResponse(status_code=502, content={"detail": f"Upstream service unreachable ({type(exc).__name__})."})

    latency = int((time.monotonic() - start) * 1000)
    ctype = resp.headers.get("content-type", "")
    mode = "online"
    model_provider = ""
    model_name = ""
    tokens_in = 0
    tokens_out = 0
    audio_s = 0.0
    cost = 0.0

    if "application/json" in ctype:
        try:
            data = json.loads(resp.content)
            if isinstance(data, dict) and isinstance(data.get("model"), dict):
                mode = data["model"].get("mode", mode)
                model_provider = data["model"].get("provider", "")
                model_name = data["model"].get("name", "")
            if isinstance(data, dict) and isinstance(data.get("metrics"), dict):
                tokens_in = int(data["metrics"].get("tokens_in", 0))
                tokens_out = int(data["metrics"].get("tokens_out", 0))
                audio_s = float(data["metrics"].get("audio_seconds", 0.0))
                cost = float(data["metrics"].get("cost_usd", 0.0))
        except Exception:
            pass

    if path not in {"/health"} and not path.startswith("/jobs/"):
        await log_trace(
            service="gateway",
            path=path,
            method=request.method,
            status_code=resp.status_code,
            latency_ms=latency,
            user_email=user.email if user else "",
            user_role=user.role if user else "",
            course_id=_extract_course_id(path),
            mode=mode,
            model_provider=model_provider,
            model_name=model_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            audio_seconds=audio_s,
            cost_usd=cost,
            error=None if resp.status_code < 400 else scrub_secrets(resp.text[:160]),
        )

    out_headers = {}
    for h in ("content-disposition", "cache-control"):
        if h in resp.headers:
            out_headers[h] = resp.headers[h]
    return Response(content=resp.content, status_code=resp.status_code, media_type=ctype.split(";")[0] if ctype else None, headers=out_headers)


@app.get("/media/{rel_path:path}")
async def serve_media(rel_path: str, request: Request, user: TokenUser = Depends(require_auth)):
    cfg = get_settings()
    base = Path(cfg.media_dir).resolve()
    target = (base / rel_path).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    mime, _ = mimetypes.guess_type(str(target))
    return FileResponse(str(target), media_type=mime or "application/octet-stream")


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def router(full_path: str, request: Request):
    path = "/" + full_path.lstrip("/")
    target_base, needs_jwt = _resolve_backend(path, request.method)
    if target_base:
        return await _proxy(request, target_base, needs_jwt)

    # Otherwise serve the built React SPA through the internal web container.
    cfg = get_settings()
    web_url = f"{cfg.web_url.rstrip('/')}{path}"
    if request.url.query:
        web_url += f"?{request.url.query}"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(web_url)
        ctype = r.headers.get("content-type", "text/html")
        return Response(content=r.content, status_code=r.status_code, media_type=ctype.split(";")[0])
    except Exception as exc:
        return JSONResponse(status_code=502, content={"detail": f"Web service unreachable ({type(exc).__name__})."})
