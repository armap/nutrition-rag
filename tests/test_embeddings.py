from app.core.config import get_settings
from app.retrieval.embeddings import HashEmbeddingClient, get_embedding_client


def test_hash_embedding_client_is_deterministic():
    client = HashEmbeddingClient(dim=8)
    a = client.embed_query("protein and collagen")
    b = client.embed_query("protein and collagen")
    assert a == b
    assert len(a) == 8


def test_unknown_embedding_provider_returns_none(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "unknown")
    get_settings.cache_clear()
    try:
        assert get_embedding_client() is None
    finally:
        get_settings.cache_clear()


def test_hash_embedding_provider_is_wired(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    get_settings.cache_clear()
    try:
        client = get_embedding_client()
        assert isinstance(client, HashEmbeddingClient)
        assert client.dim == 8
    finally:
        get_settings.cache_clear()
