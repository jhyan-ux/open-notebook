"""Article drafts are the model's own text, saved as a source insight.

The Article Draft prompt decides the shape. This module no longer asks for
JSON, retries tags, or writes front matter.
"""

import asyncio
from datetime import datetime, timezone
from http.client import RemoteDisconnected
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from surreal_commands import ExecutionContext
from surreal_commands.core.registry import registry
from surreal_commands.core.retry import build_async_retry_instance

import commands  # noqa: F401  -- registers generate_article
from commands.article_commands import (
    GenerateArticleInput,
    GenerateArticleMessage,
    generate_article_command,
)
from open_notebook.articles import (
    ARTICLE_TRANSPORT_ERRORS,
    ConversationTurn,
    article_today,
    conversation_for_article,
    generate_source_article,
    persist_article_insight,
    resolve_article_transformation,
)
from open_notebook.config import get_transformation_max_tokens
from open_notebook.domain.notebook import Note, Source, SourceInsight
from open_notebook.exceptions import (
    ConfigurationError,
    IncompleteGenerationError,
    InvalidInputError,
    NotFoundError,
)

ARTICLE = "---\ntitle: 花园\npublish: true\ntag: 硬件, 产品\n---\n# 标题\n\n正文\n"


def _model_message(text: str = ARTICLE, finish: str = "stop") -> AIMessage:
    return AIMessage(content=text, response_metadata={"finish_reason": finish})


class RecordingModel:
    """Stand-in for the LangChain model. Records stream and invoke calls."""

    def __init__(self, message: AIMessage | None = None):
        self.message = message if message is not None else _model_message()
        self.calls: list[dict] = []
        self.extra_body = None
        self.reject_effort = False
        self.hang = False
        self.error: BaseException | None = None
        self._extra = None

    def bind(self, **kwargs):
        bound = RecordingModel(self.message)
        bound.calls = self.calls
        bound.extra_body = self.extra_body
        bound.reject_effort = self.reject_effort
        bound.hang = self.hang
        bound.error = self.error
        bound._extra = kwargs.get("extra_body")
        return bound

    async def _record(self, method: str, messages, kwargs):
        self.calls.append(
            {
                "method": method,
                "messages": messages,
                "extra": self._extra,
                "kwargs": kwargs,
            }
        )
        if self.reject_effort and self._extra and "reasoning_effort" in self._extra:
            raise RuntimeError(
                "Error code: 400 - {'error': {'message': "
                "'reasoning_effort is not supported'}}"
            )
        if self.hang:
            await asyncio.sleep(30)
        if self.error is not None:
            raise self.error

    async def astream(self, messages, **kwargs):
        await self._record("astream", messages, kwargs)
        yield self.message

    async def ainvoke(self, messages, **kwargs):
        await self._record("ainvoke", messages, kwargs)
        return self.message


@pytest.fixture(autouse=True)
def _clear_article_transformation_env(monkeypatch):
    monkeypatch.delenv("ARTICLE_TRANSFORMATION", raising=False)
    monkeypatch.delenv("ARTICLE_LLM_STREAM", raising=False)
    monkeypatch.delenv("ARTICLE_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("ARTICLE_LLM_TIMEOUT_SECONDS", raising=False)


def _transformation():
    return SimpleNamespace(
        id="transformation:article",
        name="Article Draft",
        title="文章草稿",
        prompt="TRANSFORMATION_PROMPT",
        model_id="model:article",
    )


@pytest.fixture
def article_call():
    source = Source(id="source:memo", title="语音", full_text="memo about hardware")
    chain = RecordingModel()
    saved: dict = {}

    async def save(source_id, insight_type, content, command_id=None):
        saved["source_id"] = source_id
        saved["insight_type"] = insight_type
        saved["content"] = content
        saved["command_id"] = command_id
        return "source_insight:art"

    with (
        patch(
            "open_notebook.articles.DefaultPrompts.get_instance",
            new=AsyncMock(
                return_value=SimpleNamespace(
                    transformation_instructions="DEFAULT_PROMPT"
                )
            ),
        ),
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(return_value=chain),
        ) as provision,
        patch(
            "open_notebook.articles.persist_article_insight",
            new=AsyncMock(side_effect=save),
        ) as persist,
    ):
        yield SimpleNamespace(
            source=source,
            chain=chain,
            provision=provision,
            persist=persist,
            saved=saved,
        )


def test_shanghai_date_crosses_the_utc_evening():
    # 16:30 UTC is already the next calendar day in Asia/Shanghai.
    moment = datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)
    assert article_today(moment) == "今天日期（Asia/Shanghai）：2026-12-08 星期二"
    naive = datetime(2026, 12, 8, 9, 0)
    assert article_today(naive) == "今天日期（Asia/Shanghai）：2026-12-08 星期二"


@pytest.mark.asyncio
async def test_generate_saves_the_model_text_unchanged(article_call):
    # Frozen so the prompt date does not follow the clock. The saved text
    # is still only what the model returned.
    moment = datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)
    result = await generate_source_article(
        article_call.source,
        messages=[
            ConversationTurn(role="human", content="我想强调硬件"),
            ConversationTurn(role="ai", content="硬件是判断的核心"),
        ],
        instructions="更短一点",
        transformation=_transformation(),
        now=moment,
    )

    assert result.insight_id == "source_insight:art"
    assert result.insight_type == "文章草稿"
    assert result.title == "花园"
    assert result.content == ARTICLE.strip()
    assert article_call.saved["content"] == ARTICLE.strip()
    assert "publish: true" in article_call.saved["content"]
    assert "tag: 硬件, 产品" in article_call.saved["content"]
    assert "# 标题" in article_call.saved["content"]
    assert "pinned:" not in article_call.saved["content"]
    assert "date:" not in article_call.saved["content"]
    assert article_call.saved["insight_type"] == "文章草稿"
    assert article_call.saved["source_id"] == "source:memo"

    assert len(article_call.chain.calls) == 1
    call = article_call.chain.calls[0]
    assert call["method"] == "astream"
    assert call["extra"] == {"reasoning_effort": "medium"}
    system = call["messages"][0].content
    human = call["messages"][1].content
    assert system.strip().startswith("今天日期（Asia/Shanghai）：2026-12-08 星期二")
    assert "DEFAULT_PROMPT\n\nTRANSFORMATION_PROMPT" in system
    assert system.index("今天日期") < system.index("DEFAULT_PROMPT")
    assert "2026-12-08" not in result.content
    assert "JSON" not in system
    assert "ARTICLE FIELDS" not in system
    assert "# SOURCE" in human
    assert "memo about hardware" in human
    assert "# CONVERSATION" in human
    assert "User: 我想强调硬件" in human
    assert "Assistant: 硬件是判断的核心" in human
    assert "# EXTRA INSTRUCTIONS" in human
    assert "更短一点" in human
    assert "# RETRY" not in human
    article_call.provision.assert_awaited_once()
    assert article_call.provision.await_args.args[1] == "model:article"
    assert article_call.provision.await_args.args[2] == "transformation"
    assert (
        article_call.provision.await_args.kwargs.get("max_tokens")
        == get_transformation_max_tokens()
        == 8192
    )
    assert "structured" not in article_call.provision.await_args.kwargs
    assert len(article_call.chain.calls) == 1


@pytest.mark.asyncio
async def test_article_uses_the_shared_output_cap(article_call, monkeypatch):
    monkeypatch.setenv("OPEN_NOTEBOOK_TRANSFORMATION_MAX_TOKENS", "16384")
    await generate_source_article(article_call.source, transformation=_transformation())
    assert article_call.provision.await_args.kwargs.get("max_tokens") == 16384


@pytest.mark.asyncio
async def test_thinking_blocks_are_dropped_and_the_article_is_kept(article_call):
    article_call.chain.message = _model_message("<think>hidden</think>\n" + ARTICLE)
    result = await generate_source_article(
        article_call.source, transformation=_transformation()
    )
    assert "<think>" not in result.content
    assert result.content.startswith("---\n")
    assert result.title == "花园"
    assert len(article_call.chain.calls) == 1


@pytest.mark.asyncio
async def test_truncated_output_is_not_saved(article_call):
    article_call.chain.message = _model_message(finish="length")
    with pytest.raises(IncompleteGenerationError, match="output limit"):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )
    article_call.persist.assert_not_awaited()
    assert len(article_call.chain.calls) == 1


@pytest.mark.asyncio
async def test_empty_output_is_not_saved(article_call):
    article_call.chain.message = _model_message("  \n")
    with pytest.raises(IncompleteGenerationError, match="empty article"):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )
    article_call.persist.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_source_does_not_call_the_model(article_call):
    article_call.source.full_text = "  "
    with pytest.raises(InvalidInputError, match="no text content"):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )
    assert article_call.chain.calls == []
    article_call.persist.assert_not_awaited()


@pytest.mark.asyncio
async def test_resolve_transformation_by_name_title_and_id(monkeypatch):
    item = SimpleNamespace(
        id="transformation:f0nxapvr4lfmx3sjkkt4",
        name="Article Draft",
        title="文章草稿",
        prompt="write",
        model_id=None,
    )
    monkeypatch.delenv("ARTICLE_TRANSFORMATION", raising=False)
    with patch(
        "open_notebook.articles.Transformation.get_all",
        new=AsyncMock(return_value=[item]),
    ):
        assert await resolve_article_transformation() is item
        assert await resolve_article_transformation("文章草稿") is item

    with patch(
        "open_notebook.articles.Transformation.get",
        new=AsyncMock(return_value=item),
    ) as get_by_id:
        found = await resolve_article_transformation(
            "transformation:f0nxapvr4lfmx3sjkkt4"
        )
    assert found is item
    get_by_id.assert_awaited_once_with("transformation:f0nxapvr4lfmx3sjkkt4")


@pytest.mark.asyncio
async def test_missing_transformation_is_a_configuration_error():
    with (
        patch(
            "open_notebook.articles.Transformation.get_all",
            new=AsyncMock(return_value=[]),
        ),
        pytest.raises(ConfigurationError, match="Article Draft"),
    ):
        await resolve_article_transformation("Article Draft")

    with (
        patch(
            "open_notebook.articles.Transformation.get",
            new=AsyncMock(side_effect=NotFoundError("missing")),
        ),
        pytest.raises(ConfigurationError, match="transformation:missing"),
    ):
        await resolve_article_transformation("transformation:missing")


@pytest.mark.asyncio
async def test_session_messages_are_read_when_the_job_runs():
    state = MagicMock()
    state.values = {
        "messages": [
            HumanMessage(content="我想强调硬件"),
            AIMessage(content="好"),
        ]
    }
    with (
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[{"id": "refers_to:1"}]),
        ),
        patch(
            "open_notebook.graphs.source_chat.source_chat_graph.get_state",
            return_value=state,
        ),
    ):
        turns = await conversation_for_article("memo", session_id="chat_session:one")

    assert [turn.content for turn in turns] == ["我想强调硬件", "好"]
    assert [turn.role for turn in turns] == ["human", "ai"]


@pytest.mark.asyncio
async def test_a_session_for_another_source_is_not_read():
    with (
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[]),
        ),
        pytest.raises(NotFoundError, match="Session not found"),
    ):
        await conversation_for_article("source:memo", session_id="chat_session:other")


@pytest.mark.asyncio
async def test_persist_writes_the_model_text_and_queues_embedding():
    content = ARTICLE.strip()
    with (
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[{"id": "source_insight:art"}]),
        ) as query,
        patch("open_notebook.articles.submit_command") as submit,
    ):
        insight_id = await persist_article_insight("source:memo", "文章草稿", content)

    assert insight_id == "source_insight:art"
    saved_call = query.await_args
    assert saved_call is not None
    params = saved_call.args[1]
    assert params["insight_type"] == "文章草稿"
    assert params["content"] == content
    assert params["command_id"] is None
    assert "command_id" in saved_call.args[0]
    assert "CREATE source_insight" in saved_call.args[0]
    submit.assert_called_once_with(
        "open_notebook",
        "embed_insight",
        {"insight_id": "source_insight:art"},
    )


@pytest.mark.asyncio
async def test_insight_saved_as_note_keeps_front_matter_and_uses_the_title():
    insight = SourceInsight(
        id="source_insight:art",
        insight_type="文章草稿",
        content=ARTICLE.strip(),
    )
    source = Source(id="source:memo", title="语音")
    with (
        patch.object(SourceInsight, "get_source", new=AsyncMock(return_value=source)),
        patch.object(Note, "save", new=AsyncMock()),
        patch.object(Note, "add_to_notebook", new=AsyncMock()) as add,
    ):
        note = await insight.save_as_note("notebook:site")

    assert note.title == "花园"
    assert note.content == ARTICLE.strip()
    assert note.content.startswith("---\n")
    assert note.note_type == "ai"
    add.assert_awaited_once_with("notebook:site")


def test_generate_article_is_registered_and_retries_at_most_once():
    item = registry.get_command("open_notebook", "generate_article")
    assert item is not None
    config = item.retry_config
    assert config is not None
    assert config.max_attempts == 2
    for permanent in (
        ValueError,
        ConfigurationError,
        InvalidInputError,
        IncompleteGenerationError,
        TimeoutError,
        httpx.ReadTimeout,
        httpx.RemoteProtocolError,
        RemoteDisconnected,
    ):
        assert permanent in config.stop_on
    assert set(ARTICLE_TRANSPORT_ERRORS) <= set(config.stop_on)


async def _attempts(exc: BaseException) -> int:
    item = registry.get_command("open_notebook", "generate_article")
    assert item is not None and item.retry_config is not None
    config = item.retry_config.model_copy(
        update={"wait_strategy": "fixed", "wait_time": 0, "wait_min": 0, "wait_max": 0}
    )
    attempts = 0
    retrying = build_async_retry_instance(config)
    with pytest.raises(type(exc)):
        async for attempt in retrying:
            with attempt:
                attempts += 1
                raise exc
    return attempts


@pytest.mark.asyncio
async def test_timeouts_and_dropped_connections_are_not_retried():
    assert await _attempts(TimeoutError("The model did not finish")) == 1
    assert await _attempts(httpx.ReadTimeout("timed out")) == 1
    assert (
        await _attempts(
            httpx.RemoteProtocolError("Remote end closed connection without response")
        )
        == 1
    )
    assert (
        await _attempts(
            RemoteDisconnected("Remote end closed connection without response")
        )
        == 1
    )
    assert await _attempts(RuntimeError("temporary database conflict")) == 2


@pytest.mark.asyncio
async def test_request_reasoning_effort_overrides_the_env(article_call, monkeypatch):
    monkeypatch.setenv("ARTICLE_REASONING_EFFORT", "high")
    await generate_source_article(
        article_call.source,
        transformation=_transformation(),
        reasoning_effort="xhigh",
    )
    assert article_call.chain.calls[0]["extra"]["reasoning_effort"] == "xhigh"


@pytest.mark.asyncio
async def test_blank_reasoning_env_sends_nothing(article_call, monkeypatch):
    monkeypatch.setenv("ARTICLE_REASONING_EFFORT", "  ")
    await generate_source_article(article_call.source, transformation=_transformation())
    assert article_call.chain.calls[0]["extra"] is None


@pytest.mark.asyncio
async def test_invalid_reasoning_effort_is_rejected_before_the_model(article_call):
    with pytest.raises(InvalidInputError, match="reasoning_effort"):
        await generate_source_article(
            article_call.source,
            transformation=_transformation(),
            reasoning_effort="turbo",
        )
    assert article_call.chain.calls == []


@pytest.mark.asyncio
async def test_stream_can_be_turned_off(article_call, monkeypatch):
    monkeypatch.setenv("ARTICLE_LLM_STREAM", "false")
    await generate_source_article(article_call.source, transformation=_transformation())
    assert article_call.chain.calls[0]["method"] == "ainvoke"


@pytest.mark.asyncio
async def test_rejected_reasoning_effort_is_retried_without_it(article_call):
    article_call.chain.reject_effort = True
    result = await generate_source_article(
        article_call.source, transformation=_transformation()
    )
    assert result.title == "花园"
    assert len(article_call.chain.calls) == 2
    assert "reasoning_effort" in article_call.chain.calls[0]["extra"]
    assert article_call.chain.calls[1]["extra"] is None


@pytest.mark.asyncio
async def test_hung_model_call_fails_with_a_timeout(article_call, monkeypatch):
    monkeypatch.setenv("ARTICLE_LLM_TIMEOUT_SECONDS", "0.05")
    article_call.chain.hang = True
    with pytest.raises(TimeoutError, match="did not finish"):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )
    article_call.persist.assert_not_awaited()


@pytest.mark.asyncio
async def test_read_timeout_is_not_wrapped(article_call):
    article_call.chain.error = httpx.ReadTimeout("The read operation timed out")
    with pytest.raises(httpx.ReadTimeout):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )


@pytest.mark.asyncio
async def test_wrapped_disconnect_fails_as_the_transport_error(article_call):
    try:
        raise httpx.RemoteProtocolError("Remote end closed connection without response")
    except httpx.RemoteProtocolError as inner:
        article_call.chain.error = RuntimeError("connection dropped")
        article_call.chain.error.__cause__ = inner
    with pytest.raises(httpx.RemoteProtocolError):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )


@pytest.mark.asyncio
async def test_saved_insight_for_this_command_is_not_written_again(article_call):
    row = {
        "id": "source_insight:art",
        "content": ARTICLE.strip(),
        "insight_type": "文章草稿",
    }
    with patch(
        "open_notebook.articles.repo_query",
        new=AsyncMock(return_value=[row]),
    ):
        result = await generate_source_article(
            article_call.source,
            transformation=_transformation(),
            command_id="command:1",
        )
    assert result.insight_id == "source_insight:art"
    assert result.content == ARTICLE.strip()
    assert result.title == "花园"
    assert article_call.chain.calls == []
    article_call.persist.assert_not_awaited()
    article_call.provision.assert_not_awaited()


def test_chat_openai_payload_carries_reasoning_effort():
    # Esperanto's to_langchain() returns ChatOpenAI and does not forward
    # extra_body. Binding it puts reasoning_effort where the OpenAI SDK
    # merges extra_body into the top-level chat-completions JSON.
    model = ChatOpenAI(
        model="grok-4.7",
        api_key="test",
        base_url="https://api.x.ai/v1",
        use_responses_api=False,
    )
    payload = model._get_request_payload(
        [SystemMessage(content="s"), HumanMessage(content="h")],
        extra_body={"reasoning_effort": "medium"},
        timeout=600,
    )
    assert payload["extra_body"] == {"reasoning_effort": "medium"}
    assert payload["timeout"] == 600
    assert "reasoning" not in payload
    assert model._use_responses_api(payload) is False


@pytest.mark.asyncio
async def test_command_reuses_an_insight_saved_for_the_same_job():
    source = Source(id="source:memo", title="语音", full_text="memo")
    chain = RecordingModel()
    row = {
        "id": "source_insight:art",
        "content": ARTICLE.strip(),
        "insight_type": "文章草稿",
    }
    with (
        patch(
            "commands.article_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(return_value=chain),
        ) as provision,
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[row]),
        ),
    ):
        output = await generate_article_command(
            GenerateArticleInput(
                source_id="source:memo",
                execution_context=ExecutionContext(
                    command_id="command:1",
                    execution_started_at=datetime.now(timezone.utc),
                    app_name="open_notebook",
                    command_name="generate_article",
                ),
            )
        )
    assert output.success is True
    assert output.insight_id == "source_insight:art"
    assert output.title == "花园"
    provision.assert_not_awaited()
    assert chain.calls == []


@pytest.mark.asyncio
async def test_command_runs_the_model_and_saves_the_insight():
    source = Source(id="source:memo", title="语音", full_text="memo about hardware")
    chain = RecordingModel()
    with (
        patch(
            "commands.article_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch(
            "open_notebook.articles.DefaultPrompts.get_instance",
            new=AsyncMock(
                return_value=SimpleNamespace(transformation_instructions="DEFAULT")
            ),
        ),
        patch(
            "open_notebook.articles.Transformation.get_all",
            new=AsyncMock(return_value=[_transformation()]),
        ),
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(return_value=chain),
        ) as provision,
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[{"id": "source_insight:art"}]),
        ) as query,
        patch("open_notebook.articles.submit_command"),
    ):
        output = await generate_article_command(
            GenerateArticleInput(
                source_id="source:memo",
                messages=[GenerateArticleMessage(role="human", content="写成短文")],
                instructions="更短",
            )
        )

    assert output.success is True
    assert output.title == "花园"
    assert output.insight_id == "source_insight:art"
    assert output.insight_type == "文章草稿"
    assert query.await_args is not None
    saved = query.await_args.args[1]["content"]
    assert saved == ARTICLE.strip()
    assert "publish: true" in saved
    provision.assert_awaited_once()
    assert len(chain.calls) == 1
    assert chain.calls[0]["method"] == "astream"
    assert chain.calls[0]["extra"]["reasoning_effort"] == "medium"
    human = chain.calls[0]["messages"][1].content
    assert "写成短文" in human
    assert "更短" in human


@pytest.mark.asyncio
async def test_command_does_not_save_a_truncated_article():
    source = Source(id="source:memo", title="语音", full_text="memo")
    chain = RecordingModel(_model_message(finish="max_tokens"))
    with (
        patch(
            "commands.article_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch(
            "open_notebook.articles.DefaultPrompts.get_instance",
            new=AsyncMock(
                return_value=SimpleNamespace(transformation_instructions=None)
            ),
        ),
        patch(
            "open_notebook.articles.Transformation.get_all",
            new=AsyncMock(return_value=[_transformation()]),
        ),
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(return_value=chain),
        ),
        patch(
            "open_notebook.articles.repo_query",
            new=AsyncMock(return_value=[{"id": "source_insight:art"}]),
        ) as query,
        pytest.raises(IncompleteGenerationError),
    ):
        await generate_article_command(GenerateArticleInput(source_id="source:memo"))

    query.assert_not_awaited()


@pytest.mark.asyncio
async def test_command_rejects_a_source_with_no_text_before_the_model():
    source = Source(id="source:memo", title="语音", full_text="  ")
    with (
        patch(
            "commands.article_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(),
        ) as provision,
        pytest.raises(InvalidInputError, match="no text content"),
    ):
        await generate_article_command(GenerateArticleInput(source_id="source:memo"))

    provision.assert_not_awaited()


@pytest.fixture
def client():
    from api.main import app

    return TestClient(app, raise_server_exceptions=False)


def test_article_endpoint_returns_a_command_id_without_calling_the_model(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    with (
        patch(
            "api.routers.articles.get_source_or_404",
            new=AsyncMock(return_value=("source:memo", source)),
        ),
        patch(
            "api.routers.articles.CommandService.submit_command_job",
            new=AsyncMock(return_value="command:1"),
        ) as submit,
        patch(
            "api.routers.articles.generate_article_command",
            new=AsyncMock(),
        ) as run,
        patch(
            "open_notebook.articles.provision_langchain_model",
            new=AsyncMock(),
        ) as provision,
    ):
        response = client.post(
            "/api/sources/source:memo/article",
            json={
                "messages": [{"type": "human", "content": "写成短文"}],
                "instructions": "更短",
            },
        )

    assert response.status_code == 202
    assert response.json() == {"command_id": "command:1", "status": "queued"}
    run.assert_not_called()
    provision.assert_not_called()
    submit.assert_awaited_once_with(
        "open_notebook",
        "generate_article",
        {
            "source_id": "source:memo",
            "session_id": None,
            "messages": [{"role": "human", "content": "写成短文"}],
            "instructions": "更短",
            "reasoning_effort": None,
        },
    )


def test_article_endpoint_checks_the_session_and_queues_its_id(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    with (
        patch(
            "api.routers.articles.get_verified_source_session",
            new=AsyncMock(
                return_value=(
                    "source:memo",
                    source,
                    "chat_session:one",
                    SimpleNamespace(id="chat_session:one"),
                )
            ),
        ),
        patch(
            "api.routers.articles.CommandService.submit_command_job",
            new=AsyncMock(return_value="command:2"),
        ) as submit,
        patch(
            "api.routers.articles.generate_article_command",
            new=AsyncMock(),
        ) as run,
    ):
        response = client.post(
            "/api/sources/memo/article",
            json={
                "session_id": "chat_session:one",
                "messages": [{"type": "human", "content": "这条被忽略"}],
            },
        )

    assert response.status_code == 202
    assert response.json()["command_id"] == "command:2"
    run.assert_not_called()
    assert submit.await_args is not None
    payload = submit.await_args.args[2]
    assert payload["session_id"] == "chat_session:one"
    assert payload["messages"] == []


def test_article_endpoint_can_wait_for_tests(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    finished = SimpleNamespace(
        title="花园",
        insight_id="source_insight:art",
        insight_type="文章草稿",
    )
    with (
        patch(
            "api.routers.articles.get_source_or_404",
            new=AsyncMock(return_value=("source:memo", source)),
        ),
        patch(
            "api.routers.articles.generate_article_command",
            new=AsyncMock(return_value=finished),
        ) as run,
        patch(
            "api.routers.articles.CommandService.submit_command_job",
            new=AsyncMock(),
        ) as submit,
    ):
        response = client.post(
            "/api/sources/source:memo/article?wait=true",
            json={
                "messages": [{"type": "human", "content": "写成短文"}],
                "instructions": "更短",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "status": "completed",
        "title": "花园",
        "insight_id": "source_insight:art",
        "insight_type": "文章草稿",
    }
    submit.assert_not_called()
    assert run.await_args is not None
    job = run.await_args.args[0]
    assert job.instructions == "更短"
    assert job.messages[0].content == "写成短文"
    assert job.messages[0].role == "human"


def test_article_endpoint_refuses_a_source_with_no_text(client):
    source = Source(id="source:memo", title="语音", full_text="  ")
    with (
        patch(
            "api.routers.articles.get_source_or_404",
            new=AsyncMock(return_value=("source:memo", source)),
        ),
        patch(
            "api.routers.articles.CommandService.submit_command_job",
            new=AsyncMock(),
        ) as submit,
        patch(
            "api.routers.articles.generate_article_command",
            new=AsyncMock(),
        ) as run,
    ):
        response = client.post("/api/sources/memo/article", json={})

    assert response.status_code == 400
    assert response.json()["detail"] == "Source has no text content"
    submit.assert_not_called()
    run.assert_not_called()


def test_article_endpoint_hides_unexpected_errors(client):
    secret = "password authentication failed for db-primary"
    with patch(
        "api.routers.articles.get_source_or_404",
        new=AsyncMock(side_effect=RuntimeError(secret)),
    ):
        response = client.post("/api/sources/memo/article", json={})
    assert response.status_code == 500
    assert secret not in response.text
    assert response.json()["detail"] == "Error generating the article"


def test_article_endpoint_rejects_an_unknown_reasoning_effort(client):
    response = client.post(
        "/api/sources/memo/article",
        json={"reasoning_effort": "turbo"},
    )
    assert response.status_code == 422


def test_article_endpoint_queues_the_chosen_reasoning_effort(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    with (
        patch(
            "api.routers.articles.get_source_or_404",
            new=AsyncMock(return_value=("source:memo", source)),
        ),
        patch(
            "api.routers.articles.CommandService.submit_command_job",
            new=AsyncMock(return_value="command:9"),
        ) as submit,
    ):
        response = client.post(
            "/api/sources/memo/article",
            json={"reasoning_effort": "xhigh", "instructions": "更短"},
        )
    assert response.status_code == 202
    assert submit.await_args is not None
    assert submit.await_args.args[2]["reasoning_effort"] == "xhigh"


def test_article_endpoint_maps_a_missing_source_to_404(client):
    with patch(
        "api.routers._chat_shared.Source.get",
        new=AsyncMock(
            side_effect=NotFoundError("source with id source:missing not found")
        ),
    ):
        response = client.post("/api/sources/missing/article", json={})
    assert response.status_code == 404
