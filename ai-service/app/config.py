"""Centralised, validated configuration loaded from environment variables and `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["openai", "anthropic"]

# Resolved relative to this file so the service behaves the same whatever the CWD is.
PROJECT_DIR = Path(__file__).resolve().parent.parent

# Cheap models recommended for this stage of the project.
DEFAULT_MODELS: dict[Provider, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
}


class ConfigurationError(RuntimeError):
    """The settings are not usable (e.g. they bypassed validation)."""


class Settings(BaseSettings):
    """Application settings. Invalid or incomplete configuration fails at startup."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env",
        env_file_encoding="utf-8",
        # A mistyped key in .env must fail at startup instead of silently using the default.
        extra="forbid",
        # Validation errors must never echo the raw input: it contains the API keys.
        hide_input_in_errors=True,
    )

    OPENAI_API_KEY: SecretStr | None = None
    ANTHROPIC_API_KEY: SecretStr | None = None
    LLM_PROVIDER: Provider = "openai"
    # Empty means "use the default model of the selected provider" (gpt-4o-mini for OpenAI).
    LLM_MODEL: str = ""
    APP_ENV: Literal["development", "staging", "production"] = "development"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "DEBUG"
    LLM_MAX_OUTPUT_TOKENS: int = Field(default=2000, gt=0, le=16_000)
    LLM_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0)

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_provider_setup(self) -> "Settings":
        if not self._provider_key_value():
            msg = (
                f"{self.LLM_PROVIDER.upper()}_API_KEY is required when "
                f"LLM_PROVIDER={self.LLM_PROVIDER!r}"
            )
            raise ValueError(msg)
        self.LLM_MODEL = self.LLM_MODEL.strip() or DEFAULT_MODELS[self.LLM_PROVIDER]
        return self

    def _provider_key_value(self) -> str:
        key = self.OPENAI_API_KEY if self.LLM_PROVIDER == "openai" else self.ANTHROPIC_API_KEY
        return key.get_secret_value().strip() if key is not None else ""

    def api_key_for_provider(self) -> str:
        """Return the API key of the active provider.

        Raises:
            ConfigurationError: If the key is missing, which validation normally prevents.
        """
        key = self._provider_key_value()
        if not key:
            msg = f"No API key configured for provider {self.LLM_PROVIDER!r}"
            raise ConfigurationError(msg)
        return key


@lru_cache
def get_settings() -> Settings:
    """Return the settings singleton (loaded once per process)."""
    return Settings()
