from functools import lru_cache
from os import getenv


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings:
    def __init__(self) -> None:
        self.app_name = getenv("APP_NAME", "Nutrition Research Assistant")
        self.app_env = getenv("APP_ENV", "development")
        self.cors_origins = _split_csv(getenv("CORS_ORIGINS", "http://localhost:5173"))
        self.google_doc_id = getenv(
            "GOOGLE_DOC_ID",
            "1sPBA09uHb5DSf7F4Up-R9COwRV6i4sOqlC0WhaSWasA",
        )
        self.database_url = getenv("DATABASE_URL")
        self.embedding_provider = getenv("EMBEDDING_PROVIDER")  # e.g. "hash" (local), "openai"
        self.embedding_dim = int(getenv("EMBEDDING_DIM", "1536"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
