import warnings
from functools import lru_cache
from os import getenv


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# Documented development-only fallback. Production requires AUTH_SECRET (see .env.example).
DEV_AUTH_SECRET = "dev-only-auth-secret-do-not-use-in-production"
DEV_AUTH_TOKEN_TTL_SECONDS = 24 * 60 * 60


class Settings:
    def __init__(self) -> None:
        self.app_name = getenv("APP_NAME", "Nutrition Research Assistant")
        self.app_env = getenv("APP_ENV", "development")
        auth_secret = getenv("AUTH_SECRET")
        if self.app_env == "production" and not auth_secret:
            raise RuntimeError("AUTH_SECRET is required when APP_ENV=production")
        if not auth_secret:
            warnings.warn(
                "AUTH_SECRET is not set; falling back to the insecure development "
                "signing key. Set AUTH_SECRET before deploying.",
                RuntimeWarning,
                stacklevel=2,
            )
        self.auth_secret = auth_secret or DEV_AUTH_SECRET
        self.auth_token_ttl_seconds = int(
            getenv("AUTH_TOKEN_TTL_SECONDS", str(DEV_AUTH_TOKEN_TTL_SECONDS))
        )
        self.cors_origins = _split_csv(getenv("CORS_ORIGINS", "http://localhost:5173"))
        self.google_doc_id = getenv(
            "GOOGLE_DOC_ID",
            "1sPBA09uHb5DSf7F4Up-R9COwRV6i4sOqlC0WhaSWasA",
        )
        self.google_application_credentials = getenv("GOOGLE_APPLICATION_CREDENTIALS")
        self.google_application_credentials_json = getenv("GOOGLE_APPLICATION_CREDENTIALS_JSON")
        self.database_url = getenv("DATABASE_URL")
        self.embedding_provider = getenv("EMBEDDING_PROVIDER")  # e.g. "hash" (local), "gemini"
        self.embedding_model = getenv("EMBEDDING_MODEL")
        self.embedding_dim = int(getenv("EMBEDDING_DIM", "1536"))
        self.llm_provider = getenv("LLM_PROVIDER")
        self.llm_model = getenv("LLM_MODEL")
        self.llm_temperature = float(getenv("LLM_TEMPERATURE", "0"))
        self.llm_base_url = getenv("LLM_BASE_URL")
        self.openai_api_key = getenv("OPENAI_API_KEY")
        self.google_api_key = getenv("GOOGLE_API_KEY") or getenv("GEMINI_API_KEY")
        self.ncbi_api_key = getenv("NCBI_API_KEY")
        self.ncbi_email = getenv("NCBI_EMAIL")
        self.ncbi_tool = getenv("NCBI_TOOL", "nutrition-research-assistant")
        self.pubmed_max_results = int(getenv("PUBMED_MAX_RESULTS", "3"))
        self.pubmed_enabled = getenv("PUBMED_ENABLED", "false").lower() == "true"
        self.admin_sync_token = getenv("ADMIN_SYNC_TOKEN")
        self.guest_query_limit = int(getenv("GUEST_QUERY_LIMIT", "10"))

        # Observability (see docs/observability.md)
        self.observability_log_prompts = getenv("OBSERVABILITY_LOG_PROMPTS", "false").lower() == "true"
        self.observability_price_input_per_1m = float(getenv("OBSERVABILITY_PRICE_INPUT_PER_1M", "0"))
        self.observability_price_output_per_1m = float(getenv("OBSERVABILITY_PRICE_OUTPUT_PER_1M", "0"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
