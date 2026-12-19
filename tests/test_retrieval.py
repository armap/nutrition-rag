from app.db.models import Chunk
from app.retrieval.service import retrieve_framework_chunks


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
