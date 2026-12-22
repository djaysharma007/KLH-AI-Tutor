"""Shared configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "klh-ai-tutor"
    jwt_secret: str = "dev-insecure-change-me-in-env-please"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    online_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_vision_model: str = "gemini-2.5-flash"

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_vision_model: str = "meta-llama/llama-4-scout-17b-16e-instruct"

    cloud_timeout_s: float = 25.0
    kill_switch_initial: bool = False

    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:3b"

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    tts_online_voice: str = "en-IN-NeerjaNeural"
    piper_voice_path: str = "/models/piper/en_US-lessac-medium.onnx"
    piper_voice_config: str = "/models/piper/en_US-lessac-medium.onnx.json"
    whisper_model: str = "tiny.en"

    mongo_url: str = "mongodb://mongo:27017"
    mongo_db: str = "klh_ai_tutor"
    chroma_host: str = "chroma"
    chroma_port: int = 8000

    media_dir: str = "/media"
    courses_dir: str = "/app/courses"
    prompts_dir: str = "/app/prompts"

    web_url: str = "http://web:80"
    auth_url: str = "http://auth:8001"
    rag_url: str = "http://rag:8002"
    teach_url: str = "http://teach:8003"
    practice_url: str = "http://practice:8004"
    tts_url: str = "http://tts:8005"

    max_upload_bytes: int = 10 * 1024 * 1024

    demo_student_email: str = "student@klh.edu"
    demo_student_password: str = "ChangeMeStudent123!"
    demo_student_name: str = "Demo Student"
    demo_student_courses: str = ""

    demo_faculty_email: str = "faculty@klh.edu"
    demo_faculty_password: str = "ChangeMeFaculty123!"
    demo_faculty_name: str = "Demo Faculty"
    demo_faculty_courses: str = ""

    demo_admin_email: str = "admin@klh.edu"
    demo_admin_password: str = "ChangeMeAdmin123!"
    demo_admin_name: str = "Demo Admin"

    def parse_course_list(self, raw: str) -> list[str]:
        return [c.strip() for c in raw.split(",") if c.strip()]

    def has_online_key(self) -> bool:
        provider = self.online_provider.lower().strip()
        if provider == "gemini":
            return bool(self.gemini_api_key.strip())
        if provider == "groq":
            return bool(self.groq_api_key.strip())
        return bool(self.gemini_api_key.strip() or self.groq_api_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def ensure_dirs(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    for sub in ("audio", "lessons", "uploads"):
        os.makedirs(os.path.join(cfg.media_dir, sub), exist_ok=True)
