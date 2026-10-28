import pytest
from pydantic import ValidationError

from app.models.schemas import DocumentIngestRequest, SearchRequest


def test_ingest_schema_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        DocumentIngestRequest(title="Guide", content="Useful content", extra="not-allowed")


def test_ingest_schema_rejects_blank_title() -> None:
    with pytest.raises(ValidationError):
        DocumentIngestRequest(title="   ", content="Some body")


def test_search_schema_validates_top_k() -> None:
    assert SearchRequest(query="find deployment", top_k=3).top_k == 3
    with pytest.raises(ValidationError):
        SearchRequest(query="find deployment", top_k=50)


def test_search_schema_rejects_too_short_query() -> None:
    with pytest.raises(ValidationError):
        SearchRequest(query="x")
