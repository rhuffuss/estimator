"""HTTP contract of the service (the LLM is faked). Responses are parsed with Pydantic."""

import logging
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app import __version__
from app.main import HealthResponse, app
from app.schemas.estimation import (
    MAX_TRANSCRIPTION_CHARS,
    ErrorResponse,
    EstimationResponse,
    TokenUsage,
)
from app.services import llm_service
from app.services.llm_service import LLMServiceError, LLMTimeoutError
from tests.paths import SAMPLE_TRANSCRIPTS_DIR
from tests.unit.fakes import (
    OPENAI_USAGE,
    VALID_TRANSCRIPTION,
    FakeProvider,
    openai_completion,
    use_fake_openai_client,
)

ESTIMATE_URL = "/api/v1/estimate"


class _MediaType(BaseModel):
    schema_: dict[str, str] = Field(default_factory=dict, alias="schema")


class _Response(BaseModel):
    content: dict[str, _MediaType] = {}


class _Operation(BaseModel):
    responses: dict[str, _Response]


class _OpenAPI(BaseModel):
    """The slice of the OpenAPI document these tests inspect."""

    paths: dict[str, dict[str, _Operation]]


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert HealthResponse.model_validate_json(response.content) == HealthResponse(
        status="ok", version=__version__, environment="development"
    )


def test_swagger_documents_the_estimation_endpoint(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    spec = _OpenAPI.model_validate_json(client.get("/openapi.json").content)
    responses = spec.paths[ESTIMATE_URL]["post"].responses
    assert {"200", "422", "502", "504"} <= set(responses)
    for code in ("502", "504"):
        error_schema = responses[code].content["application/json"].schema_
        assert error_schema == {"$ref": "#/components/schemas/ErrorResponse"}


def test_estimate_returns_the_generated_estimation(
    client: TestClient, fake_openai: FakeProvider
) -> None:
    response = client.post(ESTIMATE_URL, json={"transcription": VALID_TRANSCRIPTION})

    assert response.status_code == 200
    body = EstimationResponse.model_validate_json(response.content)
    assert body.estimation.startswith("## Estimación")
    assert body.model == "gpt-4o-mini-2024-07-18"
    assert body.provider == "openai"
    assert body.usage == TokenUsage(input_tokens=1800, output_tokens=420, total_tokens=2220)
    assert body.finish_reason == "stop"
    assert VALID_TRANSCRIPTION in fake_openai.calls[0].user


@pytest.mark.usefixtures("fake_openai")
def test_sample_transcriptions_are_valid_requests(client: TestClient) -> None:
    samples = sorted(SAMPLE_TRANSCRIPTS_DIR.glob("*.txt"))
    assert len(samples) >= 1
    for path in samples:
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
        {"transcription": VALID_TRANSCRIPTION, "unexpected": "field"},
    ],
    ids=["missing", "too-short", "only-whitespace", "too-long", "not-a-string", "extra-field"],
)
def test_invalid_requests_are_rejected_without_calling_the_llm(
    client: TestClient, fake_openai: FakeProvider, payload: dict[str, object]
) -> None:
    assert client.post(ESTIMATE_URL, json=payload).status_code == 422
    assert fake_openai.calls == []


GENERIC_502 = "The LLM provider could not generate the estimation."


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (
            LLMTimeoutError("OpenAI request timed out"),
            504,
            "The LLM provider timed out. Please try again.",
        ),
        (LLMServiceError("OpenAI request failed: AuthenticationError"), 502, GENERIC_502),
    ],
)
def test_provider_failures_map_to_gateway_errors_without_leaking_details(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    status_code: int,
    detail: str,
) -> None:
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(error=error))

    response = client.post(ESTIMATE_URL, json={"transcription": VALID_TRANSCRIPTION})

    assert response.status_code == status_code
    assert ErrorResponse.model_validate_json(response.content) == ErrorResponse(detail=detail)


def test_invalid_provider_data_is_a_502_not_a_500(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    corrupt = openai_completion(usage={**OPENAI_USAGE, "prompt_tokens": -5})
    use_fake_openai_client(monkeypatch, AsyncMock(return_value=corrupt))

    response = client.post(ESTIMATE_URL, json={"transcription": VALID_TRANSCRIPTION})

    assert response.status_code == 502
    assert ErrorResponse.model_validate_json(response.content) == ErrorResponse(detail=GENERIC_502)


def test_debug_logging_never_reaches_sdk_and_http_loggers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    with TestClient(app):  # the lifespan configures logging from the settings
        pass
    assert logging.getLogger().level == logging.DEBUG
    for name in ("openai", "anthropic", "httpx2", "httpcore2"):
        assert logging.getLogger(name).level == logging.INFO, name
