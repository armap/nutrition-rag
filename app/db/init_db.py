from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.models import Base
from app.db.session import get_engine


def init_db(database_url: str | None = None, *, engine: Engine | None = None) -> None:
    """Create pgvector extension and tables for local/dev setup.

    Production should use migrations; this is a minimal bootstrap path.
    """
    engine = engine or get_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)


if __name__ == "__main__":
    init_db()
    print("Database initialized.")
