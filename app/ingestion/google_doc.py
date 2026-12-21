from __future__ import annotations

import json

from google.oauth2 import service_account
from googleapiclient.discovery import build

from app.core.config import get_settings
from app.ingestion.models import SourceDocument

GOOGLE_DOC_SCOPES = ["https://www.googleapis.com/auth/documents.readonly"]


def google_doc_url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


def _build_docs_service():
    settings = get_settings()
    if settings.google_application_credentials:
        credentials = service_account.Credentials.from_service_account_file(
            settings.google_application_credentials,
            scopes=GOOGLE_DOC_SCOPES,
        )
    elif settings.google_application_credentials_json:
        credentials = service_account.Credentials.from_service_account_info(
            json.loads(settings.google_application_credentials_json),
            scopes=GOOGLE_DOC_SCOPES,
        )
    else:
        raise RuntimeError(
            "Google service-account credentials are not configured. "
            "Set GOOGLE_APPLICATION_CREDENTIALS (JSON path) or "
            "GOOGLE_APPLICATION_CREDENTIALS_JSON (JSON contents) with access "
            "to the owner Google Doc."
        )
    return build("docs", "v1", credentials=credentials, cache_discovery=False)


def _iter_structural_text(elements: list[dict]) -> list[str]:
    parts: list[str] = []
    for element in elements:
        paragraph = element.get("paragraph")
        if paragraph:
            for el in paragraph.get("elements", []):
                text_run = el.get("textRun")
                if text_run and text_run.get("content"):
                    parts.append(text_run["content"])
            continue
        table = element.get("table")
        if table:
            for row in table.get("tableRows", []):
                for cell in row.get("tableCells", []):
                    parts.extend(_iter_structural_text(cell.get("content", [])))
                    parts.append("\n")
            continue
        section_break = element.get("sectionBreak")
        if section_break:
            parts.append("\n")
    return parts


def extract_google_doc_text(document: dict) -> str:
    body = (document.get("body") or {}).get("content", [])
    text = "".join(_iter_structural_text(body))
    # Normalize Google Docs output.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    # Collapse excessive blank lines but keep paragraph breaks.
    cleaned: list[str] = []
    blank = 0
    for line in lines:
        if line.strip() == "":
            blank += 1
            if blank <= 2:
                cleaned.append("")
        else:
            blank = 0
            cleaned.append(line)
    return "\n".join(cleaned).strip()


def fetch_owner_framework_document() -> SourceDocument:
    """Fetch owner framework content from Google Docs using service-account auth."""
    settings = get_settings()
    service = _build_docs_service()
    doc = service.documents().get(documentId=settings.google_doc_id).execute()
    title = (doc.get("title") or "Owner Nutrition Framework").strip()
    text = extract_google_doc_text(doc)
    revision = doc.get("revisionId")
    return SourceDocument(
        source_id=f"google-doc:{settings.google_doc_id}",
        title=title,
        text=text,
        url=google_doc_url(settings.google_doc_id),
        revision=revision,
    )


def load_owner_framework_document(*, text: str | None = None) -> SourceDocument:
    """Build a SourceDocument for the configured owner Google Doc.

    If text is not provided, this fetches live content from Google Docs
    (requires GOOGLE_APPLICATION_CREDENTIALS and shared doc access).
    """
    if text is None:
        return fetch_owner_framework_document()
    settings = get_settings()
    doc_id = settings.google_doc_id
    return SourceDocument(
        source_id=f"google-doc:{doc_id}",
        title="Owner Nutrition Framework",
        text=text,
        url=google_doc_url(doc_id),
        revision=None,
    )
