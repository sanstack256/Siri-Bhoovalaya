"""Environment-driven application configuration."""

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    otel_service_name: str = Field(default="siri-bhoovalaya-backend")
    otel_exporter_otlp_endpoint: str = Field(default="")

    # PostgreSQL
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432)
    postgres_db: str = Field(default="siri_bhoovalaya")
    postgres_user: str = Field(default="siri_bhoovalaya_user")
    postgres_password: str = Field(default="change_me_postgres_password")

    # FalkorDB (mandatory graph database)
    falkordb_host: str = Field(default="localhost")
    falkordb_port: int = Field(default=6380)
    falkordb_password: str = Field(default="change_me_falkordb_password")
    falkordb_graph_name: str = Field(default="siri_bhoovalaya")
    falkordb_graphrag_graph_name: str = Field(default="siri_bhoovalaya_historical_rag")
    falkordb_query_timeout_ms: int = Field(default=10000)

    # FalkorDB GraphRAG SDK provider & ontology configuration (server-side only)
    graphrag_llm_model: str = Field(default="")  # e.g. "openai/gpt-4o-mini", "gemini/gemini-2.0-flash", "ollama/llama3.1"
    graphrag_extraction_model: str = Field(default="")
    graphrag_embedding_model: str = Field(default="")  # e.g. "openai/text-embedding-3-small" or blank for local deterministic hash embedder
    graphrag_embedding_dimensions: int = Field(default=256)
    graphrag_ontology_version: str = Field(default="historical-ontology-v1.0")
    graphrag_retrieval_top_k: int = Field(default=12)

    # Redis
    redis_host: str = Field(default="localhost")
    redis_port: int = Field(default=6379)
    redis_password: str = Field(default="change_me_redis_password")
    redis_db_broker: int = Field(default=0)
    redis_db_result: int = Field(default=1)
    redis_db_cache: int = Field(default=2)

    # MinIO (S3-compatible object storage)
    minio_endpoint: str = Field(default="localhost:9000")
    minio_public_endpoint: str = Field(default="localhost:9000")
    minio_access_key: str = Field(default="change_me_minio_access_key")
    minio_secret_key: str = Field(default="change_me_minio_secret_key")
    minio_secure: bool = Field(default=False)
    minio_region: str = Field(default="us-east-1")
    minio_bucket_originals: str = Field(default="sb-originals")
    minio_bucket_derived: str = Field(default="sb-derived")
    minio_bucket_exports: str = Field(default="sb-exports")

    # Optional Qdrant vector retrieval (inactive by default until corpus justifies activation)
    qdrant_enabled: bool = Field(default=False)
    qdrant_url: str = Field(default="http://localhost:6333")
    qdrant_collection: str = Field(default="siri_bhoovalaya_passages")

    # Security, RBAC & Rate Limiting (Stage 5)
    auth_enforcement_mode: str = Field(default="advisory")  # advisory | strict
    auth_secret_key: str = Field(default="dev-only-change-in-production-secret-key")
    service_api_key: str = Field(default="")
    rate_limit_requests_per_minute: int = Field(default=600)

    # Provider-Independent LLM / Model Integration Layer (never hardcode keys)
    llm_provider: str = Field(default="")  # "" | "none" | "openai_compatible" | "anthropic" | "gemini" | "ollama"
    llm_api_base: str = Field(default="")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="")
    llm_fast_model: str = Field(default="")
    llm_reasoning_model: str = Field(default="")
    llm_agent_models_json: str = Field(default="{}")
    llm_cost_rates_json: str = Field(default="{}")
    llm_timeout_seconds: float = Field(default=45.0)
    llm_max_retries: int = Field(default=2)
    llm_temperature: float = Field(default=0.1)

    # API & Processing limits
    cors_origins: str = Field(default="http://localhost:3000")
    max_upload_size_bytes: int = Field(default=104_857_600)  # 100 MiB
    max_pdf_pages: int = Field(default=500)
    default_render_dpi: int = Field(default=300)
    max_render_dpi: int = Field(default=600)
    task_time_limit_seconds: int = Field(default=600)
    task_soft_time_limit_seconds: int = Field(default=540)

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_broker_url(self) -> str:
        return (
            f"redis://:{self.redis_password}@{self.redis_host}"
            f":{self.redis_port}/{self.redis_db_broker}"
        )

    @property
    def redis_result_url(self) -> str:
        return (
            f"redis://:{self.redis_password}@{self.redis_host}"
            f":{self.redis_port}/{self.redis_db_result}"
        )

    @property
    def redis_cache_url(self) -> str:
        return (
            f"redis://:{self.redis_password}@{self.redis_host}"
            f":{self.redis_port}/{self.redis_db_cache}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
