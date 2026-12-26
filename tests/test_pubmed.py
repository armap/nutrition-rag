from app.research.pubmed import PubMedArticle, fetch_pubmed_articles, search_pubmed


def test_search_pubmed_parses_idlist(monkeypatch):
    captured = {}

    def fake_get_json(url, *, timeout=15):
        captured["url"] = url
        return {"esearchresult": {"idlist": ["123", "456"]}}

    monkeypatch.setattr("app.research.pubmed._http_get_json", fake_get_json)
    monkeypatch.setenv("PUBMED_MAX_RESULTS", "2")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        ids = search_pubmed("fiber gut health")
    finally:
        get_settings.cache_clear()

    assert ids == ["123", "456"]
    assert "esearch.fcgi" in captured["url"]
    assert "retmax=2" in captured["url"]


def test_fetch_pubmed_articles_maps_metadata(monkeypatch):
    def fake_get_json(url, *, timeout=15):
        assert "esummary.fcgi" in url
        return {
            "result": {
                "123": {
                    "title": "Dietary fiber and health.",
                    "authors": [{"name": "Smith A"}, {"name": "Jones B"}],
                    "fulljournalname": "Nutrition Journal",
                    "pubdate": "2024 Mar",
                }
            }
        }

    monkeypatch.setattr("app.research.pubmed._http_get_json", fake_get_json)

    articles = fetch_pubmed_articles(["123"])

    assert articles == [
        PubMedArticle(
            pmid="123",
            title="Dietary fiber and health",
            authors=["Smith A", "Jones B"],
            journal="Nutrition Journal",
            year="2024",
            url="https://pubmed.ncbi.nlm.nih.gov/123/",
        )
    ]
    assert articles[0].reference == "PMID:123"
