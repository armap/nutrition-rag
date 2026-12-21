import hashlib

from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, IngestionRun, Source
from app.ingestion.chunking import chunk_document
from app.ingestion.models import SourceDocument
from app.retrieval.embeddings import get_embedding_client


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def index_source_document(
    session: Session,
    source_document: SourceDocument,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
    force: bool = False,
) -> dict:
    """Chunk and persist a framework source document.

    Replaces existing chunks for the same document. Use `force=True` to
    reindex unchanged content (e.g. to generate embeddings after enabling a
    new embedding provider).
    """
    text = source_document.text.strip()
    digest = content_hash(text)
    existing = session.get(Document, source_document.source_id)
    if existing and existing.content_hash == digest and existing.status == "active" and not force:
        run = IngestionRun(source_id=source_document.source_id, status="skipped")
        run.detail = {"reason": "unchanged", "content_hash": digest}
        session.add(run)
        return {"status": "skipped", "document_id": source_document.source_id, "chunks": 0}

    source = session.get(Source, source_document.source_id)
    if source is None:
        source = Source(
            id=source_document.source_id,
            kind="framework",
            title=source_document.title,
            url=source_document.url,
            external_id=source_document.source_id,
        )
        session.add(source)
        session.flush()
    else:
        source.title = source_document.title
        source.url = source_document.url
        source.kind = "framework"

    run = IngestionRun(source_id=source_document.source_id, status="running")
    session.add(run)
    session.flush()

    if existing is None:
        document = Document(
            id=source_document.source_id,
            source_id=source_document.source_id,
            title=source_document.title,
            content_hash=digest,
            revision=source_document.revision,
            status="active",
            metadata_json={"url": source_document.url},
        )
        session.add(document)
    else:
        document = existing
        document.title = source_document.title
        document.content_hash = digest
        document.revision = source_document.revision
        document.status = "active"
        document.metadata_json = {"url": source_document.url}
        session.query(Chunk).filter(Chunk.document_id == document.id).delete()

    chunks = chunk_document(
        source_document, chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    embedder = get_embedding_client()
    vectors = embedder.embed_texts([c.text for c in chunks]) if embedder and chunks else [None] * len(chunks)
    for chunk, vector in zip(chunks, vectors):
        session.add(
            Chunk(
                document_id=document.id,
                source_id=source.id,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                embedding=vector,
                metadata_json=chunk.citation,
            )
        )

    run.status = "success"
    run.detail = {
        "content_hash": digest,
        "chunk_count": len(chunks),
        "document_id": document.id,
    }
    return {"status": "indexed", "document_id": document.id, "chunks": len(chunks)}
