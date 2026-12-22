"""Checks for the n8n ingestion workflow in n8n/workflows/document-ingestion.json.

The structural tests need only Python. The behaviour tests run the workflow's
own Code-node JavaScript under Node.js with small stand-ins for n8n's `$input`,
`$json`, `$('Node')` and `$execution` helpers, and are skipped when `node` is
not on PATH.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.api.routes import router
from app.models.db_models import INGESTION_STATUSES, IngestionLog
from app.models.schemas import DocumentIngestRequest

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "n8n" / "workflows" / "document-ingestion.json"
WORKFLOW: dict[str, Any] = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
NODES: dict[str, dict[str, Any]] = {node["name"]: node for node in WORKFLOW["nodes"]}


def js(node_name: str) -> str:
    return NODES[node_name]["parameters"]["jsCode"]


def max_length(field: str) -> int:
    metadata = DocumentIngestRequest.model_fields[field].metadata
    return next(item.max_length for item in metadata if hasattr(item, "max_length"))


# --- structure -------------------------------------------------------------


def test_node_names_are_unique() -> None:
    assert len(NODES) == len(WORKFLOW["nodes"])


def test_workflow_uses_expected_n8n_nodes() -> None:
    types = {node["type"] for node in WORKFLOW["nodes"]}
    assert {
        "n8n-nodes-base.webhook",
        "n8n-nodes-base.extractFromFile",
        "n8n-nodes-base.code",
        "n8n-nodes-base.if",
        "n8n-nodes-base.httpRequest",
        "n8n-nodes-base.postgres",
        "n8n-nodes-base.respondToWebhook",
    } <= types


def test_connections_reference_existing_nodes_and_reach_every_node() -> None:
    edges: dict[str, list[str]] = {}
    for source, outputs in WORKFLOW["connections"].items():
        assert source in NODES, source
        for branch in outputs["main"]:
            for target in branch:
                assert target["node"] in NODES, target["node"]
                edges.setdefault(source, []).append(target["node"])

    seen, stack = set(), ["Receive document"]
    while stack:
        name = stack.pop()
        if name not in seen:
            seen.add(name)
            stack.extend(edges.get(name, []))
    assert seen == set(NODES)


def test_every_path_ends_by_logging_then_replying() -> None:
    connections = WORKFLOW["connections"]
    assert [t["node"] for t in connections["Record API result"]["main"][0]] == ["Log to PostgreSQL"]
    assert [t["node"] for t in connections["Record rejection"]["main"][0]] == ["Log to PostgreSQL"]
    assert [t["node"] for t in connections["Log to PostgreSQL"]["main"][0]] == ["Reply to caller"]
    valid_branch, invalid_branch = connections["Payload valid?"]["main"]
    assert [t["node"] for t in valid_branch] == ["POST /documents to RAG API"]
    assert [t["node"] for t in invalid_branch] == ["Record rejection"]


def test_webhook_replies_from_the_respond_node() -> None:
    webhook = NODES["Receive document"]["parameters"]
    assert webhook["httpMethod"] == "POST"
    assert webhook["responseMode"] == "responseNode"


def test_http_node_calls_the_fastapi_ingest_endpoint() -> None:
    http = NODES["POST /documents to RAG API"]
    assert http["parameters"]["method"] == "POST"
    path = "/" + http["parameters"]["url"].split("/", 3)[3]
    api_routes = {(route.path, method) for route in router.routes for method in route.methods}
    assert (path, "POST") in api_routes
    # Network failures must still reach the logging step instead of aborting the run.
    assert http["onError"] == "continueRegularOutput"
    assert http["parameters"]["options"]["response"]["response"]["neverError"] is True


def test_validation_limits_match_the_api_schema() -> None:
    match = re.search(r"const LIMITS = \{ title: (\d+), source: (\d+), content: (\d+) \}", js("Validate payload"))
    assert match, "LIMITS constant not found in the Validate payload node"
    assert tuple(int(v) for v in match.groups()) == (
        max_length("title"),
        max_length("source"),
        max_length("content"),
    )


def test_postgres_insert_matches_the_ingestion_log_table() -> None:
    params = NODES["Log to PostgreSQL"]["parameters"]
    assert params["operation"] == "executeQuery"
    match = re.search(r"INSERT INTO (\w+) \(([^)]*)\)", params["query"])
    assert match
    table, column_list = match.groups()
    columns = [c.strip() for c in column_list.split(",")]
    assert table == IngestionLog.__tablename__
    assert set(columns) <= set(IngestionLog.__table__.columns.keys())
    required = {c.name for c in IngestionLog.__table__.columns if not c.nullable and c.server_default is None}
    assert required - {"id"} <= set(columns)
    placeholders = re.findall(r"\$(\d+)", params["query"])
    assert [int(p) for p in placeholders] == list(range(1, len(columns) + 1))
    assert params["options"]["queryReplacement"].count("$json.") == len(columns)


def test_reply_maps_every_logged_status_to_an_http_code() -> None:
    expression = NODES["Reply to caller"]["parameters"]["options"]["responseCode"]
    for status in INGESTION_STATUSES:
        assert f"{status}:" in expression


# --- behaviour of the Code nodes (needs Node.js) ---------------------------

NODE_BIN = shutil.which("node")
needs_node = pytest.mark.skipif(NODE_BIN is None, reason="Node.js is not installed")

HARNESS = r"""
const fs = require('fs');
const { code, cases } = JSON.parse(fs.readFileSync(0, 'utf8'));
const run = new Function('$input', '$', '$json', '$execution', code);
const results = cases.map((c) => {
  const upstream = c.nodes || {};
  const $ = (name) => {
    if (!(name in upstream)) throw new Error('Unexpected node reference: ' + name);
    return { item: { json: upstream[name] } };
  };
  return run({ item: { json: c.json, binary: c.binary } }, $, c.json, { id: 'exec-1' });
});
process.stdout.write(JSON.stringify(results));
"""


def run_code_node(node_name: str, *cases: dict[str, Any]) -> list[dict[str, Any]]:
    completed = subprocess.run(
        [NODE_BIN, "-e", HARNESS],
        input=json.dumps({"code": js(node_name), "cases": list(cases)}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


def normalized(body: Any = None, file: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run the Normalize node on a fake webhook item and return its JSON output."""
    item: dict[str, Any] = {"json": {"headers": {}, "body": {} if body is None else body}}
    if file is not None:
        item["binary"] = {"file": file}
    return run_code_node("Normalize request", item)[0]["json"]


def validate(request: dict[str, Any], extracted_text: str | None = None) -> dict[str, Any]:
    current = {"extracted_text": extracted_text} if request["mode"] == "file" else request
    case = {"json": current, "nodes": {"Normalize request": request}}
    return run_code_node("Validate payload", case)[0]["json"]


def error_fields(result: dict[str, Any]) -> set[str]:
    return {error["field"] for error in result["errors"]}


@needs_node
def test_normalize_detects_json_and_file_requests() -> None:
    as_json = normalized({"title": "Guide", "content": "Body"})
    assert as_json["mode"] == "json"
    assert as_json["file"] is None
    assert as_json["execution_id"] == "exec-1"

    as_file = normalized({"title": "Runbook"}, {"fileName": "Runbook.MD", "mimeType": "text/markdown"})
    assert as_file["mode"] == "file"
    assert as_file["file"] == {"name": "Runbook.MD", "extension": "md", "mime_type": "text/markdown"}
    assert as_file["body"] == {"title": "Runbook"}

    as_array = normalized([1, 2, 3])
    assert as_array["body_is_object"] is False
    assert as_array["body"] == {}


@needs_node
def test_valid_json_payload_is_trimmed_and_defaults_source() -> None:
    result = validate(normalized({"title": "  Incident guide ", "content": "  Check the deploy timeline. "}))
    assert result["valid"] is True
    assert result["errors"] == []
    assert result["payload"] == {
        "title": "Incident guide",
        "source": "manual-upload",
        "content": "Check the deploy timeline.",
    }
    # The cleaned payload must also pass the API's own schema.
    DocumentIngestRequest(**result["payload"])


@needs_node
def test_json_payload_with_blank_title_and_unknown_field_is_rejected() -> None:
    result = validate(normalized({"title": "   ", "content": "Body", "author": "someone"}))
    assert result["valid"] is False
    assert result["payload"] is None
    assert error_fields(result) == {"title", "author"}


@needs_node
def test_wrong_types_and_missing_content_are_rejected() -> None:
    result = validate(normalized({"title": 42}))
    assert error_fields(result) == {"title", "content"}


@needs_node
def test_non_object_body_is_rejected() -> None:
    result = validate(normalized(["not", "an", "object"]))
    assert "body" in error_fields(result)


@needs_node
def test_content_over_the_api_limit_is_rejected() -> None:
    too_long = "x" * (max_length("content") + 1)
    result = validate(normalized({"title": "Big", "content": too_long}))
    assert error_fields(result) == {"content"}
    assert result["log"]["content_chars"] == len(too_long)


@needs_node
def test_text_file_upload_defaults_title_and_source_from_filename() -> None:
    request = normalized({}, {"fileName": "checkout-runbook.md", "mimeType": "text/markdown"})
    result = validate(request, extracted_text="# Checkout\nRoll back after confirming the regression.\n")
    assert result["valid"] is True
    assert result["payload"]["title"] == "checkout-runbook"
    assert result["payload"]["source"] == "upload://checkout-runbook.md"
    assert result["log"]["filename"] == "checkout-runbook.md"
    DocumentIngestRequest(**result["payload"])


@needs_node
def test_unsupported_file_type_and_empty_file_are_rejected() -> None:
    pdf = validate(normalized({}, {"fileName": "report.pdf", "mimeType": "application/pdf"}), "%PDF-1.7 ...")
    assert error_fields(pdf) == {"file"}
    assert "Unsupported file type" in pdf["errors"][0]["message"]

    empty = validate(normalized({}, {"fileName": "notes.txt", "mimeType": "text/plain"}), "   \n")
    assert error_fields(empty) == {"file"}


@needs_node
def test_file_upload_may_not_also_send_content_field() -> None:
    request = normalized({"content": "smuggled"}, {"fileName": "a.txt", "mimeType": "text/plain"})
    assert error_fields(validate(request, "real text")) == {"content"}


LOG_BASE = {
    "execution_id": "exec-1",
    "mode": "json",
    "filename": None,
    "title": "Guide",
    "source": "manual-upload",
    "content_chars": 10,
}


@needs_node
def test_rejection_record_matches_log_columns() -> None:
    errors = [{"field": "title", "message": "Field is required."}]
    record = run_code_node("Record rejection", {"json": {"valid": False, "errors": errors, "log": LOG_BASE}})[0]["json"]
    assert record == {
        **LOG_BASE,
        "status": "rejected",
        "document_id": None,
        "chunk_count": None,
        "api_status": None,
        "errors": errors,
    }


@needs_node
def test_api_result_record_covers_success_api_error_and_network_failure() -> None:
    upstream = {"Validate payload": {"valid": True, "errors": [], "log": LOG_BASE}}
    success, api_error, network = (
        r["json"]
        for r in run_code_node(
            "Record API result",
            {"json": {"statusCode": 201, "body": {"id": "3f1c", "chunk_count": 2}}, "nodes": upstream},
            {"json": {"statusCode": 503, "body": {"detail": "OPENAI_API_KEY is not configured."}}, "nodes": upstream},
            {"json": {"error": {"message": "connect ECONNREFUSED api:8000"}}, "nodes": upstream},
        )
    )
    assert success["status"] == "ingested"
    assert (success["document_id"], success["chunk_count"], success["api_status"]) == ("3f1c", 2, 201)
    assert success["errors"] == []

    assert api_error["status"] == "api_error"
    assert api_error["api_status"] == 503
    assert api_error["errors"] == [{"field": "api", "message": "OPENAI_API_KEY is not configured."}]

    assert network["status"] == "api_error"
    assert network["api_status"] is None
    assert "ECONNREFUSED" in network["errors"][0]["message"]

    for record in (success, api_error, network):
        assert set(record) <= set(IngestionLog.__table__.columns.keys())
