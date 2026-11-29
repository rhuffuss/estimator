"""Shared fixtures. Tests are hermetic: no real `.env`, no network, no real LLM calls."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services import llm_service
from app.services.llm_service import LLMCompletion

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parent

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

VALID_TRANSCRIPTION = (
    "El cliente necesita una web para reservar clases en su estudio de yoga, con pagos online "
    "y un panel para que los profesores gestionen sus horarios."
)


@pytest.fixture(autouse=True)
def test_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Pin every setting so a developer's `.env` can never leak into the tests."""
    for name, value in TEST_ENV.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeProvider:
    """Stand-in for a provider call; records what it receives."""

    def __init__(self, completion: LLMCompletion | None = None, error: Exception | None = None):
        self.completion = completion or LLMCompletion(
            text="## Estimación: Web de reservas\n\n| # | Tarea | Rol | Horas | Coste (EUR) |",
            model="gpt-4o-mini-2024-07-18",
            input_tokens=1800,
            output_tokens=420,
            finish_reason="stop",
        )
        self.error = error
        self.calls: list[dict[str, object]] = []

    async def __call__(self, system: str, user: str, settings: object) -> LLMCompletion:
        self.calls.append({"system": system, "user": user, "settings": settings})
        if self.error is not None:
            raise self.error
        return self.completion


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider()
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", fake)
    return fake


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:  # runs the lifespan (startup validation)
        yield test_client
