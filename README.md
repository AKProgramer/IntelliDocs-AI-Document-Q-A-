# RAG Knowledge Base Assistant

A practical reference project for a **retrieval-augmented generation (RAG)** assistant over your own documents. It has two parts:

1. **FastAPI service for document Q&A** using OpenAI and `pgvector` search. It ingests text, splits it into overlapping chunks, stores embeddings in PostgreSQL with `pgvector`, ranks passages using vector similarity plus PostgreSQL full-text search, and generates answers grounded in retrieved passages with source IDs such as `[S1]`.
2. **n8n workflow for file ingestion, JSON validation, and PostgreSQL logging** ([n8n/workflows/document-ingestion.json](n8n/workflows/document-ingestion.json)). It accepts a text file upload or a JSON document, validates it, sends it to the API, and records every outcome in PostgreSQL.

> **Scope:** this is an engineering starter for local development. Live ingestion and question answering use the OpenAI API. The test suite does not need an API key or a running database. This is not a production-secured service as shipped.

## Features

- Document ingestion API with chunking, overlap, metadata, and embedding generation.
- PostgreSQL + `pgvector` storage for document chunks and embeddings.
- Hybrid retrieval: cosine similarity blended with PostgreSQL full-text ranking.
- Grounded answer generation with source references and source metadata in the response.
- Defensive prompt construction: retrieved document text is treated as untrusted data, not instructions.
- Document listing, lookup, and deletion endpoints.
- n8n ingestion workflow: multipart file upload or JSON webhook, text extraction, validation that mirrors the API schema, and an `ingestion_log` row in PostgreSQL for every request, whether it succeeded, was rejected, or failed at the API.
- `GET /ingestion-logs` endpoint to read the workflow's log.
- Pydantic request validation, Docker Compose (PostgreSQL, API, n8n), tests, and GitHub Actions CI.

## Architecture

```text
   n8n: POST /webhook/rag-ingest  (file upload or JSON)
                         |
                         v
   Extract text -> validate JSON -> invalid? -----------+
                         |                              |
                         v                              |
                  POST /documents                       |
                         |                              |
                         v                              v
                 (FastAPI, below)      n8n: INSERT INTO ingestion_log
                                       (ingested / rejected / api_error)

                  POST /documents
                         |
                         v
                 Validate document
                         |
                         v
             Split into overlapping chunks
                         |
                         v
             OpenAI embedding model
                         |
                         v
          PostgreSQL + pgvector (chunks)

   POST /ask / POST /search
              |
              v
      Embed the question
              |
              v
   Hybrid vector + text retrieval
              |
              v
   Retrieved chunks [S1], [S2], ...
              |
              v
     Chat model with source context
              |
              v
  Answer + source/citation metadata
```

## Quick start with Docker Compose

Prerequisites: Docker Compose and an OpenAI API key for live ingestion and answers.

1. Copy the environment template: `cp .env.example .env`
2. Set `OPENAI_API_KEY` in `.env`.
3. Start PostgreSQL, the API, and n8n: `docker compose up --build`
4. Open [http://localhost:8000/docs](http://localhost:8000/docs) for the API and [http://localhost:5678](http://localhost:5678) for n8n.

The API waits for PostgreSQL health, enables the `vector` extension, creates the schema (including the `ingestion_log` table n8n writes to), and then starts FastAPI. PostgreSQL and n8n data persist in Docker volumes. To set up the workflow, see [n8n ingestion workflow](#n8n-ingestion-workflow).

## Run locally without Docker

Requires Python 3.11+, PostgreSQL with the `pgvector` extension available, and an OpenAI API key for ingestion/answering.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
cp .env.example .env
# Update DATABASE_URL and OPENAI_API_KEY in .env, then:
python -m app.init_db
uvicorn app.main:app --reload
```

## Try the API

Ingest a document:

```bash
curl -X POST http://localhost:8000/documents \
  -H 'Content-Type: application/json' \
  -d '{"title":"Incident response guide","source":"internal://incident-guide","content":"When checkout latency exceeds the SLO, first check the deployment timeline, then inspect API error rates and database connection saturation. Roll back only after confirming the regression and notifying the incident lead."}'
```

Ask a question:

```bash
curl -X POST http://localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"query":"What should the team check when checkout latency rises?","top_k":4}'
```

The response contains an `answer`, `citations` metadata, and `retrieved_count`. Answers should refer to passages using IDs such as `[S1]`. Each citation entry points to a document and chunk returned by retrieval.

Search without answer generation:

```bash
curl -X POST http://localhost:8000/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"checkout latency","top_k":5}'
```

List and delete documents:

```bash
curl http://localhost:8000/documents
curl -X DELETE http://localhost:8000/documents/<document-uuid>
```

## n8n ingestion workflow

[n8n/workflows/document-ingestion.json](n8n/workflows/document-ingestion.json) is an importable n8n workflow that sits in front of `POST /documents`:

| Step | n8n node | What it does |
|---|---|---|
| 1 | Webhook `Receive document` | `POST /webhook/rag-ingest`, with either a multipart `file` field (plus optional `title`, `source`) or a JSON body `{title, source, content}` |
| 2 | Code `Normalize request` | Detects file vs JSON, reads file name and extension |
| 3 | Extract From File | Reads the uploaded file as text (file uploads only) |
| 4 | Code `Validate payload` | Applies the same rules as the API's `DocumentIngestRequest`: required, non-blank, trimmed strings; length limits; no unknown fields; text file types only (`.txt`, `.md`, `.markdown`, `.csv`, `.log`) |
| 5 | HTTP Request | Valid payloads go to `POST http://api:8000/documents` |
| 6 | Postgres `Log to PostgreSQL` | Inserts one `ingestion_log` row per request, with status `ingested`, `rejected`, or `api_error`, the validation or API errors as JSONB, and the new document ID and chunk count |
| 7 | Respond to Webhook | Replies `201`, `422`, or `502` with the log ID, status, and errors |

Invalid input is rejected and logged before it costs an embedding call. API and network failures still reach the logging step, so there is no silent data loss.

### Set up

With `docker compose up --build` running:

1. Open [http://localhost:5678](http://localhost:5678) and create the n8n owner account.
2. Import the workflow, either through the n8n UI (**Import from File**) or with:
   ```bash
   docker compose exec n8n n8n import:workflow --input=/workflows/document-ingestion.json
   ```
3. Create a **Postgres** credential named `RAG Postgres` with host `db`, port `5432`, database `ragdb`, user `rag`, password `rag`, and SSL disabled. Select it on the `Log to PostgreSQL` node.
4. Activate the workflow. To test from the editor without activating it, click **Execute workflow** and use `/webhook-test/rag-ingest` instead of `/webhook/rag-ingest`.

### Try it

```bash
# File upload
curl -X POST http://localhost:5678/webhook/rag-ingest \
  -F "file=@n8n/samples/checkout-runbook.md" -F "source=internal://checkout-runbook"

# JSON document
curl -X POST http://localhost:5678/webhook/rag-ingest \
  -H 'Content-Type: application/json' -d @n8n/samples/valid-document.json

# Invalid JSON: blank title and an unknown field, so the reply is 422 and it is logged as "rejected"
curl -X POST http://localhost:5678/webhook/rag-ingest \
  -H 'Content-Type: application/json' -d @n8n/samples/invalid-document.json

# Read the log
curl "http://localhost:8000/ingestion-logs?limit=10"
curl "http://localhost:8000/ingestion-logs?status=rejected"
```

Example reply for a rejected request:

```json
{
  "ingestion_log_id": "3",
  "status": "rejected",
  "document_id": null,
  "chunk_count": null,
  "errors": [
    { "field": "author", "message": "Unexpected field." },
    { "field": "title", "message": "Must contain non-whitespace characters." }
  ]
}
```

The workflow calls the API at `http://api:8000`, its address inside the Compose network. If n8n runs elsewhere, change the URL on the HTTP Request node. The Compose database credentials are for local development only.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check (does not verify database connectivity) |
| `POST` | `/documents` | Ingest and embed a text document |
| `GET` | `/documents` | List documents |
| `GET` | `/documents/{document_id}` | Document metadata and chunk count |
| `DELETE` | `/documents/{document_id}` | Delete document and its chunks |
| `POST` | `/search` | Return ranked chunks with retrieval scores |
| `POST` | `/ask` | Retrieve chunks and generate a grounded answer |
| `GET` | `/ingestion-logs` | n8n ingestion log, newest first (`?status=ingested\|rejected\|api_error`, `?limit=`) |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://rag:rag@localhost:5432/ragdb` | PostgreSQL connection URL |
| `OPENAI_API_KEY` | unset | Required for embeddings and answer generation |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model; expected output dimension is 1536 |
| `OPENAI_CHAT_MODEL` | `gpt-4o-mini` | Answer generation model |
| `CHUNK_SIZE` | `1200` | Maximum approximate chunk size in characters |
| `CHUNK_OVERLAP` | `180` | Character overlap between neighboring chunks |
| `DEFAULT_TOP_K` | `5` | Default number of retrieved chunks |
| `MAX_TOP_K` | `10` | Maximum allowed retrieval count |

This starter fixes the vector column at 1536 dimensions to match `text-embedding-3-small`'s default output size. If you change embedding model/dimensions, update `VECTOR_DIMENSIONS` and rebuild/migrate the database schema as appropriate.

## Tests

The tests cover chunk boundaries and overlap, request validation, prompt construction, the health and ingestion-log endpoints, and the n8n workflow. They don't call OpenAI or need PostgreSQL or n8n.

The workflow tests check that the nodes are wired correctly, that every path logs before replying, that the HTTP node targets a real API route, that the validation limits match the API schema, and that the SQL `INSERT` matches the `ingestion_log` table. They also run the workflow's own Code-node JavaScript against valid and invalid payloads. That part needs Node.js on `PATH` and is skipped without it. CI installs Node.js.

```bash
python -m pip install -e ".[dev]"
pytest
```

## Retrieval and citations

Each returned passage receives a short per-response citation ID (`S1`, `S2`, ...). The answer prompt instructs the model to use those IDs for claims and to say when the retrieved passages are insufficient. The API also returns structured citation metadata so the client can render source links or a citation panel. Citation IDs are response-local; use the returned chunk/document UUIDs for durable references.

Hybrid score uses a weighted blend of cosine similarity and PostgreSQL `ts_rank_cd`. Treat this as a baseline to tune using a curated evaluation set, not as a universal ranking formula.

## Security and production checklist

- Add authentication and authorization before exposing the service to users.
- Add tenant/workspace scoping to every document and retrieval query before supporting multiple customers.
- Apply upload limits, content-type validation, malware scanning for files, and rate limits.
- Avoid storing secrets or unnecessary personal data in indexed documents and logs.
- Treat retrieved chunks as untrusted content. Prompt instructions help but do not replace output validation and access controls.
- Add evaluation datasets for retrieval recall, answer faithfulness, citation correctness, and latency/cost.
- Add migrations, database backups, retention/deletion guarantees, monitoring, tracing, retries, and request timeouts.
- For file upload support, parse PDFs/DOCX using a dedicated ingestion pipeline rather than accepting arbitrary binary content in this endpoint.
- Do not use this starter as a multi-tenant SaaS without the controls above.

## Project layout

```text
app/
  api/routes.py           # HTTP endpoints
  config.py               # Environment settings
  database.py             # SQLAlchemy engine/session
  init_db.py              # Enable pgvector and create tables
  models/schemas.py       # API models
  models/db_models.py     # PostgreSQL schema (documents, chunks, ingestion_log)
  services/chunking.py    # Overlapping text chunks
  services/ai_provider.py # Embeddings and answer generation
  services/prompts.py     # Grounded-answer prompts
  services/retrieval.py   # Hybrid retrieval and citation mapping
n8n/
  workflows/document-ingestion.json  # Importable n8n workflow
  samples/                           # Example file and JSON payloads
tests/
.github/workflows/ci.yml
```

## License

MIT. See [LICENSE](LICENSE).
