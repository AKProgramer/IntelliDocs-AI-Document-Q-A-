from datetime import datetime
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
