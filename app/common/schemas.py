"""Shared Pydantic contracts for response envelopes, courses, decks, and auth."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


class SourceRef(BaseModel):
    file: str
    page: int = Field(ge=1)
    chunk_id: str | None = None
    excerpt: str | None = None
    score: float | None = None


class ModelInfo(BaseModel):
    provider: str = ""
    name: str = ""
    mode: Literal["online", "offline"] = "online"


class MetricsInfo(BaseModel):
    latency_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    audio_seconds: float = 0.0
    cost_usd: float = 0.0


class ResponseEnvelope(BaseModel):
    course_id: str = ""
    task: str
    modality: Literal["text", "image", "audio", "deck", "eval", "system"] = "text"
    result: dict[str, Any] = Field(default_factory=dict)
    sources: list[SourceRef] = Field(default_factory=list)
    notice: str | None = None
    model: ModelInfo = Field(default_factory=ModelInfo)
    metrics: MetricsInfo = Field(default_factory=MetricsInfo)
    error: str | None = None


class TaskSpec(BaseModel):
    name: str
    description: str = ""
    extra_fields: list[str] = Field(default_factory=list)
    prompt_hint: str = ""


class TasksConfig(BaseModel):
    text: TaskSpec
    image: TaskSpec
    audio: TaskSpec


class TeachConfig(BaseModel):
    slides: int = Field(default=7, ge=6, le=10)
    voice: str = "en-IN-NeerjaNeural"
    layouts: list[str] = Field(
        default_factory=lambda: ["title", "objectives", "bullets", "worked_example", "summary"]
    )


class CourseConfig(BaseModel):
    id: str
    title: str
    sdp_no: int
    cluster: str
    audience: str
    persona: str
    notice: str | None = None
    topics: list[str]
    tasks: TasksConfig
    teach: TeachConfig
    refuse_when: list[str] = Field(default_factory=list)
    # Optional metadata populated at load time (not required in YAML)
    source_files: list[str] = Field(default_factory=list)
    folder_name: str = ""


class BulletSource(BaseModel):
    file: str
    page: int = Field(ge=1)
    chunk_id: str
    excerpt: str = ""


class SlideBullet(BaseModel):
    id: str
    text: str
    narration: str
    source: BulletSource | None = None
    audio_url: str | None = None
    duration_s: float = 0.0


class SlideItem(BaseModel):
    slide_no: int = Field(ge=1)
    layout: Literal["title", "objectives", "bullets", "two_column", "worked_example", "summary"]
    title: str
    subtitle: str | None = None
    bullets: list[SlideBullet] = Field(default_factory=list)
    left_label: str | None = None
    right_label: str | None = None
    check_question: str | None = None
    citation_footer: str = ""
    speaker_notes: str = ""
    notice: str | None = None

    @model_validator(mode="after")
    def validate_content_sources(self) -> "SlideItem":
        if self.layout in {"bullets", "two_column", "worked_example"}:
            for b in self.bullets:
                if b.source is None or not b.source.file or not b.source.chunk_id:
                    raise ValueError(f"Slide {self.slide_no} bullet '{b.id}' is missing a source citation")
        return self


class CheckQuestionItem(BaseModel):
    id: str
    question: str
    expected_points: list[str] = Field(default_factory=list)
    source: BulletSource | None = None


class DeckJSON(BaseModel):
    lesson_id: str
    course_id: str
    course_title: str
    topic: str
    level: Literal["beginner", "intermediate", "exam"] = "intermediate"
    length_min: Literal[5, 10] = 5
    objectives: list[str] = Field(min_length=2, max_length=3)
    slides: list[SlideItem] = Field(min_length=6, max_length=8)
    check_questions: list[CheckQuestionItem] = Field(default_factory=list)
    notice: str | None = None
    pptx_url: str | None = None
    total_duration_s: float = 0.0
    status: Literal["draft", "published"] = "draft"
    model: ModelInfo = Field(default_factory=ModelInfo)


class TokenUser(BaseModel):
    sub: str
    email: str
    name: str
    role: Literal["student", "faculty", "admin"]
    courses: list[str] = Field(default_factory=list)
