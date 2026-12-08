"""Article drafts: English tags, fixed front matter, saved as a source insight."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

from open_notebook.articles import (
    ConversationTurn,
    assemble_article,
    generate_source_article,
    join_tags,
    normalize_tags,
    persist_article_insight,
    resolve_article_transformation,
    sanitize_slug,
    shanghai_today,
    tags_are_valid,
)
from open_notebook.domain.notebook import Note, Source, SourceInsight
from open_notebook.exceptions import (
    ConfigurationError,
    IncompleteGenerationError,
    InvalidInputError,
    NotFoundError,
)
from open_notebook.utils.front_matter import read_front_matter_title


def test_shanghai_date_crosses_the_utc_evening():
    # 16:30 UTC is already the next calendar day in Asia/Shanghai.
    moment = datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)
    assert shanghai_today(moment) == "2026-12-08"


def test_slug_is_lowercase_ascii_or_a_fallback():
    assert sanitize_slug("My Post!") == "my-post"
    assert sanitize_slug("Hello, World") == "hello-world"
    assert sanitize_slug("already-fine") == "already-fine"
    assert sanitize_slug("文章", "Voice Memo") == "voice-memo"
    assert sanitize_slug("文章", "语音备忘") == "article"
    assert sanitize_slug("---") == "article"


def test_tags_become_lowercase_english_words():
    assert normalize_tags(["AI", "Hardware", "Product Thinking"]) == [
        "ai",
        "hardware",
        "product-thinking",
    ]
    assert join_tags(normalize_tags(["AI", "Hardware", "Product Thinking"])) == (
        "ai, hardware, product-thinking"
    )


def test_tags_drop_non_ascii_and_duplicate_and_blank_values():
    tags = normalize_tags(
        [
            "  AI  ",
            "ai",
            "AI 硬件",
            "硬件",
            "café tools",
            "",
            "   ",
            "GPT-4",
            "notes",
        ]
    )
    assert tags == ["ai", "cafe-tools", "gpt-4", "notes"]
    assert tags_are_valid(tags)


def test_a_tag_with_a_comma_or_semicolon_is_dropped_whole():
    tags = normalize_tags(
        ["ai, ml", "hardware", "notes", "tools", "plan；draft", "ai、ml"]
    )
    assert tags == ["hardware", "notes", "tools"]


def test_a_comma_separated_string_is_split_before_normalization():
    # The model sometimes returns one string instead of a list. The draft
    # validator splits it; normalize_tags then sees separate tags.
    from open_notebook.articles import ArticleDraft

    draft = ArticleDraft.model_validate(
        {
            "title": "标题",
            "slug": "title",
            "tags": "AI, Hardware, Product Thinking",
            "summary": "一句",
            "body": "正文",
        }
    )
    assert normalize_tags(draft.tags) == ["ai", "hardware", "product-thinking"]


def test_more_than_six_tags_keeps_the_first_six():
    raw = ["one", "two", "three", "four", "five", "six", "seven", "eight"]
    assert normalize_tags(raw) == ["one", "two", "three", "four", "five", "six"]


def test_long_tag_line_drops_trailing_tags_down_to_three():
    tags = normalize_tags(["a" * 20, "b" * 20, "c" * 20, "d" * 20])
    assert tags == ["a" * 20, "b" * 20, "c" * 20]
    assert len(join_tags(tags)) <= 80

    eight = [chr(ord("a") + index) * 20 for index in range(8)]
    trimmed = normalize_tags(eight)
    assert len(trimmed) == 3
    assert trimmed == ["a" * 20, "b" * 20, "c" * 20]


def test_tag_line_of_80_characters_is_kept_and_81_is_not_valid():
    exact = ["a" * 26, "b" * 25, "c" * 25]
    assert len(join_tags(exact)) == 80
    assert tags_are_valid(normalize_tags(exact))

    over = ["a" * 26, "b" * 26, "c" * 25]
    assert len(join_tags(over)) == 81
    normalized = normalize_tags(over)
    assert normalized == over
    assert tags_are_valid(normalized) is False


def test_fewer_than_three_tags_are_not_valid():
    assert normalize_tags(["AI", "硬件"]) == ["ai"]
    assert tags_are_valid(["ai", "hardware"]) is False
    assert tags_are_valid([]) is False


def test_assemble_article_fixes_booleans_date_and_english_tags():
    text = assemble_article(
        title="花园",
        slug="garden",
        tags=["ai", "hardware", "product-thinking"],
        summary="讲一件事",
        body="# 标题\n\n正文",
        today="2026-12-08",
    )
    # The caller strips the H1 before assemble. This test locks the wrapper.
    assert text == (
        "---\n"
        "title: 花园\n"
        "publish: false\n"
        "slug: garden\n"
        "date: 2026-12-08\n"
        "tag: ai, hardware, product-thinking\n"
        "summary: 讲一件事\n"
        "pinned: false\n"
        "graph: false\n"
        "---\n"
        "# 标题\n"
        "\n"
        "正文\n"
    )
    assert read_front_matter_title(text) == "花园"


def test_quoted_front_matter_title_round_trips():
    text = assemble_article(
        title='注意: "备份"',
        slug="backup",
        tags=["ai", "hardware", "notes"],
        summary="一句: 说明",
        body="正文",
        today="2026-12-08",
    )
    assert 'title: "注意: \\"备份\\""' in text
    assert read_front_matter_title(text) == '注意: "备份"'


def _draft(**overrides) -> AIMessage:
    payload = {
        "title": "花园",
        "slug": "Garden Notes!",
        "tags": ["AI", "Hardware", "Product Thinking"],
        "summary": "讲花园",
        "body": "# 不要这个标题\n\n正文从这里开始",
        "publish": True,
    }
    payload.update(overrides)
    return AIMessage(
        content=json.dumps(payload, ensure_ascii=False),
        response_metadata={"finish_reason": "stop"},
    )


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
    chain = AsyncMock()
    chain.ainvoke.return_value = _draft()
    saved: dict = {}

    async def save(source_id, insight_type, content):
        saved["source_id"] = source_id
        saved["insight_type"] = insight_type
        saved["content"] = content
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


@pytest.mark.asyncio
async def test_generate_uses_the_source_the_chat_and_the_transformation(article_call):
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
    article_call.persist.assert_awaited_once()
    content = article_call.saved["content"]
    assert content.startswith("---\n")
    assert "publish: false\n" in content
    assert "pinned: false\n" in content
    assert "graph: false\n" in content
    assert "publish: true" not in content
    assert "date: 2026-12-08\n" in content
    assert "slug: garden-notes\n" in content
    assert "tag: ai, hardware, product-thinking\n" in content
    assert "正文从这里开始" in content
    assert not content.split("---\n", 2)[2].startswith("# ")
    assert article_call.saved["insight_type"] == "文章草稿"
    assert article_call.saved["source_id"] == "source:memo"

    system = article_call.chain.ainvoke.await_args.args[0][0].content
    human = article_call.chain.ainvoke.await_args.args[0][1].content
    assert system.index("DEFAULT_PROMPT") < system.index("TRANSFORMATION_PROMPT")
    assert "English" in system
    assert "product-thinking" in system
    assert "memo about hardware" in human
    assert "User: 我想强调硬件" in human
    assert "Assistant: 硬件是判断的核心" in human
    assert "更短一点" in human
    article_call.provision.assert_awaited_once()
    assert article_call.provision.await_args.args[1] == "model:article"
    assert article_call.provision.await_args.args[2] == "transformation"
    assert article_call.chain.ainvoke.await_count == 1


@pytest.mark.asyncio
async def test_chinese_tags_are_retried_once_then_saved(article_call):
    article_call.chain.ainvoke.side_effect = [
        _draft(tags=["硬件", "产品判断"]),
        _draft(tags=["AI", "Hardware", "Product Thinking"]),
    ]
    result = await generate_source_article(
        article_call.source,
        transformation=_transformation(),
        now=datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc),
    )
    assert article_call.chain.ainvoke.await_count == 2
    second_human = article_call.chain.ainvoke.await_args_list[1].args[0][1].content
    assert "English" in second_human
    assert "tag: ai, hardware, product-thinking\n" in result.content
    article_call.persist.assert_awaited_once()


@pytest.mark.asyncio
async def test_too_few_tags_after_the_retry_does_not_save(article_call):
    article_call.chain.ainvoke.side_effect = [
        _draft(tags=["硬件", "产品"]),
        _draft(tags=["AI"]),
    ]
    with pytest.raises(IncompleteGenerationError, match="enough usable tags"):
        await generate_source_article(
            article_call.source,
            transformation=_transformation(),
        )
    assert article_call.chain.ainvoke.await_count == 2
    article_call.persist.assert_not_awaited()


@pytest.mark.asyncio
async def test_eight_english_tags_are_cut_to_six_without_a_retry(article_call):
    article_call.chain.ainvoke.return_value = _draft(
        tags=["one", "two", "three", "four", "five", "six", "seven", "eight"]
    )
    result = await generate_source_article(
        article_call.source,
        transformation=_transformation(),
        now=datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    assert article_call.chain.ainvoke.await_count == 1
    assert "tag: one, two, three, four, five, six\n" in result.content


@pytest.mark.asyncio
async def test_empty_source_does_not_call_the_model(article_call):
    article_call.source.full_text = "  "
    with pytest.raises(InvalidInputError, match="no text content"):
        await generate_source_article(
            article_call.source, transformation=_transformation()
        )
    article_call.chain.ainvoke.assert_not_awaited()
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
async def test_persist_writes_the_full_article_and_queues_embedding():
    content = "---\ntitle: 花园\npublish: false\n---\n正文\n"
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
    assert "publish: false" in params["content"]
    assert "CREATE source_insight" in saved_call.args[0]
    submit.assert_called_once_with(
        "open_notebook",
        "embed_insight",
        {"insight_id": "source_insight:art"},
    )


@pytest.mark.asyncio
async def test_insight_saved_as_note_keeps_front_matter_and_uses_the_title():
    content = assemble_article(
        title="花园",
        slug="garden",
        tags=["ai", "hardware", "notes"],
        summary="一句",
        body="正文",
        today="2026-12-08",
    )
    insight = SourceInsight(
        id="source_insight:art",
        insight_type="文章草稿",
        content=content,
    )
    source = Source(id="source:memo", title="语音")
    with (
        patch.object(SourceInsight, "get_source", new=AsyncMock(return_value=source)),
        patch.object(Note, "save", new=AsyncMock()),
        patch.object(Note, "add_to_notebook", new=AsyncMock()) as add,
    ):
        note = await insight.save_as_note("notebook:site")

    assert note.title == "花园"
    assert note.content == content
    assert note.content.startswith("---\n")
    assert note.note_type == "ai"
    add.assert_awaited_once_with("notebook:site")


@pytest.fixture
def client():
    from api.main import app

    return TestClient(app, raise_server_exceptions=False)


def test_article_endpoint_returns_the_insight_id(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    result = SimpleNamespace(
        title="花园",
        insight_id="source_insight:art",
        insight_type="文章草稿",
        content="---\n",
    )
    with (
        patch(
            "api.routers.articles.get_source_or_404",
            new=AsyncMock(return_value=("source:memo", source)),
        ),
        patch(
            "api.routers.articles.generate_source_article",
            new=AsyncMock(return_value=result),
        ) as generate,
    ):
        response = client.post(
            "/api/sources/source:memo/article",
            json={
                "messages": [{"type": "human", "content": "写成短文"}],
                "instructions": "更短",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "title": "花园",
        "insight_id": "source_insight:art",
        "insight_type": "文章草稿",
    }
    assert generate.await_args is not None
    kwargs = generate.await_args.kwargs
    assert kwargs["instructions"] == "更短"
    assert kwargs["messages"][0].content == "写成短文"
    assert kwargs["messages"][0].role == "human"


def test_article_endpoint_reads_the_source_chat_session(client):
    source = Source(id="source:memo", title="语音", full_text="memo")
    state = MagicMock()
    state.values = {
        "messages": [
            HumanMessage(content="我想强调硬件", id="m1"),
            AIMessage(content="好", id="m2"),
        ]
    }
    result = SimpleNamespace(
        title="花园", insight_id="source_insight:art", insight_type="文章草稿"
    )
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
            "api.routers.articles.source_chat_graph.get_state",
            return_value=state,
        ),
        patch(
            "api.routers.articles.generate_source_article",
            new=AsyncMock(return_value=result),
        ) as generate,
    ):
        response = client.post(
            "/api/sources/memo/article",
            json={"session_id": "chat_session:one", "messages": []},
        )

    assert response.status_code == 200
    assert generate.await_args is not None
    messages = generate.await_args.kwargs["messages"]
    assert [turn.content for turn in messages] == ["我想强调硬件", "好"]
    assert [turn.role for turn in messages] == ["human", "ai"]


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


def test_article_endpoint_maps_a_missing_source_to_404(client):
    with patch(
        "api.routers._chat_shared.Source.get",
        new=AsyncMock(
            side_effect=NotFoundError("source with id source:missing not found")
        ),
    ):
        response = client.post("/api/sources/missing/article", json={})
    assert response.status_code == 404
