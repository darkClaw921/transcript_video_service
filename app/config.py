"""Application configuration via environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    OPENROUTER_API_KEY: str
    MODEL_NAME: str = "google/gemini-2.5-flash-preview"
    MAX_FILE_SIZE_MB: int = 500
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    PRICE_INPUT_PER_1M: float = 0.075
    PRICE_OUTPUT_PER_1M: float = 0.30
    CHUNK_DURATION_MIN: int = 5
    MAX_OUTPUT_TOKENS: int = 16000


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance (singleton)."""
    return Settings()
