"""
Typed application settings loaded from environment variables.

All configuration lives here. No other module should read os.environ directly.
Use `get_settings()` to obtain the singleton instance.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """General application settings."""

    app_name: str = Field(default="memora-travel", alias="APP_NAME")
    app_env: Literal["development", "testing", "production"] = Field(
        default="development", alias="APP_ENV"
    )
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class RedisSettings(BaseSettings):
    """Redis Stack connection settings (shared by all three memory layers)."""

    redis_url: str = Field(default="redis://localhost:6379", alias="REDIS_URL")
    redis_password: str | None = Field(default=None, alias="REDIS_PASSWORD")
    redis_socket_timeout_seconds: float = Field(default=5.0, alias="REDIS_SOCKET_TIMEOUT_SECONDS")
    redis_health_check_interval_seconds: int = Field(
        default=30, alias="REDIS_HEALTH_CHECK_INTERVAL_SECONDS"
    )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class ShortTermMemorySettings(BaseSettings):
    """Settings for the short-term (RedisSaver) memory layer."""

    # Conversation threads expire after this many seconds of inactivity.
    short_term_memory_ttl_seconds: int = Field(default=86400, alias="SHORT_TERM_MEMORY_TTL_SECONDS")
    # Summarize when the thread holds more messages than this threshold.
    message_summarization_threshold: int = Field(
        default=20, alias="MESSAGE_SUMMARIZATION_THRESHOLD"
    )
    # How many recent messages to keep verbatim after summarization.
    max_recent_messages: int = Field(default=6, alias="MAX_RECENT_MESSAGES")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class LongTermMemorySettings(BaseSettings):
    """Settings for the long-term (vector) memory layer."""

    memory_index_name: str = Field(default="memora:memories", alias="MEMORY_INDEX_NAME")
    memory_key_prefix: str = Field(default="memory:", alias="MEMORY_KEY_PREFIX")
    max_retrieved_memories: int = Field(default=10, alias="MAX_RETRIEVED_MEMORIES")
    # Minimum cosine similarity score to include a result.
    memory_similarity_threshold: float = Field(default=0.75, alias="MEMORY_SIMILARITY_THRESHOLD")
    # Similarity above which two memories are considered duplicates.
    memory_deduplication_threshold: float = Field(
        default=0.92, alias="MEMORY_DEDUPLICATION_THRESHOLD"
    )
    # Approximate token budget for the assembled memory context block.
    max_memory_context_tokens: int = Field(default=1500, alias="MAX_MEMORY_CONTEXT_TOKENS")
    # Default TTL in days for memories that have an expiration set.
    default_memory_ttl_days: int = Field(default=365, alias="DEFAULT_MEMORY_TTL_DAYS")

    @field_validator("memory_similarity_threshold", "memory_deduplication_threshold")
    @classmethod
    def must_be_between_zero_and_one(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("Similarity thresholds must be between 0.0 and 1.0")
        return v

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class PostgresSettings(BaseSettings):
    """PostgreSQL connection settings (audit, users, trips)."""

    postgres_url: str = Field(
        default="postgresql+asyncpg://memora:memora@localhost:5432/memora",
        alias="POSTGRES_URL",
    )
    postgres_pool_size: int = Field(default=5, alias="POSTGRES_POOL_SIZE")
    postgres_max_overflow: int = Field(default=10, alias="POSTGRES_MAX_OVERFLOW")
    postgres_command_timeout_seconds: float = Field(
        default=30.0, alias="POSTGRES_COMMAND_TIMEOUT_SECONDS"
    )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class LLMSettings(BaseSettings):
    """Chat model provider settings."""

    llm_provider: Literal["mock", "openai-compatible", "anthropic"] = Field(
        default="mock", alias="LLM_PROVIDER"
    )
    llm_model: str = Field(default="mock-model", alias="LLM_MODEL")
    llm_api_key: str | None = Field(default=None, alias="LLM_API_KEY")
    llm_base_url: str | None = Field(default=None, alias="LLM_BASE_URL")
    llm_timeout_seconds: float = Field(default=30.0, alias="LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=3, alias="LLM_MAX_RETRIES")
    llm_temperature: float = Field(default=0.0, alias="LLM_TEMPERATURE")
    llm_max_tokens: int = Field(default=4096, alias="LLM_MAX_TOKENS")

    @field_validator("llm_temperature")
    @classmethod
    def temperature_must_be_valid(cls, v: float) -> float:
        if not 0.0 <= v <= 2.0:
            raise ValueError("LLM temperature must be between 0.0 and 2.0")
        return v

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class EmbeddingSettings(BaseSettings):
    """Embedding provider settings — separate from the chat model provider."""

    embedding_provider: Literal["deterministic", "fastembed", "openai-compatible"] = Field(
        default="deterministic", alias="EMBEDDING_PROVIDER"
    )
    embedding_model: str = Field(default="deterministic-fake", alias="EMBEDDING_MODEL")
    embedding_api_key: str | None = Field(default=None, alias="EMBEDDING_API_KEY")
    embedding_base_url: str | None = Field(default=None, alias="EMBEDDING_BASE_URL")
    # Must match the dimension of the configured model exactly.
    # The application validates this at startup.
    embedding_dimension: int = Field(default=1536, alias="EMBEDDING_DIMENSION")
    embedding_timeout_seconds: float = Field(default=10.0, alias="EMBEDDING_TIMEOUT_SECONDS")
    # Local (fastembed) provider only: prefix applied to every text before
    # embedding. e5 models expect "query: "; set to "" for bge/mxbai models.
    embedding_query_prefix: str = Field(default="query: ", alias="EMBEDDING_QUERY_PREFIX")
    # Local (fastembed) provider only: where model weights are cached on disk.
    embedding_cache_dir: str | None = Field(default=None, alias="EMBEDDING_CACHE_DIR")

    @field_validator("embedding_dimension")
    @classmethod
    def dimension_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Embedding dimension must be a positive integer")
        return v

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class ObservabilitySettings(BaseSettings):
    """Logging, tracing, and metrics settings."""

    otel_enabled: bool = Field(default=False, alias="OTEL_ENABLED")
    otel_exporter_otlp_endpoint: str | None = Field(
        default=None, alias="OTEL_EXPORTER_OTLP_ENDPOINT"
    )
    prometheus_enabled: bool = Field(default=True, alias="PROMETHEUS_ENABLED")
    langsmith_tracing: bool = Field(default=False, alias="LANGSMITH_TRACING")
    langsmith_api_key: str | None = Field(default=None, alias="LANGSMITH_API_KEY")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class Settings(BaseSettings):
    """
    Root settings object that composes all sub-settings groups.

    Usage:
        from core.config import get_settings
        settings = get_settings()
        print(settings.redis.redis_url)
    """

    app: AppSettings = Field(default_factory=AppSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    short_term: ShortTermMemorySettings = Field(default_factory=ShortTermMemorySettings)
    long_term: LongTermMemorySettings = Field(default_factory=LongTermMemorySettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Return the cached Settings singleton.

    The cache means environment variables are read once at first call.
    In tests, call get_settings.cache_clear() before overriding env vars.
    """
    return Settings()
