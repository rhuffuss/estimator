"""Service layer: provider dispatch, SDK adapters and error mapping (SDKs are faked)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import anthropic
import httpx2
import openai
import pytest
from anthropic.types import Message
from openai.types.chat import ChatCompletion

from app.config import get_settings
from app.services import llm_service
from app.services.llm_service import (
    LLMCompletion,
    LLMServiceError,
    LLMTimeoutError,
    build_system_prompt,
    generate_estimation,
)
from tests.conftest import VALID_TRANSCRIPTION, FakeProvider

REQUEST = httpx2.Request("POST", "https://llm.test/v1")


def openai_completion(content: str | None = "## Estimación: X", finish: str = "stop"):
    return ChatCompletion.model_validate(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-4o-mini-2024-07-18",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {"prompt_tokens": 1500, "completion_tokens": 300, "total_tokens": 1800},
        }
    )


def anthropic_message(
    text: str = "## Estimación: X", stop: str = "end_turn", usage: dict | None = None
) -> Message:
    return Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-4-5-20251001",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": usage or {"input_tokens": 1600, "output_tokens": 350},
        }
    )


def fake_openai_client(monkeypatch: pytest.MonkeyPatch, create: AsyncMock) -> None:
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm_service, "_openai_client", lambda api_key, timeout: client)


def fake_anthropic_client(monkeypatch: pytest.MonkeyPatch, create: AsyncMock) -> None:
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(llm_service, "_anthropic_client", lambda api_key, timeout: client)


# -- generate_estimation ---------------------------------------------------------------------


async def test_generate_estimation_sends_cag_context_and_transcription(
    fake_openai: FakeProvider,
) -> None:
    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    [call] = fake_openai.calls
    assert call["system"] == build_system_prompt()
    assert VALID_TRANSCRIPTION in str(call["user"])
    assert result.provider == "openai"
    assert result.model == "gpt-4o-mini-2024-07-18"
    assert result.usage.total_tokens == 1800 + 420
    assert result.finish_reason == "stop"
    assert result.latency_ms >= 0


async def test_generate_estimation_dispatches_to_the_configured_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()
    fake = FakeProvider()
    monkeypatch.setitem(llm_service._PROVIDERS, "anthropic", fake)

    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    assert len(fake.calls) == 1
    assert result.provider == "anthropic"


@pytest.mark.parametrize("text", ["", "   \n"])
async def test_empty_model_output_is_an_error(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    empty = LLMCompletion(
        text=text, model="m", input_tokens=1, output_tokens=0, finish_reason="stop"
    )
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(completion=empty))
    with pytest.raises(LLMServiceError):
        await generate_estimation(VALID_TRANSCRIPTION, get_settings())


# -- OpenAI adapter --------------------------------------------------------------------------


async def test_openai_adapter_builds_system_user_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    create = AsyncMock(return_value=openai_completion())
    fake_openai_client(monkeypatch, create)

    completion = await llm_service._complete_with_openai("SYS", "USR", get_settings())

    kwargs = create.await_args.kwargs
    assert kwargs["model"] == "gpt-4o-mini"
    assert kwargs["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USR"},
    ]
    assert kwargs["max_completion_tokens"] == 2000
    assert completion == LLMCompletion(
        text="## Estimación: X",
        model="gpt-4o-mini-2024-07-18",
        input_tokens=1500,
        output_tokens=300,
        finish_reason="stop",
    )


async def test_openai_adapter_tolerates_null_content(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_openai_client(monkeypatch, AsyncMock(return_value=openai_completion(content=None)))
    completion = await llm_service._complete_with_openai("S", "U", get_settings())
    assert completion.text == ""


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (openai.APITimeoutError(request=REQUEST), LLMTimeoutError),
        (openai.APIConnectionError(request=REQUEST), LLMServiceError),
        (
            openai.RateLimitError(
                "slow down", response=httpx2.Response(429, request=REQUEST), body=None
            ),
            LLMServiceError,
        ),
    ],
)
async def test_openai_errors_are_mapped(
    monkeypatch: pytest.MonkeyPatch, error: Exception, expected: type[Exception]
) -> None:
    fake_openai_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(expected):
        await llm_service._complete_with_openai("S", "U", get_settings())


# -- Anthropic adapter -----------------------------------------------------------------------


async def test_anthropic_adapter_marks_static_context_as_cacheable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()
    create = AsyncMock(return_value=anthropic_message())
    fake_anthropic_client(monkeypatch, create)

    completion = await llm_service._complete_with_anthropic("SYS", "USR", get_settings())

    kwargs = create.await_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["max_tokens"] == 2000
    assert kwargs["system"] == [
        {"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}
    ]
    assert kwargs["messages"] == [{"role": "user", "content": "USR"}]
    assert completion.text == "## Estimación: X"
    assert completion.finish_reason == "end_turn"
    assert (completion.input_tokens, completion.output_tokens) == (1600, 350)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (anthropic.APITimeoutError(request=REQUEST), LLMTimeoutError),
        (
            anthropic.InternalServerError(
                "boom", response=httpx2.Response(500, request=REQUEST), body=None
            ),
            LLMServiceError,
        ),
    ],
)
async def test_anthropic_errors_are_mapped(
    monkeypatch: pytest.MonkeyPatch, error: Exception, expected: type[Exception]
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()
    fake_anthropic_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(expected):
        await llm_service._complete_with_anthropic("S", "U", get_settings())


async def test_anthropic_input_tokens_include_cached_prompt_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()
    usage = {
        "input_tokens": 120,
        "output_tokens": 100,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 2400,
    }
    fake_anthropic_client(monkeypatch, AsyncMock(return_value=anthropic_message(usage=usage)))

    completion = await llm_service._complete_with_anthropic("S", "U", get_settings())

    assert completion.input_tokens == 2520


def test_sdk_clients_use_a_bounded_number_of_retries() -> None:
    assert llm_service._openai_client("k", 5.0).max_retries == llm_service.MAX_RETRIES
    assert llm_service._anthropic_client("k", 5.0).max_retries == llm_service.MAX_RETRIES


async def test_provider_errors_keep_non_sensitive_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = openai.NotFoundError(
        "model not found", response=httpx2.Response(404, request=REQUEST), body=None
    )
    fake_openai_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(LLMServiceError, match="NotFoundError status=404"):
        await llm_service._complete_with_openai("S", "U", get_settings())


async def test_generate_estimation_returns_recomputed_totals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrong = (
        "## Estimación: X\n\n| # | Tarea | Rol | Horas | Coste (EUR) |\n|---|---|---|---:|---:|\n"
        "| 1 | API | Backend | 10 | 550 |\n| 2 | Tests | QA | 10 | 450 |\n\n"
        "- **Total horas:** 25 h\n- **Coste total:** 1.200 EUR\n"
    )
    completion = LLMCompletion(
        text=wrong, model="m", input_tokens=1, output_tokens=1, finish_reason="stop"
    )
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(completion=completion))

    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    assert "- **Total horas:** 20 h" in result.estimation
    assert "- **Coste total:** 1.000 EUR" in result.estimation
