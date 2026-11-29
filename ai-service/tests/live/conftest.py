"""Live suite: real LLM calls with the keys of `.env` (or the environment).

Run explicitly with: uv run pytest -m live --no-cov
Every test runs once per provider; a provider without a configured key is skipped.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Provider, Settings, get_settings
from app.main import app

PROVIDERS: tuple[Provider, ...] = ("openai", "anthropic")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Every test under tests/live is a live test."""
    for item in items:
        if "tests/live/" in item.nodeid:
            item.add_marker(pytest.mark.live)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Run every live test against each provider."""
    if "provider" in metafunc.fixturenames:
        metafunc.parametrize("provider", PROVIDERS)


@pytest.fixture
def live_client(provider: Provider, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Client whose requests reach the real `provider`, configured like production (env)."""
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_MODEL", "")  # the provider's default model
    try:
        Settings()
    except ValidationError as exc:
        if f"{provider.upper()}_API_KEY is required" not in str(exc):
            raise  # any other configuration problem must fail, not be skipped
        pytest.skip(f"no API key configured for {provider}")
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:  # the lifespan sees the same settings as the routes
            yield client
    finally:
        get_settings.cache_clear()
