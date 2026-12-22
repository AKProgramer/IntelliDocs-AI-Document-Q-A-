from datetime import datetime
from uuid import UUID, uuid4

from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    source: Mapped[str] = mapped_column(String(512), nullable=False, default="manual-upload")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(settings.vector_dimensions), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    document: Mapped[Document] = relationship(back_populates="chunks")


Index("ix_document_chunks_document_id", DocumentChunk.document_id)


INGESTION_STATUSES = ("ingested", "rejected", "api_error")
INGESTION_MODES = ("file", "json")


class IngestionLog(Base):
    """One row per request handled by the n8n ingestion workflow.

    n8n writes these rows directly with its PostgreSQL node (see
    n8n/workflows/document-ingestion.json); the API only reads them.
    """

    __tablename__ = "ingestion_log"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in INGESTION_STATUSES) + ")",
            name="ck_ingestion_log_status",
        ),
        CheckConstraint(
            "mode IN (" + ", ".join(f"'{m}'" for m in INGESTION_MODES) + ")",
            name="ck_ingestion_log_mode",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    execution_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    filename: Mapped[str | None] = mapped_column(String(255))
    title: Mapped[str | None] = mapped_column(String(240))
    source: Mapped[str | None] = mapped_column(String(512))
    content_chars: Mapped[int | None] = mapped_column(Integer)
    # Deliberately not a foreign key: the log must outlive deleted documents.
    document_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    chunk_count: Mapped[int | None] = mapped_column(Integer)
    api_status: Mapped[int | None] = mapped_column(Integer)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


Index("ix_ingestion_log_created_at", IngestionLog.created_at)
Index("ix_ingestion_log_status", IngestionLog.status)
