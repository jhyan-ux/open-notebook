"""OPEN_NOTEBOOK_TRANSFORMATION_MAX_TOKENS and the OpenAI-compatible request."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import HumanMessage
from loguru import logger
from pydantic import SecretStr

from open_notebook.config import (
    DEFAULT_TRANSFORMATION_MAX_TOKENS,
    get_transformation_max_tokens,
)
from open_notebook.domain.credential import Credential
from open_notebook.graphs.transformation import run_transformation

_ENV = "OPEN_NOTEBOOK_TRANSFORMATION_MAX_TOKENS"


def _warnings(callback):
    messages: list[str] = []
    sink = logger.add(
        lambda message: messages.append(message.record["message"]), level="WARNING"
    )
    try:
        callback()
    finally:
        logger.remove(sink)
    return messages


class TestGetTransformationMaxTokens:
    def test_default_when_unset(self, monkeypatch):
        monkeypatch.delenv(_ENV, raising=False)

        def read():
            assert get_transformation_max_tokens() == DEFAULT_TRANSFORMATION_MAX_TOKENS
            assert DEFAULT_TRANSFORMATION_MAX_TOKENS == 8192

        assert _warnings(read) == []

    def test_override(self, monkeypatch):
        monkeypatch.setenv(_ENV, " 16384 ")
        assert get_transformation_max_tokens() == 16384

    @pytest.mark.parametrize("raw", ["", "   ", "not-a-number", "8192.5", "0", "-5"])
    def test_invalid_falls_back_with_warning(self, monkeypatch, raw):
        monkeypatch.setenv(_ENV, raw)
        seen: dict[str, int] = {}

        def read() -> None:
            seen["value"] = get_transformation_max_tokens()

        messages = _warnings(read)
        assert seen["value"] == DEFAULT_TRANSFORMATION_MAX_TOKENS
        assert any(_ENV in message for message in messages)


@pytest.mark.asyncio
async def test_run_transformation_passes_configured_limit(monkeypatch):
    monkeypatch.setenv(_ENV, "16384")
    chain = AsyncMock()
    chain.ainvoke.return_value = SimpleNamespace(
        content="Transformed", response_metadata={"finish_reason": "stop"}
    )
    with (
        patch(
            "open_notebook.graphs.transformation.DefaultPrompts.get_instance",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(transformation_instructions=None),
        ),
        patch(
            "open_notebook.graphs.transformation.provision_langchain_model",
            new=AsyncMock(return_value=chain),
        ) as provision,
    ):
        result = await run_transformation(
            {
                "input_text": "Source content",
                "transformation": SimpleNamespace(title="Summary", prompt="Summarize"),
            },
            {"configurable": {"model_id": "model:ark"}},
        )

    assert result == {"output": "Transformed"}
    assert provision.await_args is not None
    assert provision.await_args.kwargs["max_tokens"] == 16384


@pytest.mark.asyncio
async def test_openai_compatible_request_carries_the_limit():
    """provision -> esperanto -> langchain puts the cap on the chat request.

    langchain-openai 1.1.14 renames ``max_tokens`` to ``max_completion_tokens``
    in the payload. Volcengine accepts that field and rejects sending both
    names at once, so the request must carry the configured integer under
    ``max_completion_tokens`` only. Model names such as
    ``deepseek-v4-1-flash-261017`` are not Esperanto reasoning models
    (o1/o3/o4/gpt-5), which is the other place that rename happens.
    """
    from esperanto import LanguageModel

    from open_notebook.ai.models import Model, ModelManager

    credential = Credential(
        name="Ark",
        provider="openai_compatible",
        api_key=SecretStr("test-key"),
        base_url="http://127.0.0.1:9/v1",
    )
    model = Model(
        id="model:ark",
        name="deepseek-v4-1-flash-261017",
        provider="openai_compatible",
        type="language",
        credential="credential:ark",
    )
    with (
        patch.object(Model, "get", AsyncMock(return_value=model)),
        patch.object(Model, "get_credential_obj", AsyncMock(return_value=credential)),
    ):
        language_model = await ModelManager().get_model("model:ark", max_tokens=16384)

    assert isinstance(language_model, LanguageModel)
    langchain_model = language_model.to_langchain()
    payload = langchain_model._get_request_payload([HumanMessage(content="hi")])
    assert payload["model"] == "deepseek-v4-1-flash-261017"
    assert payload["max_completion_tokens"] == 16384
    assert "max_tokens" not in payload


@pytest.mark.asyncio
async def test_chat_uses_the_shared_output_cap(monkeypatch):
    monkeypatch.setenv(_ENV, "16384")
    model = MagicMock()
    model.ainvoke = AsyncMock(return_value=MagicMock(content="hello"))
    from open_notebook.graphs.chat import ThreadState, call_model_with_messages

    state = cast(ThreadState, {"messages": []})
    with patch(
        "open_notebook.graphs.chat.provision_langchain_model",
        new=AsyncMock(return_value=model),
    ) as provision:
        await call_model_with_messages(state, {"configurable": {}})
    assert provision.await_args is not None
    assert provision.await_args.kwargs["max_tokens"] == 16384
    assert provision.await_args.kwargs["streaming"] is True


def test_source_chat_uses_the_shared_output_cap(monkeypatch):
    monkeypatch.setenv(_ENV, "16384")
    model = MagicMock()
    model.invoke.return_value = MagicMock(content="hello")
    from open_notebook.graphs.source_chat import (
        SourceChatState,
        call_model_with_source_context,
    )

    state = cast(SourceChatState, {"source_id": "source:1", "messages": []})
    with (
        patch(
            "open_notebook.graphs.source_chat.build_source_context",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "open_notebook.graphs.source_chat.provision_langchain_model",
            new=AsyncMock(return_value=model),
        ) as provision,
    ):
        call_model_with_source_context(state, {"configurable": {}})
    assert provision.await_args is not None
    assert provision.await_args.kwargs["max_tokens"] == 16384


@pytest.mark.asyncio
async def test_pattern_prompt_uses_the_shared_output_cap(monkeypatch):
    monkeypatch.setenv(_ENV, "16384")
    model = MagicMock()
    model.ainvoke = AsyncMock(return_value=MagicMock(content="pattern"))
    from open_notebook.graphs.prompt import call_model

    with patch(
        "open_notebook.graphs.prompt.provision_langchain_model",
        new=AsyncMock(return_value=model),
    ) as provision:
        result = await call_model(
            {"prompt": "summarize", "parser": None, "input_text": "notes"},
            {"configurable": {}},
        )
    assert result == {"output": "pattern"}
    assert provision.await_args is not None
    assert provision.await_args.kwargs["max_tokens"] == 16384
