"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POLICY_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock"
    bedrock_embed_model_id: str = "amazon.titan-embed-text-v2:0"
    aws_region: str = "us-east-1"
    min_score: float = 0.05                  # chunks below this similarity are not cited
    withdrawal_sla_minutes: int = 60         # PRD: withdrawn documents leave search within one hour


@lru_cache
def get_settings() -> Settings:
    return Settings()
