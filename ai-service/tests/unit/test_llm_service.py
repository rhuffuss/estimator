"""Service layer: provider dispatch, SDK adapters and error mapping (SDKs are faked)."""

import logging
from unittest.mock import AsyncMock

import anthropic
import httpx2
import openai
import pytest

from app.config import get_settings
from app.services import llm_service
from app.services.llm_service import (
    LLMCompletion,
    LLMServiceError,
    LLMTimeoutError,
    build_system_prompt,
    generate_estimation,
)
from tests.unit.fakes import (
    ANTHROPIC_USAGE,
    OPENAI_USAGE,
    VALID_TRANSCRIPTION,
    FakeProvider,
    anthropic_message,
    make_completion,
    openai_completion,
    use_fake_anthropic_client,
    use_fake_openai_client,
)

REQUEST = httpx2.Request("POST", "https://llm.test/v1")


def awaited_kwargs(mock: AsyncMock) -> dict[str, object]:
    assert mock.await_args is not None
    return dict(mock.await_args.kwargs)


def use_anthropic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()


# -- generate_estimation ---------------------------------------------------------------------


async def test_generate_estimation_sends_cag_context_and_transcription(
    fake_openai: FakeProvider,
) -> None:
    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    [call] = fake_openai.calls
    assert call.system == build_system_prompt()
    assert VALID_TRANSCRIPTION in call.user
    assert result.provider == "openai"
    assert result.model == "gpt-4o-mini-2024-07-18"
    assert result.usage.total_tokens == 1800 + 420
    assert result.finish_reason == "stop"
    assert result.latency_ms >= 0


async def test_generate_estimation_dispatches_to_the_configured_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_anthropic(monkeypatch)
    fake = FakeProvider()
    monkeypatch.setitem(llm_service._PROVIDERS, "anthropic", fake)

    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    assert len(fake.calls) == 1
    assert result.provider == "anthropic"


@pytest.mark.parametrize("text", ["", "   \n"])
async def test_empty_model_output_is_an_error(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(make_completion(text)))
    with pytest.raises(LLMServiceError, match="empty"):
        await generate_estimation(VALID_TRANSCRIPTION, get_settings())


@pytest.mark.parametrize(
    ("finish_reason", "level"),
    [("length", "WARNING"), ("max_tokens", "WARNING"), ("stop", "INFO"), ("end_turn", "INFO")],
)
async def test_truncated_output_is_logged_as_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    finish_reason: str,
    level: str,
) -> None:
    completion = make_completion("## Estimación: X", finish_reason=finish_reason)
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(completion))
    caplog.set_level(logging.INFO)

    await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    [record] = [r for r in caplog.records if "estimation_generated" in r.getMessage()]
    assert record.levelname == level
    assert VALID_TRANSCRIPTION not in record.getMessage()


async def test_generate_estimation_returns_recomputed_totals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrong = (
        "## Estimación: X\n\n| # | Tarea | Rol | Horas | Coste (EUR) |\n|---|---|---|---:|---:|\n"
        "| 1 | API | Backend | 10 | 550 |\n| 2 | Tests | QA | 10 | 450 |\n\n"
        "- **Total horas:** 25 h\n- **Coste total:** 1.200 EUR\n"
    )
    monkeypatch.setitem(llm_service._PROVIDERS, "openai", FakeProvider(make_completion(wrong)))

    result = await generate_estimation(VALID_TRANSCRIPTION, get_settings())

    assert "- **Total horas:** 20 h" in result.estimation
    assert "- **Coste total:** 1.000 EUR" in result.estimation


def test_provider_data_is_validated_at_the_boundary() -> None:
    with pytest.raises(ValueError, match="input_tokens"):
        LLMCompletion(text="x", model="m", input_tokens=-1, output_tokens=0, finish_reason=None)


# -- OpenAI adapter --------------------------------------------------------------------------


async def test_openai_adapter_builds_system_user_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    create = AsyncMock(return_value=openai_completion())
    client = use_fake_openai_client(monkeypatch, create)

    completion = await llm_service._complete_with_openai("SYS", "USR", get_settings())

    assert client.closed
    kwargs = awaited_kwargs(create)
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
    use_fake_openai_client(monkeypatch, AsyncMock(return_value=openai_completion(content=None)))
    completion = await llm_service._complete_with_openai("S", "U", get_settings())
    assert completion.text == ""


async def test_openai_adapter_tolerates_missing_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    use_fake_openai_client(monkeypatch, AsyncMock(return_value=openai_completion(usage=None)))
    completion = await llm_service._complete_with_openai("S", "U", get_settings())
    assert (completion.input_tokens, completion.output_tokens) == (0, 0)


async def test_openai_adapter_rejects_a_response_without_choices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_fake_openai_client(
        monkeypatch, AsyncMock(return_value=openai_completion(with_choice=False))
    )
    with pytest.raises(LLMServiceError, match="no choices"):
        await llm_service._complete_with_openai("S", "U", get_settings())


async def test_openai_adapter_rejects_invalid_provider_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corrupt = openai_completion(usage={**OPENAI_USAGE, "prompt_tokens": -5})
    use_fake_openai_client(monkeypatch, AsyncMock(return_value=corrupt))
    with pytest.raises(LLMServiceError, match="invalid data"):
        await llm_service._complete_with_openai("S", "U", get_settings())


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
    use_fake_openai_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(expected) as exc_info:
        await llm_service._complete_with_openai("S", "U", get_settings())
    assert exc_info.type is expected  # a 502 must never be reported as a 504 or vice versa


@pytest.mark.parametrize(
    ("error", "diagnostics"),
    [
        (
            openai.NotFoundError(
                "model not found", response=httpx2.Response(404, request=REQUEST), body=None
            ),
            "NotFoundError status=404",
        ),
        (openai.APIConnectionError(request=REQUEST), "APIConnectionError status=None"),
    ],
)
async def test_provider_errors_keep_non_sensitive_diagnostics(
    monkeypatch: pytest.MonkeyPatch, error: Exception, diagnostics: str
) -> None:
    use_fake_openai_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(LLMServiceError, match=diagnostics) as exc_info:
        await llm_service._complete_with_openai("S", "U", get_settings())
    assert exc_info.type is LLMServiceError


# -- Anthropic adapter -----------------------------------------------------------------------


async def test_anthropic_adapter_marks_static_context_as_cacheable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_anthropic(monkeypatch)
    create = AsyncMock(return_value=anthropic_message())
    client = use_fake_anthropic_client(monkeypatch, create)

    completion = await llm_service._complete_with_anthropic("SYS", "USR", get_settings())

    assert client.closed
    kwargs = awaited_kwargs(create)
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["max_tokens"] == 2000
    assert kwargs["system"] == [
        {"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}
    ]
    assert kwargs["messages"] == [{"role": "user", "content": "USR"}]
    assert completion.text == "## Estimación: X"
    assert completion.finish_reason == "end_turn"
    assert (completion.input_tokens, completion.output_tokens) == (1600, 350)


async def test_anthropic_input_tokens_include_cached_prompt_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_anthropic(monkeypatch)
    usage = {
        "input_tokens": 120,
        "output_tokens": 100,
        "cache_creation_input_tokens": 300,
        "cache_read_input_tokens": 2400,
    }
    use_fake_anthropic_client(monkeypatch, AsyncMock(return_value=anthropic_message(usage)))

    completion = await llm_service._complete_with_anthropic("S", "U", get_settings())

    assert completion.input_tokens == 120 + 300 + 2400


async def test_anthropic_adapter_rejects_invalid_provider_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_anthropic(monkeypatch)
    corrupt = anthropic_message({**ANTHROPIC_USAGE, "output_tokens": -1})
    use_fake_anthropic_client(monkeypatch, AsyncMock(return_value=corrupt))
    with pytest.raises(LLMServiceError, match="invalid data"):
        await llm_service._complete_with_anthropic("S", "U", get_settings())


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
    use_anthropic(monkeypatch)
    use_fake_anthropic_client(monkeypatch, AsyncMock(side_effect=error))
    with pytest.raises(expected) as exc_info:
        await llm_service._complete_with_anthropic("S", "U", get_settings())
    assert exc_info.type is expected


# -- SDK clients -----------------------------------------------------------------------------


def test_sdk_clients_get_the_key_timeout_and_bounded_retries() -> None:
    openai_client = llm_service._openai_client("k-openai", 5.0)
    anthropic_client = llm_service._anthropic_client("k-anthropic", 7.0)

    assert (openai_client.api_key, openai_client.timeout) == ("k-openai", 5.0)
    assert (anthropic_client.api_key, anthropic_client.timeout) == ("k-anthropic", 7.0)
    assert openai_client.max_retries == anthropic_client.max_retries == llm_service.MAX_RETRIES
