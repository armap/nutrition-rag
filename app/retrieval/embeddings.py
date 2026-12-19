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


def get_embedding_client():
    settings = get_settings()
    provider = (settings.embedding_provider or "").lower().strip()
    if not provider:
        return None
    if provider == "hash":
        return HashEmbeddingClient(dim=settings.embedding_dim)
    # Unknown/provider not wired yet (e.g. openai) -> safe fallback.
    return None
