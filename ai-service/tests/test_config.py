import pytest
from pydantic import ValidationError

from app.config import Settings


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_defaults_match_the_exercise_table() -> None:
    settings = make_settings()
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
    monkeypatch.delenv(missing_key)
    with pytest.raises(ValidationError, match=missing_key):
        make_settings(LLM_PROVIDER=provider)


def test_blank_api_key_is_rejected() -> None:
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        make_settings(OPENAI_API_KEY="   ")


def test_only_the_selected_provider_needs_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    settings = make_settings(LLM_PROVIDER="anthropic")
    assert settings.api_key_for_provider() == "sk-test-anthropic"


def test_empty_model_falls_back_to_the_provider_default() -> None:
    assert make_settings(LLM_PROVIDER="anthropic").LLM_MODEL == "claude-haiku-4-5"


def test_explicit_model_is_kept() -> None:
    assert make_settings(LLM_MODEL="gpt-4.1-mini").LLM_MODEL == "gpt-4.1-mini"


def test_unknown_provider_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(LLM_PROVIDER="gemini")


def test_log_level_is_case_insensitive() -> None:
    assert make_settings(LOG_LEVEL="info").LOG_LEVEL == "INFO"


def test_api_keys_never_appear_in_repr() -> None:
    assert "sk-test-openai" not in repr(make_settings())


def test_validation_errors_do_not_leak_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(ValidationError) as exc_info:
        make_settings(LLM_PROVIDER="anthropic")
    message = str(exc_info.value)
    assert "input_value" not in message
    assert "sk-test-openai" not in message
