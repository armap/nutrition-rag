import pytest

from app.ingestion.google_doc import extract_google_doc_text, load_owner_framework_document


def test_extract_google_doc_text_flattens_paragraphs_and_tables():
    doc = {
        "title": "Nutrition",
        "body": {
            "content": [
                {
                    "paragraph": {
                        "elements": [
                            {"textRun": {"content": "Protein supports muscle repair.\n"}},
                        ]
                    }
                },
                {
                    "paragraph": {
                        "elements": [
                            {"textRun": {"content": "Fiber supports gut health.\n"}},
                        ]
                    }
                },
                {
                    "table": {
                        "tableRows": [
                            {
                                "tableCells": [
                                    {"content": [{"paragraph": {"elements": [{"textRun": {"content": "A\n"}}]}}]},
                                    {"content": [{"paragraph": {"elements": [{"textRun": {"content": "B\n"}}]}}]},
                                ]
                            }
                        ]
                    }
                },
            ]
        },
    }

    text = extract_google_doc_text(doc)

    assert "Protein supports muscle repair." in text
    assert "Fiber supports gut health." in text
    assert "A" in text
    assert "B" in text


def test_load_owner_framework_document_uses_explicit_text(monkeypatch):
    monkeypatch.setenv("GOOGLE_DOC_ID", "doc-123")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        doc = load_owner_framework_document(text="Example framework text.")
    finally:
        get_settings.cache_clear()

    assert doc.source_id == "google-doc:doc-123"
    assert doc.url == "https://docs.google.com/document/d/doc-123/edit"
    assert doc.text == "Example framework text."


def test_fetch_requires_credentials(monkeypatch):
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS_JSON", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="service-account credentials are not configured"):
            load_owner_framework_document()
    finally:
        get_settings.cache_clear()


def test_build_docs_service_accepts_json_credentials(monkeypatch):
    import json

    from app.core.config import get_settings
    from app.ingestion import google_doc

    payload = {"type": "service_account", "client_email": "test@example.com"}
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS_JSON", json.dumps(payload))
    get_settings.cache_clear()
    calls = {}

    def fake_from_info(info, *, scopes):
        calls["info"] = info
        calls["scopes"] = scopes
        return "credentials"

    def fake_build(name, version, *, credentials, cache_discovery):
        calls["service"] = (name, version, credentials, cache_discovery)
        return "service"

    monkeypatch.setattr(google_doc.service_account.Credentials, "from_service_account_info", fake_from_info)
    monkeypatch.setattr(google_doc, "build", fake_build)
    try:
        assert google_doc._build_docs_service() == "service"
    finally:
        get_settings.cache_clear()

    assert calls["info"] == payload
    assert calls["service"][2] == "credentials"
