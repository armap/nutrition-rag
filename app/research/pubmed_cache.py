from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ResearchCache
from app.research.pubmed import PubMedArticle


def _key(query: str, max_results: int) -> str:
    normalized = " ".join(query.lower().split())
    return hashlib.sha256(f"pubmed|{normalized}|{max_results}".encode("utf-8")).hexdigest()


def get_cached_articles(session: Session, query: str, max_results: int, *, ttl_hours: int = 24) -> list[PubMedArticle] | None:
    cache = session.get(ResearchCache, _key(query, max_results))
    if cache is None:
        return None
    age = datetime.now(timezone.utc) - cache.updated_at.replace(tzinfo=timezone.utc) if cache.updated_at else timedelta.max
    if age > timedelta(hours=ttl_hours):
        return None
    data = json.loads(cache.payload_json or "[]")
    return [
        PubMedArticle(
            pmid=item["pmid"],
            title=item["title"],
            authors=item.get("authors", []),
            journal=item.get("journal"),
            year=item.get("year"),
            url=item["url"],
        )
        for item in data
    ]


def set_cached_articles(session: Session, query: str, max_results: int, articles: list[PubMedArticle]) -> None:
    payload = [
        {
            "pmid": a.pmid,
            "title": a.title,
            "authors": a.authors,
            "journal": a.journal,
            "year": a.year,
            "url": a.url,
        }
        for a in articles
    ]
    key = _key(query, max_results)
    cache = session.get(ResearchCache, key)
    if cache is None:
        cache = ResearchCache(
            id=key,
            kind="pubmed_search",
            query=query,
            payload_json=json.dumps(payload),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(cache)
    else:
        cache.query = query
        cache.payload_json = json.dumps(payload)
        cache.updated_at = datetime.now(timezone.utc)
