import argparse
import json
from pathlib import Path

from app.db.init_db import init_db
from app.db.session import get_sessionmaker
from app.ingestion.google_doc import load_owner_framework_document
from app.ingestion.indexer import index_source_document


def index_owner_framework_text(
    *,
    text: str | None = None,
    from_google: bool = False,
    database_url: str | None = None,
    init: bool = False,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
    force: bool = False,
) -> dict:
    """Index owner framework content into Postgres/pgvector.

    Provide `text` for local/manual indexing, or set `from_google=True` to
    fetch the configured Google Doc using service-account credentials.
    """
    if from_google:
        document = load_owner_framework_document()
    else:
        if text is None:
            raise ValueError("text is required when from_google is False")
        document = load_owner_framework_document(text=text)

    if init:
        init_db(database_url)

    session = get_sessionmaker(database_url)()
    try:
        result = index_source_document(
            session,
            document,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            force=force,
        )
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index owner framework content into the database.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", help="Framework text to index")
    source.add_argument("--text-file", type=Path, help="Path to a UTF-8 text file to index")
    source.add_argument(
        "--from-google",
        action="store_true",
        help="Fetch the configured owner Google Doc (requires GOOGLE_APPLICATION_CREDENTIALS)",
    )
    parser.add_argument("--database-url", help="Override DATABASE_URL")
    parser.add_argument("--init", action="store_true", help="Create extension/tables before indexing")
    parser.add_argument("--chunk-size", type=int, default=800)
    parser.add_argument("--chunk-overlap", type=int, default=120)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reindex even when content is unchanged (e.g. to regenerate embeddings)",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.from_google:
        result = index_owner_framework_text(
            from_google=True,
            database_url=args.database_url,
            init=args.init,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
            force=args.force,
        )
    else:
        text = args.text_file.read_text(encoding="utf-8") if args.text_file else args.text
        result = index_owner_framework_text(
            text=text,
            database_url=args.database_url,
            init=args.init,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
            force=args.force,
        )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
