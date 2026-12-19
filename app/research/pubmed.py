from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import get_settings

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


@dataclass(frozen=True)
class PubMedArticle:
    pmid: str
    title: str
    authors: list[str]
    journal: str | None
    year: str | None
    url: str

    @property
    def reference(self) -> str:
        return f"PMID:{self.pmid}"


def _http_get_json(url: str, *, timeout: int = 15) -> dict[str, Any]:
    req = Request(url, headers={"User-Agent": "nutrition-research-assistant/0.1"})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed NCBI URL
        return json.loads(resp.read().decode("utf-8"))


def _base_params() -> dict[str, str]:
    settings = get_settings()
    params = {"tool": settings.ncbi_tool}
    if settings.ncbi_email:
        params["email"] = settings.ncbi_email
    if settings.ncbi_api_key:
        params["api_key"] = settings.ncbi_api_key
    return params


def search_pubmed(question: str, *, max_results: int | None = None) -> list[str]:
    settings = get_settings()
    retmax = max_results or settings.pubmed_max_results
    params = {
        **_base_params(),
        "db": "pubmed",
        "term": question,
        "retmode": "json",
        "retmax": str(retmax),
        "sort": "relevance",
    }
    url = f"{EUTILS_BASE}/esearch.fcgi?{urlencode(params)}"
    data = _http_get_json(url)
    return list((data.get("esearchresult") or {}).get("idlist") or [])


def fetch_pubmed_articles(pmids: list[str]) -> list[PubMedArticle]:
    if not pmids:
        return []
    params = {
        **_base_params(),
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "json",
    }
    url = f"{EUTILS_BASE}/esummary.fcgi?{urlencode(params)}"
    data = _http_get_json(url)
    result = data.get("result") or {}
    articles: list[PubMedArticle] = []
    for pmid in pmids:
        item = result.get(str(pmid))
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip().rstrip(".")
        if not title:
            continue
        authors = [
            a.get("name")
            for a in (item.get("authors") or [])
            if isinstance(a, dict) and a.get("name")
        ]
        pubdate = (item.get("pubdate") or "").strip()
        year = pubdate.split(" ", 1)[0] if pubdate else None
        journal = (item.get("fulljournalname") or item.get("source") or None)
        articles.append(
            PubMedArticle(
                pmid=str(pmid),
                title=title,
                authors=authors,
                journal=journal,
                year=year,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            )
        )
    return articles


def search_pubmed_articles(question: str, *, max_results: int | None = None) -> list[PubMedArticle]:
    pmids = search_pubmed(question, max_results=max_results)
    return fetch_pubmed_articles(pmids)
