from app.ingestion.chunking import chunk_document
from app.ingestion.google_doc import load_owner_framework_document
from app.ingestion.models import SourceDocument


def test_chunk_document_preserves_citation_metadata():
    doc = SourceDocument(
        source_id="google-doc:test",
        title="Nutrition Framework",
        text="Protein supports muscle repair.\n\nFiber supports gut health.",
        url="https://docs.google.com/document/d/test/edit",
        revision="rev-1",
    )

    chunks = chunk_document(doc, chunk_size=35, chunk_overlap=0)

    assert len(chunks) == 2
    assert chunks[0].text == "Protein supports muscle repair."
    assert chunks[1].text == "Fiber supports gut health."
    assert chunks[0].source_id == "google-doc:test"
    assert chunks[0].title == "Nutrition Framework"
    assert chunks[0].url == "https://docs.google.com/document/d/test/edit"
    assert chunks[0].revision == "rev-1"
    assert chunks[0].citation["reference"] == "google-doc:test#chunk-0"
    assert chunks[1].citation["reference"] == "google-doc:test#chunk-1"


def test_chunk_document_empty_text_returns_no_chunks():
    doc = SourceDocument(
        source_id="google-doc:empty",
        title="Empty",
        text="   \n\n  ",
    )

    assert chunk_document(doc) == []


def test_load_owner_framework_document_uses_configured_doc():
    doc = load_owner_framework_document(text="Example framework text.")

    assert doc.source_id.startswith("google-doc:")
    assert doc.url is not None
    assert "1sPBA09uHb5DSf7F4Up-R9COwRV6i4sOqlC0WhaSWasA" in doc.url
    assert doc.text == "Example framework text."
