"""Settings are loaded from the environment (as in production) and validated at startup."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import ConfigurationError, Settings


def load_settings() -> Settings:
    """Load settings from the (test-pinned) environment, ignoring any `.env` file."""
    return Settings(_env_file=None)


def test_defaults_match_the_exercise_table() -> None:
    settings = load_settings()
    assert settings.LLM_PROVIDER == "openai"
    assert settings.LLM_MODEL == "gpt-4o-mini"
    assert settings.APP_ENV == "development"


@pytest.mark.parametrize(
    ("provider", "missing_key"),
    [("openai", "OPENAI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY")],
)
def test_api_key_of_selected_provider_is_required(
    monkeypatch: pytest.MonkeyPatch, provider: str, missing_key: str
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.delenv(missing_key)
    with pytest.raises(ValidationError, match=missing_key):
        load_settings()


def test_blank_api_key_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        load_settings()


def test_only_the_selected_provider_needs_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("OPENAI_API_KEY")
    assert load_settings().api_key_for_provider() == "sk-test-anthropic"


def test_empty_model_falls_back_to_the_provider_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    assert load_settings().LLM_MODEL == "claude-haiku-4-5"


def test_explicit_model_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "gpt-4.1-mini")
    assert load_settings().LLM_MODEL == "gpt-4.1-mini"


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LLM_PROVIDER", "gemini"),
        ("APP_ENV", "qa"),
        ("LOG_LEVEL", "VERBOSE"),
        ("LLM_MAX_OUTPUT_TOKENS", "0"),
        ("LLM_TIMEOUT_SECONDS", "-1"),
    ],
)
def test_invalid_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError, match=variable):
        load_settings()


def test_log_level_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", " info ")
    assert load_settings().LOG_LEVEL == "INFO"


def test_api_keys_never_appear_in_repr() -> None:
    assert "sk-test-openai" not in repr(load_settings())


def test_validation_errors_do_not_leak_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(ValidationError) as exc_info:
        load_settings()
    message = str(exc_info.value)
    assert "input_value" not in message
    assert "sk-test-openai" not in message


def test_api_key_lookup_fails_loudly_if_validation_was_bypassed() -> None:
    unvalidated = Settings.model_construct(LLM_PROVIDER="openai", OPENAI_API_KEY=None)
    with pytest.raises(ConfigurationError, match="openai"):
        unvalidated.api_key_for_provider()


def test_unknown_keys_in_dotenv_are_rejected(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_TIMEOUT_SECOND=5\n")  # typo: the S is missing
    with pytest.raises(ValidationError, match="llm_timeout_second"):
        Settings(_env_file=env_file)
