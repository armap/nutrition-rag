import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document
from app.retrieval.embeddings import get_embedding_client


def _terms(question: str) -> list[str]:
    return [t for t in re.findall(r"[a-zA-Z0-9']+", question.lower()) if len(t) > 2]


def _keyword_retrieve(chunks: list[Chunk], question: str, *, limit: int) -> list[Chunk]:
    terms = _terms(question)
    if not terms:
        return []
    scored: list[tuple[int, int, Chunk]] = []
    for chunk in chunks:
        haystack = chunk.text.lower()
        score = sum(haystack.count(term) for term in terms)
        if score > 0:
            scored.append((score, -chunk.chunk_index, chunk))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [chunk for _, _, chunk in scored[:limit]]


def _all_indexed_chunks(session: Session) -> list[Chunk]:
    return list(session.scalars(select(Chunk).join(Document, Chunk.document_id == Document.id)))


def _vector_retrieve(session: Session, question: str, *, limit: int | None) -> list[Chunk] | None:
    embedder = get_embedding_client()
    if embedder is None:
        return None
    q = embedder.embed_query(question)
    # pgvector cosine distance; requires embeddings present.
    stmt = (
        select(Chunk)
        .join(Document, Chunk.document_id == Document.id)
        .where(Chunk.embedding.is_not(None))
        .order_by(Chunk.embedding.cosine_distance(q))
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(session.scalars(stmt))


def _keyword_rank_all(chunks: list[Chunk], question: str) -> list[Chunk]:
    """Rank every chunk by keyword relevance, preserving unmatched chunks too."""
    terms = _terms(question)
    if not terms:
        return list(chunks)
    scored: list[tuple[int, int, Chunk]] = []
    for chunk in chunks:
        haystack = chunk.text.lower()
        score = sum(haystack.count(term) for term in terms)
        scored.append((score, -chunk.chunk_index, chunk))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [chunk for _, _, chunk in scored]


def retrieve_framework_chunks(session: Session, question: str, *, limit: int = 3) -> list[Chunk]:
    """Retrieve framework chunks.

    Uses pgvector similarity when an embedding provider is configured and
    embeddings exist; falls back to keyword overlap for local/no-embedding use.
    """
    try:
        vector = _vector_retrieve(session, question, limit=limit)
    except Exception:
        vector = None
    if vector:
        return vector

    return _keyword_retrieve(_all_indexed_chunks(session), question, limit=limit)


def retrieve_all_framework_chunks(session: Session, question: str) -> list[Chunk]:
    """Retrieve ALL indexed framework chunks, ranked by relevance and never truncated.

    Uses pgvector cosine similarity when available (appending any chunks without
    embeddings), otherwise ranks every chunk by keyword overlap while keeping
    unmatched chunks. Used by the public chat so no part of the owner framework
    is omitted from the answer.
    """
    chunks = _all_indexed_chunks(session)
    try:
        ranked = _vector_retrieve(session, question, limit=None)
    except Exception:
        ranked = None
    if ranked:
        seen = {chunk.id for chunk in ranked}
        return ranked + [chunk for chunk in chunks if chunk.id not in seen]
    return _keyword_rank_all(chunks, question)
