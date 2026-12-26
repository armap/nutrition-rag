from app.db.models import Chunk, Document, IngestionRun, Source
from app.ingestion.indexer import content_hash, index_source_document
from app.ingestion.models import SourceDocument


class FakeQuery:
    def __init__(self, session, model):
        self.session = session
        self.model = model
        self.filters = []

    def filter(self, *args):
        self.filters.extend(args)
        return self

    def delete(self):
        self.session.deleted.append((self.model, self.filters))
        return 1


class FakeSession:
    def __init__(self, objects=None):
        self.objects = objects or {}
        self.added = []
        self.deleted = []
        self.flushed = False

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        self.flushed = True

    def get(self, model, pk):
        return self.objects.get((model, pk))

    def query(self, model):
        return FakeQuery(self, model)


def test_content_hash_is_stable():
    assert content_hash("hello") == content_hash("hello")
    assert content_hash("hello") != content_hash("hello ")


def test_index_source_document_persists_source_document_chunks_and_run():
    session = FakeSession()
    doc = SourceDocument(
        source_id="google-doc:1",
        title="Framework",
        text="Protein supports muscle repair.\n\nFiber supports gut health.",
        url="https://docs.google.com/document/d/1/edit",
        revision="rev-1",
    )

    result = index_source_document(session, doc, chunk_size=35, chunk_overlap=0)

    assert result["status"] == "indexed"
    assert result["chunks"] == 2
    assert session.flushed is True

    sources = [o for o in session.added if isinstance(o, Source)]
    documents = [o for o in session.added if isinstance(o, Document)]
    chunks = [o for o in session.added if isinstance(o, Chunk)]
    runs = [o for o in session.added if isinstance(o, IngestionRun)]

    assert len(sources) == 1
    assert sources[0].kind == "framework"
    assert len(documents) == 1
    assert documents[0].content_hash == content_hash(doc.text)
    assert len(chunks) == 2
    assert {c.chunk_index for c in chunks} == {0, 1}
    assert all(c.embedding is None for c in chunks)
    assert all(c.metadata_json["kind"] == "framework" for c in chunks)
    assert len(runs) == 1
    assert runs[0].status == "success"
    assert runs[0].detail["chunk_count"] == 2
    # source must be flushed before ingestion run (FK constraint)
    assert session.added.index(sources[0]) < session.added.index(runs[0])


def test_index_source_document_skips_unchanged_document():
    doc = SourceDocument(
        source_id="google-doc:1",
        title="Framework",
        text="Same text.",
        url="https://docs.google.com/document/d/1/edit",
        revision="rev-1",
    )
    existing = Document(
        id=doc.source_id,
        source_id=doc.source_id,
        title=doc.title,
        content_hash=content_hash(doc.text),
        revision="rev-1",
        status="active",
    )
    session = FakeSession(objects={(Document, doc.source_id): existing})

    result = index_source_document(session, doc)

    assert result == {"status": "skipped", "document_id": "google-doc:1", "chunks": 0}
    runs = [o for o in session.added if isinstance(o, IngestionRun)]
    assert len(runs) == 1
    assert runs[0].status == "skipped"
    # no source/document/chunks added
    assert not [o for o in session.added if isinstance(o, (Source, Document, Chunk))]


def test_index_source_document_force_reindexes_unchanged_document():
    doc = SourceDocument(
        source_id="google-doc:1",
        title="Framework",
        text="Same text.",
        url="https://docs.google.com/document/d/1/edit",
        revision="rev-1",
    )
    existing = Document(
        id=doc.source_id,
        source_id=doc.source_id,
        title=doc.title,
        content_hash=content_hash(doc.text),
        revision="rev-1",
        status="active",
    )
    session = FakeSession(objects={(Document, doc.source_id): existing})

    result = index_source_document(session, doc, force=True)

    assert result["status"] == "indexed"
    assert [o for o in session.added if isinstance(o, Chunk)]
    runs = [o for o in session.added if isinstance(o, IngestionRun)]
    assert len(runs) == 1 and runs[0].status == "success"
