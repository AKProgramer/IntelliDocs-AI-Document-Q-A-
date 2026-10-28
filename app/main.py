from fastapi import FastAPI

from app.api.routes import router
from app.config import settings

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Ingest documents, retrieve relevant passages with hybrid search, "
        "and answer questions with grounded source citations."
    ),
)
app.include_router(router)


@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": settings.app_name, "status": "ok", "docs": "/docs", "health": "/health"}
