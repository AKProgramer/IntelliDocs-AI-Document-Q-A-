# RAG Knowledge Base Assistant

A practical reference project for a **retrieval-augmented generation (RAG)** assistant over your own documents. It ingests text, splits it into overlapping chunks, stores embeddings in PostgreSQL with `pgvector`, ranks passages using vector similarity plus PostgreSQL full-text search, and generates answers grounded in retrieved passages with source IDs such as `[S1]`.

> **Scope:** this is an engineering starter for local development. Live ingestion and question answering use the OpenAI API. The test suite does not need an API key or a running database. This is not a production-secured service as shipped.

## Features

- Document ingestion API with chunking, overlap, metadata, and embedding generation.
- PostgreSQL + `pgvector` storage for document chunks and embeddings.
- Hybrid retrieval: cosine similarity blended with PostgreSQL full-text ranking.
- Grounded answer generation with source references and source metadata in the response.
- Defensive prompt construction: retrieved document text is treated as untrusted data, not instructions.
- Document listing, lookup, and deletion endpoints.
- Pydantic request validation, Docker Compose, tests, and GitHub Actions CI.

## Architecture

```text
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
3. Start the API and database: `docker compose up --build`
4. Open [http://localhost:8000/docs](http://localhost:8000/docs).

The API waits for PostgreSQL health, enables the `vector` extension, creates the schema, and then starts FastAPI. PostgreSQL data persists in a Docker volume.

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

The tests cover chunk boundaries and overlap, request validation, prompt construction, and the health endpoint. They don't call OpenAI or need PostgreSQL.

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
  models/db_models.py     # PostgreSQL schema
  services/chunking.py    # Overlapping text chunks
  services/ai_provider.py # Embeddings and answer generation
  services/prompts.py     # Grounded-answer prompts
  services/retrieval.py   # Hybrid retrieval and citation mapping
tests/
.github/workflows/ci.yml
```

## License

MIT. See [LICENSE](LICENSE).
