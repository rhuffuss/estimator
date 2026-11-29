"""Test doubles and sample data for the hermetic unit suite."""

from types import SimpleNamespace
from typing import Self
from unittest.mock import AsyncMock

import pytest
from anthropic.types import Message
from openai.types.chat import ChatCompletion

from app.config import Settings
from app.services import llm_service
from app.services.llm_service import LLMCompletion

VALID_TRANSCRIPTION = (
    "El cliente necesita una web para reservar clases en su estudio de yoga, con pagos online "
    "y un panel para que los profesores gestionen sus horarios."
)

DEFAULT_COMPLETION = LLMCompletion(
    text="## Estimación: Web de reservas\n\n| # | Tarea | Rol | Horas | Coste (EUR) |",
    model="gpt-4o-mini-2024-07-18",
    input_tokens=1800,
    output_tokens=420,
    finish_reason="stop",
)

OPENAI_USAGE = {"prompt_tokens": 1500, "completion_tokens": 300, "total_tokens": 1800}
ANTHROPIC_USAGE = {"input_tokens": 1600, "output_tokens": 350}


def make_completion(text: str, finish_reason: str | None = "stop") -> LLMCompletion:
    """Build a completion with the given text and neutral metadata."""
    return LLMCompletion(
        text=text, model="m", input_tokens=1, output_tokens=1, finish_reason=finish_reason
    )


# -- Provider-level fake (replaces a whole provider call) ------------------------------------


class ProviderCall:
    """Arguments received by a provider call."""

    def __init__(self, system: str, user: str, settings: Settings) -> None:
        self.system = system
        self.user = user
        self.settings = settings


class FakeProvider:
    """Stand-in for a provider call that records what it receives."""

    def __init__(
        self, completion: LLMCompletion = DEFAULT_COMPLETION, error: Exception | None = None
    ) -> None:
        self.completion = completion
        self.error = error
        self.calls: list[ProviderCall] = []

    async def __call__(self, system: str, user: str, settings: Settings) -> LLMCompletion:
        self.calls.append(ProviderCall(system, user, settings))
        if self.error is not None:
            raise self.error
        return self.completion


# -- SDK-level fakes (real SDK response types, fake transport) --------------------------------


def openai_completion(
    content: str | None = "## Estimación: X",
    *,
    usage: dict[str, int] | None = OPENAI_USAGE,
    with_choice: bool = True,
) -> ChatCompletion:
    """A real `ChatCompletion` as the OpenAI SDK would return it."""
    choice = {
        "index": 0,
        "finish_reason": "stop",
        "message": {"role": "assistant", "content": content},
    }
    return ChatCompletion.model_validate(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-4o-mini-2024-07-18",
            "choices": [choice] if with_choice else [],
            "usage": usage,
        }
    )


def anthropic_message(usage: dict[str, int] = ANTHROPIC_USAGE) -> Message:
    """A real `Message` as the Anthropic SDK would return it."""
    return Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-4-5-20251001",
            "content": [{"type": "text", "text": "## Estimación: X"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": usage,
        }
    )


class FakeSDKClient(SimpleNamespace):
    """Async-context-manager stand-in for an SDK client; records whether it was closed."""

    closed = False

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        self.closed = True


def use_fake_openai_client(monkeypatch: pytest.MonkeyPatch, create: AsyncMock) -> FakeSDKClient:
    """Make the OpenAI adapter talk to a fake client whose `create` is `create`."""
    client = FakeSDKClient(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def factory(api_key: str, timeout: float) -> FakeSDKClient:
        assert (api_key, timeout) == ("sk-test-openai", 60.0)
        return client

    monkeypatch.setattr(llm_service, "_openai_client", factory)
    return client


def use_fake_anthropic_client(monkeypatch: pytest.MonkeyPatch, create: AsyncMock) -> FakeSDKClient:
    """Make the Anthropic adapter talk to a fake client whose `create` is `create`."""
    client = FakeSDKClient(messages=SimpleNamespace(create=create))

    def factory(api_key: str, timeout: float) -> FakeSDKClient:
        assert (api_key, timeout) == ("sk-test-anthropic", 60.0)
        return client

    monkeypatch.setattr(llm_service, "_anthropic_client", factory)
    return client
