import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document


def _terms(question: str) -> list[str]:
    return [t for t in re.findall(r"[a-zA-Z0-9']+", question.lower()) if len(t) > 2]


def retrieve_framework_chunks(session: Session, question: str, *, limit: int = 3) -> list[Chunk]:
    """Simple DB-backed retrieval fallback (no embeddings required).

    Scores chunks by keyword overlap. This is a temporary, testable baseline
    until embedding search is wired.
    """
    chunks = list(session.scalars(select(Chunk).join(Document, Chunk.document_id == Document.id)))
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
