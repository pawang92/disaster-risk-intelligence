from functools import lru_cache
from os import getenv
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the local-first disaster-risk RAG service."""

    model_config = SettingsConfigDict(
        env_file=getenv("ENV_FILE", str(Path(__file__).resolve().parents[1] / ".env.local")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Primary provider: grok | gemini | ollama
    answer_provider: str = "grok"
    aws_region: str = "ap-south-1"
    bedrock_chat_model_id: str = "anthropic.claude-3-haiku-20240307-v1:0"
    bedrock_embedding_model_id: str = "amazon.titan-embed-text-v2:0"

    # Grok 
    grok_api_key: str = ""
    grok_base_url: str = "https://api.groq.com/openai/v1"
    grok_model: str = "openai/gpt-oss-120b"
    grok_timeout_seconds: float = 180.0

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 180.0

    # Ollama
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma3:4b"
    ollama_timeout_seconds: float = 180.0

    # Embeddings

    embedding_provider: str = "local"
    local_embedding_model: str = "intfloat/multilingual-e5-base"
    local_embedding_files_only: bool = False

    embedding_dimensions: int = 1024
    embedding_min_interval_seconds: float = 8.0
    embedding_max_attempts: int = 8

    # Chroma

    chroma_collection: str = "disaster-guidance"
    chroma_path: str = "./.chroma"

    # Retrieval

    retrieval_k: int = 6
    retrieval_fallback_k: int = 3
    min_retrieval_score: float = 0.20
    max_context_characters: int = 12000
    max_generation_tokens: int = 900
    lexical_pool_size: int = 5000
    vector_rank_weight: float = 0.65
    lexical_rank_weight: float = 0.35
    reranker_enabled: bool = False
    reranker_model: str = ""
    reranker_candidate_k: int = 18
    auth_required: bool = False
    api_keys: str = Field(default="", validation_alias="RAG_API_KEYS")
    max_upload_bytes: int = 20 * 1024 * 1024
    max_pdf_pages: int = 1000
    upload_directory: str = "./.uploads"
    index_version: str = "v1"
    embedding_namespace: str = "legacy"
    database_url: str = f"sqlite:///{(Path(__file__).resolve().parents[1] / '.rag-state.db').as_posix()}"
    auto_create_schema: bool = True
    conversation_retention_days: int = 365
    redis_url: str = "redis://127.0.0.1:6379/2"
    cache_enabled: bool = False
    response_cache_ttl_seconds: int = 120
    ingestion_queue_required: bool = False
    metrics_enabled: bool = True
    rate_limit_enabled: bool = False
    rate_limit_requests_per_minute: int = 60

    # Application / ingestion

    json_logs: bool = True
    log_level: str = "INFO"

    debug: bool = False
    source_bucket: str = ""
    source_prefix: str = "documents/"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()
