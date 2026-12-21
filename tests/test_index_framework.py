from app.ingestion import index_framework


def test_index_owner_framework_text_uses_configured_session_and_commits(monkeypatch):
    calls = {}

    class FakeSession:
        def commit(self):
            calls["committed"] = True

        def rollback(self):
            calls["rolled_back"] = True

        def close(self):
            calls["closed"] = True

    def fake_init_db(url):
        calls["init_db"] = url

    def fake_get_sessionmaker(url):
        calls["sessionmaker_url"] = url
        return lambda: FakeSession()

    def fake_index_source_document(session, document, *, chunk_size, chunk_overlap, force=False):
        calls["document_id"] = document.source_id
        calls["text"] = document.text
        calls["chunk_size"] = chunk_size
        calls["chunk_overlap"] = chunk_overlap
        return {"status": "indexed", "document_id": document.source_id, "chunks": 1}

    monkeypatch.setattr(index_framework, "init_db", fake_init_db)
    monkeypatch.setattr(index_framework, "get_sessionmaker", fake_get_sessionmaker)
    monkeypatch.setattr(index_framework, "index_source_document", fake_index_source_document)

    result = index_framework.index_owner_framework_text(
        text="Example framework text.",
        database_url="postgresql+psycopg://x:y@localhost:5432/db",
        init=True,
        chunk_size=500,
        chunk_overlap=50,
    )

    assert result["status"] == "indexed"
    assert calls["init_db"] == "postgresql+psycopg://x:y@localhost:5432/db"
    assert calls["sessionmaker_url"] == "postgresql+psycopg://x:y@localhost:5432/db"
    assert calls["text"] == "Example framework text."
    assert calls["chunk_size"] == 500
    assert calls["chunk_overlap"] == 50
    assert calls["committed"] is True
    assert calls["closed"] is True
    assert "rolled_back" not in calls
