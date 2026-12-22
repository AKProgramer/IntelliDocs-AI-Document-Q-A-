from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.database import get_db
from app.main import app


class FakeScalarResult:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self._rows = rows

    def all(self) -> list[SimpleNamespace]:
        return self._rows


class FakeSession:
    """Records the statement and returns canned rows instead of querying PostgreSQL."""

    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = rows
        self.statements: list[str] = []

    def scalars(self, statement):  # noqa: ANN001 - mirrors Session.scalars
        compiled = statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        self.statements.append(str(compiled))
        return FakeScalarResult(self.rows)


def log_row(**overrides) -> SimpleNamespace:  # noqa: ANN003
    row = {
        "id": 1,
        "execution_id": "42",
        "status": "ingested",
        "mode": "file",
        "filename": "runbook.md",
        "title": "runbook",
        "source": "upload://runbook.md",
        "content_chars": 1200,
        "document_id": uuid4(),
        "chunk_count": 2,
        "api_status": 201,
        "errors": [],
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
    }
    row.update(overrides)
    return SimpleNamespace(**row)


@pytest.fixture
def session() -> Iterator[FakeSession]:
    fake = FakeSession(
        [
            log_row(),
            log_row(
                id=2,
                status="rejected",
                mode="json",
                filename=None,
                document_id=None,
                chunk_count=None,
                api_status=None,
                errors=[{"field": "title", "message": "Field is required."}],
            ),
        ]
    )
    app.dependency_overrides[get_db] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_db, None)


def test_lists_ingestion_logs(session: FakeSession) -> None:
    response = TestClient(app).get("/ingestion-logs", params={"limit": 10})
    assert response.status_code == 200
    body = response.json()
    assert [entry["status"] for entry in body] == ["ingested", "rejected"]
    assert body[1]["errors"] == [{"field": "title", "message": "Field is required."}]
    assert "LIMIT 10" in session.statements[0]
    assert "ORDER BY ingestion_log.created_at DESC" in session.statements[0]


def test_filters_ingestion_logs_by_status(session: FakeSession) -> None:
    response = TestClient(app).get("/ingestion-logs", params={"status": "rejected"})
    assert response.status_code == 200
    assert "ingestion_log.status = 'rejected'" in session.statements[0]


def test_rejects_unknown_status_filter(session: FakeSession) -> None:
    response = TestClient(app).get("/ingestion-logs", params={"status": "maybe"})
    assert response.status_code == 422
    assert session.statements == []
