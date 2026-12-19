import hashlib

from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, IngestionRun, Source
from app.ingestion.chunking import chunk_document
from app.ingestion.models import SourceDocument


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def index_source_document(
    session: Session,
    source_document: SourceDocument,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> dict:
    """Chunk and persist a framework source document.

    Replaces existing chunks for the same document. Embeddings are left null
    until an embedding model is configured.
    """
    run = IngestionRun(source_id=source_document.source_id, status="running")
    session.add(run)
    session.flush()

    text = source_document.text.strip()
    digest = content_hash(text)
    existing = session.get(Document, source_document.source_id)
    if existing and existing.content_hash == digest and existing.status == "active":
        run.status = "skipped"
        run.detail = {"reason": "unchanged", "content_hash": digest}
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
    else:
        source.title = source_document.title
        source.url = source_document.url
        source.kind = "framework"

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
    for chunk in chunks:
        session.add(
            Chunk(
                document_id=document.id,
                source_id=source.id,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                embedding=None,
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
