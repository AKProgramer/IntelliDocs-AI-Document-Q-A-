from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.db_models import Document, DocumentChunk
from app.models.schemas import SearchHit
from app.services.ai_provider import OpenAIService


def retrieve_chunks(
    db: Session, query: str, top_k: int, ai_service: OpenAIService
) -> list[SearchHit]:
    """Retrieve passages with a weighted blend of vector and lexical relevance."""
    vector = ai_service.embed_texts([query])[0]
    vector_score = 1.0 - DocumentChunk.embedding.cosine_distance(vector)
    lexical_score = func.ts_rank_cd(
        func.to_tsvector("english", DocumentChunk.content),
        func.plainto_tsquery("english", query),
    )
    hybrid_score = (vector_score * 0.75) + (lexical_score * 0.25)

    statement = (
        select(
            DocumentChunk,
            Document.title,
            Document.source,
            vector_score.label("vector_score"),
            lexical_score.label("lexical_score"),
            hybrid_score.label("hybrid_score"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .order_by(hybrid_score.desc())
        .limit(top_k)
    )
    rows = db.execute(statement).all()
    hits: list[SearchHit] = []
    for rank, row in enumerate(rows, start=1):
        chunk = row[0]
        hits.append(
            SearchHit(
                citation_id=f"S{rank}",
                document_id=chunk.document_id,
                chunk_id=chunk.id,
                title=row[1],
                source=row[2],
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                vector_score=float(row[3] or 0.0),
                lexical_score=float(row[4] or 0.0),
                hybrid_score=float(row[5] or 0.0),
            )
        )
    return hits
