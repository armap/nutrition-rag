from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.ingestion.models import DocumentChunk, SourceDocument


def chunk_document(
    document: SourceDocument,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[DocumentChunk]:
    """Split a source document into retrievable chunks with citation metadata.

    Uses LangChain's RecursiveCharacterTextSplitter so chunking behavior is
    standard and easy to swap/tune later.
    """
    text = document.text.strip()
    if not text:
        return []

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    parts = splitter.split_text(text)
    return [
        DocumentChunk(
            source_id=document.source_id,
            title=document.title,
            chunk_index=index,
            text=part,
            url=document.url,
            revision=document.revision,
        )
        for index, part in enumerate(parts)
        if part.strip()
    ]
