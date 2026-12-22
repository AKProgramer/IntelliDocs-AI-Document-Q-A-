from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    source: str = Field(default="manual-upload", min_length=1, max_length=512)
    content: str = Field(min_length=1, max_length=200_000)

    @field_validator("title", "source", "content")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Value must contain non-whitespace characters.")
        return trimmed


class DocumentSummary(BaseModel):
    id: UUID
    title: str
    source: str
    chunk_count: int
    created_at: datetime | None = None


class DocumentDetail(BaseModel):
    id: UUID
    title: str
    source: str
    chunk_count: int
    created_at: datetime | None = None


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Query must not be blank.")
        return trimmed


class SearchHit(BaseModel):
    citation_id: str
    document_id: UUID
    chunk_id: UUID
    title: str
    source: str
    chunk_index: int
    content: str
    vector_score: float
    lexical_score: float
    hybrid_score: float


class AskResponse(BaseModel):
    query: str
    answer: str
    citations: list[SearchHit]
    retrieved_count: int


IngestionStatus = Literal["ingested", "rejected", "api_error"]


class IngestionLogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    execution_id: str | None
    status: IngestionStatus
    mode: Literal["file", "json"]
    filename: str | None
    title: str | None
    source: str | None
    content_chars: int | None
    document_id: UUID | None
    chunk_count: int | None
    api_status: int | None
    errors: list[dict[str, Any]]
    created_at: datetime
