from app.db.models import Chunk
from app.retrieval.service import retrieve_all_framework_chunks, retrieve_framework_chunks


class FakeSession:
    def __init__(self, chunks):
        self._chunks = chunks

    def scalars(self, _query):
        return self._chunks


def test_retrieve_framework_chunks_returns_keyword_matches():
    chunks = [
        Chunk(
            document_id="doc",
            source_id="google-doc:1",
            chunk_index=0,
            text="Protein supports muscle repair.",
            metadata_json={"reference": "google-doc:1#chunk-0"},
        ),
        Chunk(
            document_id="doc",
            source_id="google-doc:1",
            chunk_index=1,
            text="Fiber supports gut health.",
            metadata_json={"reference": "google-doc:1#chunk-1"},
        ),
    ]

    result = retrieve_framework_chunks(FakeSession(chunks), "How much protein?")

    assert [c.chunk_index for c in result] == [0]


def test_retrieve_framework_chunks_returns_empty_for_no_match():
    chunks = [
        Chunk(
            document_id="doc",
            source_id="google-doc:1",
            chunk_index=0,
            text="Fiber supports gut health.",
            metadata_json={},
        )
    ]

    assert retrieve_framework_chunks(FakeSession(chunks), "protein") == []


def _chunk(index: int, text: str) -> Chunk:
    return Chunk(
        id=f"chunk-{index}",
        document_id="doc",
        source_id="google-doc:1",
        chunk_index=index,
        text=text,
        metadata_json={"reference": f"google-doc:1#chunk-{index}"},
    )


def test_retrieve_all_framework_chunks_preserves_every_chunk_in_relevance_order():
    chunks = [
        _chunk(0, "Overview of nutrition."),
        _chunk(1, "Fiber supports gut health."),
        _chunk(2, "The best diet to avoid overweight emphasizes whole foods."),
        _chunk(3, "Protein supports muscle repair and diet planning."),
    ]

    result = retrieve_all_framework_chunks(FakeSession(chunks), "best diet to avoid overweight")

    assert len(result) == 4
    assert {c.chunk_index for c in result} == {0, 1, 2, 3}
    assert result[0].chunk_index == 2
    assert [c.chunk_index for c in result[2:]] == [0, 1]


def test_retrieve_all_framework_chunks_appends_chunks_without_embeddings(monkeypatch):
    chunks = [_chunk(0, "Diet guidance A."), _chunk(1, "Diet guidance B.")]

    class FakeEmbedder:
        def embed_query(self, _query):
            return [0.1, 0.2]

    class RankedSession(FakeSession):
        def scalars(self, stmt):
            # Vector query has an embedding IS NOT NULL filter and returns only
            # embedded chunks in distance order; the plain select returns all.
            if getattr(stmt, "_where_criteria", ()):
                return [chunks[1]]
            return chunks

    from app.retrieval import service

    monkeypatch.setattr(service, "get_embedding_client", lambda: FakeEmbedder())

    result = retrieve_all_framework_chunks(RankedSession(chunks), "diet")

    assert [c.chunk_index for c in result] == [1, 0]
