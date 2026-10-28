"""Enable pgvector and create the starter schema."""

from sqlalchemy import text

from app.database import Base, get_engine
from app.models import db_models  # noqa: F401 - imports models into Base.metadata


def main() -> None:
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    print("Database schema is ready.")


if __name__ == "__main__":
    main()
