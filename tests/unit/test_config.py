"""Unit tests for typed settings."""

import pytest

from core.config import (
    AppSettings,
    EmbeddingSettings,
    LLMSettings,
    RedisSettings,
    Settings,
    get_settings,
)


@pytest.mark.unit
def test_defaults_load_without_env() -> None:
    """Code defaults are correct, independent of any local .env file."""
    # _env_file=None skips the project .env so this tests the code defaults only.
    assert AppSettings(_env_file=None).app_name == "memora-travel"
    assert AppSettings(_env_file=None).app_env == "development"
    assert RedisSettings(_env_file=None).redis_url.startswith("redis://")
    assert LLMSettings(_env_file=None).llm_provider == "mock"
    assert EmbeddingSettings(_env_file=None).embedding_provider == "deterministic"


@pytest.mark.unit
def test_embedding_dimension_is_positive_by_default() -> None:
    settings = Settings()
    assert settings.embedding.embedding_dimension > 0


@pytest.mark.unit
def test_similarity_threshold_rejects_out_of_range(monkeypatch: pytest.MonkeyPatch) -> None:
    """A similarity threshold above 1.0 must fail validation."""
    monkeypatch.setenv("MEMORY_SIMILARITY_THRESHOLD", "1.5")
    with pytest.raises(ValueError, match=r"between 0\.0 and 1\.0"):
        Settings()


@pytest.mark.unit
def test_llm_temperature_rejects_out_of_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_TEMPERATURE", "5.0")
    with pytest.raises(ValueError, match=r"between 0\.0 and 2\.0"):
        Settings()


@pytest.mark.unit
def test_embedding_dimension_rejects_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_DIMENSION", "0")
    with pytest.raises(ValueError, match="positive integer"):
        Settings()


@pytest.mark.unit
def test_env_alias_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment variables override defaults via their aliases."""
    monkeypatch.setenv("APP_PORT", "9999")
    settings = Settings()
    assert settings.app.app_port == 9999


@pytest.mark.unit
def test_get_settings_is_cached() -> None:
    """get_settings returns the same singleton instance."""
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
    get_settings.cache_clear()
