from dataclasses import dataclass


@dataclass(frozen=True)
class SourceDocument:
    """A framework source document (e.g., the owner's Google Doc)."""

    source_id: str
    title: str
    text: str
    url: str | None = None
    revision: str | None = None


@dataclass(frozen=True)
class DocumentChunk:
    """A chunk of source text with citation metadata."""

    source_id: str
    title: str
    chunk_index: int
    text: str
    url: str | None = None
    revision: str | None = None

    @property
    def citation(self) -> dict[str, str | int | None]:
        return {
            "kind": "framework",
            "source_id": self.source_id,
            "title": self.title,
            "url": self.url,
            "reference": f"{self.source_id}#chunk-{self.chunk_index}",
            "revision": self.revision,
        }
