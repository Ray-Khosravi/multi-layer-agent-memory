"""
Provider factory (Instructions section 13, Phase 12).

Builds the configured chat model and embedding provider from settings. The
defaults are the fakes, so tests and local development never need a paid API.
Selecting an openai-compatible provider without the required credentials fails
fast with a clear error.
"""

from core.config import Settings
from core.exceptions import ValidationError
from llm.anthropic_provider import AnthropicChatModel
from llm.embeddings import DeterministicEmbeddingProvider
from llm.fake import FakeChatModel
from llm.fastembed_provider import FastEmbedEmbeddingProvider
from llm.openai_compatible import (
    OpenAICompatibleChatModel,
    OpenAICompatibleEmbeddingProvider,
)
from llm.protocols import ChatModel, EmbeddingProvider


def build_chat_model(settings: Settings) -> ChatModel:
    provider = settings.llm.llm_provider
    if provider == "mock":
        return FakeChatModel(model=settings.llm.llm_model)
    if provider == "anthropic":
        if not settings.llm.llm_api_key:
            raise ValidationError("LLM_API_KEY is required for the anthropic provider")
        return AnthropicChatModel(
            model=settings.llm.llm_model,
            api_key=settings.llm.llm_api_key,
            max_tokens=settings.llm.llm_max_tokens,
            timeout_seconds=settings.llm.llm_timeout_seconds,
            max_retries=settings.llm.llm_max_retries,
        )
    if provider == "openai-compatible":
        if not settings.llm.llm_api_key or not settings.llm.llm_base_url:
            raise ValidationError(
                "LLM_API_KEY and LLM_BASE_URL are required for the openai-compatible chat provider"
            )
        return OpenAICompatibleChatModel(
            model=settings.llm.llm_model,
            api_key=settings.llm.llm_api_key,
            base_url=settings.llm.llm_base_url,
            timeout_seconds=settings.llm.llm_timeout_seconds,
            max_retries=settings.llm.llm_max_retries,
            temperature=settings.llm.llm_temperature,
        )
    raise ValidationError(f"Unknown LLM provider: {provider}")


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    provider = settings.embedding.embedding_provider
    if provider == "deterministic":
        return DeterministicEmbeddingProvider(dimension=settings.embedding.embedding_dimension)
    if provider == "fastembed":
        return FastEmbedEmbeddingProvider(
            model_name=settings.embedding.embedding_model,
            dimension=settings.embedding.embedding_dimension,
            query_prefix=settings.embedding.embedding_query_prefix,
            cache_dir=settings.embedding.embedding_cache_dir,
        )
    if provider == "openai-compatible":
        if not settings.embedding.embedding_api_key or not settings.embedding.embedding_base_url:
            raise ValidationError(
                "EMBEDDING_API_KEY and EMBEDDING_BASE_URL are required for the "
                "openai-compatible embedding provider"
            )
        return OpenAICompatibleEmbeddingProvider(
            model=settings.embedding.embedding_model,
            api_key=settings.embedding.embedding_api_key,
            base_url=settings.embedding.embedding_base_url,
            dimension=settings.embedding.embedding_dimension,
            timeout_seconds=settings.embedding.embedding_timeout_seconds,
            max_retries=settings.llm.llm_max_retries,
        )
    raise ValidationError(f"Unknown embedding provider: {provider}")
