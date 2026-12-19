from app.core.config import get_settings
from app.ingestion.models import SourceDocument


def google_doc_url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


def load_owner_framework_document(*, text: str | None = None) -> SourceDocument:
    """Build a SourceDocument for the configured owner Google Doc.

    This does not fetch Google Doc content yet (access/credentials are not
    configured). Pass extracted text to prepare a document for chunking/indexing.
    """
    settings = get_settings()
    doc_id = settings.google_doc_id
    return SourceDocument(
        source_id=f"google-doc:{doc_id}",
        title="Owner Nutrition Framework",
        text=text or "",
        url=google_doc_url(doc_id),
        revision=None,
    )
