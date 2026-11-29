"""Fixtures of the unit suite. Hermetic: no real `.env`, no network, no real LLM calls."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from app.services import llm_service
from tests.unit.fakes import FakeProvider

TEST_ENV = {
    "LLM_PROVIDER": "openai",
    "OPENAI_API_KEY": "sk-test-openai",
    "ANTHROPIC_API_KEY": "sk-test-anthropic",
    "LLM_MODEL": "",
    "APP_ENV": "development",
    "LOG_LEVEL": "INFO",
    "LLM_MAX_OUTPUT_TOKENS": "2000",
    "LLM_TIMEOUT_SECONDS": "60",
}


@pytest.fixture(autouse=True)
def test_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Never read the developer's `.env` and pin every setting through the environment."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name, value in TEST_ENV.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    """Replace the OpenAI provider call with a recording fake."""
    fake = FakeProvider()
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", fake)
    return fake


@pytest.fixture
def client() -> Iterator[TestClient]:
    """HTTP client that runs the app lifespan (startup validation included)."""
    with TestClient(app) as test_client:
        yield test_client
