import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.schemas import (
    AskResponse,
    DocumentDetail,
    DocumentIngestRequest,
    DocumentSummary,
    IngestionLogEntry,
    IngestionStatus,
    SearchHit,
    SearchRequest,
)
from app.services.ai_provider import AIServiceError, OpenAIService
from app.services.chunking import chunk_text

router = APIRouter()


def get_ai_service() -> OpenAIService:
    return OpenAIService()


def _provider_error(exc: AIServiceError) -> HTTPException:
    return HTTPException(status_code=503, detail=str(exc))


def _document_counts(db: Session, document_ids: list[UUID]) -> dict[UUID, int]:
    from app.models.db_models import DocumentChunk

    if not document_ids:
        return {}
    rows = db.execute(
        select(DocumentChunk.document_id, func.count(DocumentChunk.id))
        .where(DocumentChunk.document_id.in_(document_ids))
        .group_by(DocumentChunk.document_id)
    ).all()
    return {row[0]: int(row[1]) for row in rows}


@router.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    """Report API process health; this endpoint does not verify DB connectivity."""
    return {"status": "ok"}


@router.post(
    "/documents",
    response_model=DocumentSummary,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
def ingest_document(
    payload: DocumentIngestRequest,
    db: Session = Depends(get_db),
    ai_service: OpenAIService = Depends(get_ai_service),
) -> DocumentSummary:
    from app.models.db_models import Document, DocumentChunk

    chunks = chunk_text(payload.content, settings.chunk_size, settings.chunk_overlap)
    if not chunks:
        raise HTTPException(status_code=422, detail="Document has no usable text.")
    try:
        vectors = ai_service.embed_texts([chunk.content for chunk in chunks])
    except AIServiceError as exc:
        raise _provider_error(exc) from exc

    if len(vectors) != len(chunks):
        raise HTTPException(status_code=503, detail="Embedding provider returned an unexpected number of vectors.")

    document = Document(
        title=payload.title,
        source=payload.source,
        content_hash=hashlib.sha256(payload.content.encode("utf-8")).hexdigest(),
    )
    document.chunks = [
        DocumentChunk(chunk_index=chunk.index, content=chunk.content, embedding=vector)
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not save the document to the database.") from exc

    return DocumentSummary(
        id=document.id,
        title=document.title,
        source=document.source,
        chunk_count=len(chunks),
        created_at=document.created_at,
    )


@router.get("/documents", response_model=list[DocumentSummary], tags=["documents"])
def list_documents(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    from app.models.db_models import Document

    documents = db.scalars(select(Document).order_by(Document.created_at.desc()).limit(limit)).all()
    counts = _document_counts(db, [doc.id for doc in documents])
    return [
        DocumentSummary(
            id=doc.id,
            title=doc.title,
            source=doc.source,
            chunk_count=counts.get(doc.id, 0),
            created_at=doc.created_at,
        )
        for doc in documents
    ]


@router.get("/documents/{document_id}", response_model=DocumentDetail, tags=["documents"])
def get_document(document_id: UUID, db: Session = Depends(get_db)) -> DocumentDetail:
    from app.models.db_models import Document, DocumentChunk

    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    count = db.scalar(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
    ) or 0
    return DocumentDetail(
        id=document.id,
        title=document.title,
        source=document.source,
        chunk_count=int(count),
        created_at=document.created_at,
    )


@router.delete(
    "/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["documents"]
)
def delete_document(document_id: UUID, db: Session = Depends(get_db)) -> Response:
    from app.models.db_models import Document

    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        db.delete(document)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not delete the document.") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/ingestion-logs", response_model=list[IngestionLogEntry], tags=["ingestion"])
def list_ingestion_logs(
    limit: int = Query(default=50, ge=1, le=200),
    status_filter: IngestionStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[IngestionLogEntry]:
    """List requests handled by the n8n ingestion workflow, newest first."""
    from app.models.db_models import IngestionLog

    statement = select(IngestionLog).order_by(IngestionLog.created_at.desc(), IngestionLog.id.desc())
    if status_filter is not None:
        statement = statement.where(IngestionLog.status == status_filter)
    rows = db.scalars(statement.limit(limit)).all()
    return [IngestionLogEntry.model_validate(row) for row in rows]


@router.post("/search", response_model=list[SearchHit], tags=["retrieval"])
def search(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    ai_service: OpenAIService = Depends(get_ai_service),
) -> list[SearchHit]:
    from app.services.retrieval import retrieve_chunks

    top_k = min(payload.top_k or settings.default_top_k, settings.max_top_k)
    try:
        return retrieve_chunks(db, payload.query, top_k, ai_service)
    except AIServiceError as exc:
        raise _provider_error(exc) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Retrieval query failed.") from exc


@router.post("/ask", response_model=AskResponse, tags=["retrieval"])
def ask(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    ai_service: OpenAIService = Depends(get_ai_service),
) -> AskResponse:
    from app.services.retrieval import retrieve_chunks

    top_k = min(payload.top_k or settings.default_top_k, settings.max_top_k)
    try:
        passages = retrieve_chunks(db, payload.query, top_k, ai_service)
        if not passages:
            return AskResponse(
                query=payload.query,
                answer=(
                    "I couldn't find relevant passages in the knowledge base. "
                    "Ingest documents related to this question and try again."
                ),
                citations=[],
                retrieved_count=0,
            )
        answer = ai_service.generate_answer(payload.query, passages)
    except AIServiceError as exc:
        raise _provider_error(exc) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Retrieval query failed.") from exc
    return AskResponse(
        query=payload.query,
        answer=answer,
        citations=passages,
        retrieved_count=len(passages),
    )
