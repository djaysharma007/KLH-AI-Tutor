"""Auth service: Argon2 passwords, JWT login/refresh, user management, demo seeding."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, EmailStr, Field

from app.common.config import get_settings
from app.common.courses import list_all_courses
from app.common.db import ensure_indexes, get_db, ping_mongo
from app.common.schemas import TokenUser
from app.common.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    require_auth,
    require_roles,
)

ph = PasswordHasher()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class CreateUserRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = Field(min_length=1, max_length=120)
    role: Literal["student", "faculty", "admin"]
    courses: list[str] = Field(default_factory=list)


class UpdateUserRequest(BaseModel):
    name: str | None = None
    role: Literal["student", "faculty", "admin"] | None = None
    courses: list[str] | None = None
    password: str | None = None


def _public_user(doc: dict) -> dict:
    return {
        "id": str(doc["user_id"]),
        "email": doc["email"],
        "name": doc["name"],
        "role": doc["role"],
        "courses": list(doc.get("courses", [])),
        "created_at": doc.get("created_at", ""),
    }


async def seed_demo_users() -> None:
    cfg = get_settings()
    db = get_db()
    all_course_ids = [c.id for c in list_all_courses()]

    student_courses = cfg.parse_course_list(cfg.demo_student_courses) or all_course_ids
    faculty_courses = cfg.parse_course_list(cfg.demo_faculty_courses) or all_course_ids

    seeds = [
        {
            "email": cfg.demo_student_email.lower().strip(),
            "password": cfg.demo_student_password,
            "name": cfg.demo_student_name,
            "role": "student",
            "courses": student_courses,
        },
        {
            "email": cfg.demo_faculty_email.lower().strip(),
            "password": cfg.demo_faculty_password,
            "name": cfg.demo_faculty_name,
            "role": "faculty",
            "courses": faculty_courses,
        },
        {
            "email": cfg.demo_admin_email.lower().strip(),
            "password": cfg.demo_admin_password,
            "name": cfg.demo_admin_name,
            "role": "admin",
            "courses": ["*"],
        },
    ]

    now = datetime.now(timezone.utc).isoformat()
    for seed in seeds:
        existing = await db.users.find_one({"email": seed["email"]})
        if existing is None:
            await db.users.insert_one(
                {
                    "user_id": uuid.uuid4().hex,
                    "email": seed["email"],
                    "password_hash": ph.hash(seed["password"]),
                    "name": seed["name"],
                    "role": seed["role"],
                    "courses": seed["courses"],
                    "created_at": now,
                }
            )
        else:
            # Keep demo course enrollment synced with discovered courses on restart.
            merged = sorted(set(existing.get("courses", [])) | set(seed["courses"])) if seed["role"] != "admin" else ["*"]
            await db.users.update_one(
                {"_id": existing["_id"]},
                {"$set": {"courses": merged}},
            )


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await ensure_indexes()
        await seed_demo_users()
    except Exception as exc:
        print(f"[auth] startup warning: {exc}")
    yield


app = FastAPI(title="KLH-AI Tutor Auth Service", lifespan=lifespan)


@app.get("/health")
async def health():
    mongo_ok = await ping_mongo()
    return {
        "service": "auth",
        "status": "ok" if mongo_ok else "degraded",
        "mongo": mongo_ok,
    }


@app.post("/auth/login")
async def login(body: LoginRequest):
    db = get_db()
    email = body.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    try:
        ph.verify(user["password_hash"], body.password)
    except VerifyMismatchError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if ph.check_needs_rehash(user["password_hash"]):
        await db.users.update_one({"_id": user["_id"]}, {"$set": {"password_hash": ph.hash(body.password)}})

    courses = list(user.get("courses", []))
    access = create_access_token(user["user_id"], user["email"], user["name"], user["role"], courses)
    refresh = create_refresh_token(user["user_id"], user["email"])
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": get_settings().access_token_minutes * 60,
        "user": _public_user(user),
    }


@app.post("/auth/refresh")
async def refresh_token(body: RefreshRequest):
    payload = decode_token(body.refresh_token, expected_type="refresh")
    db = get_db()
    user = await db.users.find_one({"user_id": payload["sub"]})
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User no longer exists.")
    courses = list(user.get("courses", []))
    access = create_access_token(user["user_id"], user["email"], user["name"], user["role"], courses)
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": get_settings().access_token_minutes * 60,
        "user": _public_user(user),
    }


@app.get("/auth/me")
async def me(user: TokenUser = Depends(require_auth)):
    return {
        "id": user.sub,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "courses": user.courses,
    }


@app.get("/auth/users")
async def list_users(admin: TokenUser = Depends(require_roles("admin"))):
    db = get_db()
    docs = await db.users.find({}, {"password_hash": 0}).sort("created_at", -1).to_list(length=200)
    return {"users": [_public_user(d) for d in docs]}


@app.post("/auth/users", status_code=status.HTTP_201_CREATED)
async def create_user(body: CreateUserRequest, admin: TokenUser = Depends(require_roles("admin"))):
    db = get_db()
    email = body.email.lower().strip()
    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with that email already exists.")
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "user_id": uuid.uuid4().hex,
        "email": email,
        "password_hash": ph.hash(body.password),
        "name": body.name.strip(),
        "role": body.role,
        "courses": ["*"] if body.role == "admin" else body.courses,
        "created_at": now,
    }
    await db.users.insert_one(doc)
    return {"user": _public_user(doc)}


@app.patch("/auth/users/{user_id}")
async def update_user(user_id: str, body: UpdateUserRequest, admin: TokenUser = Depends(require_roles("admin"))):
    db = get_db()
    existing = await db.users.find_one({"user_id": user_id})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    updates: dict = {}
    if body.name is not None:
        updates["name"] = body.name.strip()
    if body.role is not None:
        updates["role"] = body.role
    if body.courses is not None:
        updates["courses"] = ["*"] if (body.role or existing["role"]) == "admin" else body.courses
    if body.password:
        updates["password_hash"] = ph.hash(body.password)
    if updates:
        await db.users.update_one({"user_id": user_id}, {"$set": updates})
    updated = await db.users.find_one({"user_id": user_id})
    return {"user": _public_user(updated)}
