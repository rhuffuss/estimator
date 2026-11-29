"""HTTP contract of the service (the LLM is faked)."""

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.schemas.estimation import MAX_TRANSCRIPTION_CHARS
from app.services import llm_service
from app.services.llm_service import LLMServiceError, LLMTimeoutError
from tests.conftest import REPO_ROOT, VALID_TRANSCRIPTION, FakeProvider

ESTIMATE_URL = "/api/v1/estimate"


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__, "environment": "development"}


def test_swagger_documents_the_estimation_endpoint(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "post" in schema["paths"][ESTIMATE_URL]


def test_estimate_returns_the_generated_estimation(
    client: TestClient, fake_openai: FakeProvider
) -> None:
    response = client.post(ESTIMATE_URL, json={"transcription": VALID_TRANSCRIPTION})

    assert response.status_code == 200
    body = response.json()
    assert body["estimation"].startswith("## Estimación")
    assert body["model"] == "gpt-4o-mini-2024-07-18"
    assert body["provider"] == "openai"
    assert body["usage"] == {"input_tokens": 1800, "output_tokens": 420, "total_tokens": 2220}
    assert body["finish_reason"] == "stop"
    assert isinstance(body["latency_ms"], int)
    assert VALID_TRANSCRIPTION in str(fake_openai.calls[0]["user"])


def test_sample_transcriptions_are_valid_requests(
    client: TestClient, fake_openai: FakeProvider
) -> None:
    for path in sorted((REPO_ROOT / "examples" / "transcripts").glob("*.txt")):
        response = client.post(ESTIMATE_URL, json={"transcription": path.read_text()})
        assert response.status_code == 200, path.name


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"transcription": "demasiado corto"},
        {"transcription": " " * 200},
        {"transcription": "x" * (MAX_TRANSCRIPTION_CHARS + 1)},
        {"transcription": 42},
    ],
    ids=["missing", "too-short", "only-whitespace", "too-long", "not-a-string"],
)
def test_invalid_requests_are_rejected_without_calling_the_llm(
    client: TestClient, fake_openai: FakeProvider, payload: dict
) -> None:
    assert client.post(ESTIMATE_URL, json=payload).status_code == 422
    assert fake_openai.calls == []


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (LLMTimeoutError("OpenAI request timed out"), 504),
        (LLMServiceError("OpenAI request failed: AuthenticationError"), 502),
    ],
)
def test_provider_failures_map_to_gateway_errors_without_leaking_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, error: Exception, status_code: int
) -> None:
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(error=error))

    response = client.post(ESTIMATE_URL, json={"transcription": VALID_TRANSCRIPTION})

    assert response.status_code == status_code
    assert "OpenAI" not in response.json()["detail"]
