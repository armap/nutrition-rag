import hashlib
import math

from app.core.config import get_settings


class HashEmbeddingClient:
    """Deterministic local embedding for dev/tests (no external API).

    Not semantically strong, but exercises the pgvector path without secrets.
    """

    def __init__(self, dim: int = 1536):
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in text.lower().split():
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


class GeminiEmbeddingClient:
    """Gemini embeddings via Google AI Studio key (free tier / quota-limited)."""

    def __init__(self, *, model: str, api_key: str, dim: int):
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        kwargs: dict = {
            "model": model,
            "google_api_key": api_key,
        }
        # gemini-embedding-2 defaults to 3072 dims; our pgvector column is 1536 by default.
        # Passing output_dimensionality keeps schema compatible when supported.
        if dim:
            kwargs["output_dimensionality"] = dim
        self._client = GoogleGenerativeAIEmbeddings(**kwargs)
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return self._client.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._client.embed_query(text)


def get_embedding_client():
    settings = get_settings()
    provider = (settings.embedding_provider or "").lower().strip()
    if not provider:
        return None
    if provider == "hash":
        return HashEmbeddingClient(dim=settings.embedding_dim)
    if provider in {"gemini", "google", "google_genai"}:
        if not settings.google_api_key:
            return None
        model = settings.embedding_model or "gemini-embedding-001"
        return GeminiEmbeddingClient(
            model=model,
            api_key=settings.google_api_key,
            dim=settings.embedding_dim,
        )
    # Unknown/provider not wired yet (e.g. openai) -> safe fallback.
    return None
