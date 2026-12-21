from datetime import datetime, timedelta, timezone

from app.research.pubmed import PubMedArticle
from app.research.pubmed_cache import get_cached_articles, set_cached_articles


class FakeSession:
    def __init__(self):
        self.objects = {}
        self.added = []

    def get(self, model, pk):
        return self.objects.get((model, pk))

    def add(self, obj):
        self.added.append(obj)
        self.objects[(obj.__class__, obj.id)] = obj


def test_pubmed_cache_round_trip():
    session = FakeSession()
    articles = [
        PubMedArticle(
            pmid="123",
            title="Fiber study",
            authors=["Smith A"],
            journal="Nutrition",
            year="2024",
            url="https://pubmed.ncbi.nlm.nih.gov/123/",
        )
    ]
    set_cached_articles(session, "fiber", 3, articles)
    found = get_cached_articles(session, "fiber", 3)
    assert found is not None
    assert found[0].pmid == "123"
    assert found[0].title == "Fiber study"


def test_pubmed_cache_expires(monkeypatch):
    session = FakeSession()
    articles = [
        PubMedArticle(
            pmid="1", title="A", authors=[], journal=None, year=None,
            url="https://pubmed.ncbi.nlm.nih.gov/1/",
        )
    ]
    set_cached_articles(session, "query", 3, articles)
    cache = next(o for o in session.added if o.__class__.__name__ == "ResearchCache")
    cache.updated_at = datetime.now(timezone.utc) - timedelta(hours=48)
    assert get_cached_articles(session, "query", 3) is None
