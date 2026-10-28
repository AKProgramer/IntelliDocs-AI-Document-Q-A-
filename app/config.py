from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "RAG Knowledge Base Assistant"
    database_url: str = "postgresql+psycopg://rag:rag@localhost:5432/ragdb"
    openai_api_key: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    openai_chat_model: str = "gpt-4o-mini"
    chunk_size: int = 1200
    chunk_overlap: int = 180
    default_top_k: int = 5
    max_top_k: int = 10
    vector_dimensions: int = 1536


settings = Settings()
