"""Single shared JWT authentication and authorization dependency for all services."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.common.config import get_settings
from app.common.schemas import TokenUser

bearer_scheme = HTTPBearer(auto_error=False)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(
    user_id: str,
    email: str,
    name: str,
    role: str,
    courses: list[str],
) -> str:
    cfg = get_settings()
    now = _utcnow()
    payload = {
        "sub": user_id,
        "email": email,
        "name": name,
        "role": role,
        "courses": courses,
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.access_token_minutes)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)


def create_refresh_token(user_id: str, email: str) -> str:
    cfg = get_settings()
    now = _utcnow()
    payload = {
        "sub": user_id,
        "email": email,
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=cfg.refresh_token_days)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)


def decode_token(token: str, expected_type: str = "access") -> dict:
    cfg = get_settings()
    try:
        payload = jwt.decode(
            token,
            cfg.jwt_secret,
            algorithms=[cfg.jwt_algorithm],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired. Sign in again or refresh your token.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature or format.",
        )

    if payload.get("type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Expected {expected_type} token.",
        )
    return payload


def extract_bearer_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    if credentials and credentials.scheme.lower() == "bearer" and credentials.credentials:
        return credentials.credentials
    query_token = request.query_params.get("token")
    if query_token:
        return query_token
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Sign in to continue.",
    )


def require_auth(token: str = Depends(extract_bearer_token)) -> TokenUser:
    payload = decode_token(token, expected_type="access")
    role = payload.get("role", "")
    if role not in {"student", "faculty", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token contains an unknown role claim.",
        )
    courses = payload.get("courses", [])
    if not isinstance(courses, list):
        courses = []
    return TokenUser(
        sub=str(payload["sub"]),
        email=str(payload.get("email", "")),
        name=str(payload.get("name", "")),
        role=role,  # type: ignore[arg-type]
        courses=[str(c) for c in courses],
    )


def check_role(user: TokenUser, allowed_roles: Iterable[str]) -> None:
    allowed = set(allowed_roles)
    if user.role not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{user.role}' cannot access this endpoint. Required: {', '.join(sorted(allowed))}.",
        )


def check_course_access(user: TokenUser, course_id: str) -> None:
    if user.role == "admin" or "*" in user.courses:
        return
    if course_id not in user.courses:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not enrolled in or assigned to course '{course_id}'.",
        )


def require_roles(*roles: str):
    def _dep(user: TokenUser = Depends(require_auth)) -> TokenUser:
        check_role(user, roles)
        return user

    return _dep


def auth_headers_from_request(request: Request) -> dict[str, str]:
    auth = request.headers.get("authorization")
    if auth:
        return {"Authorization": auth}
    token = request.query_params.get("token")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}
