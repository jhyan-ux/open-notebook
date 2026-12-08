"""Embeddings use the note body, and the stored note is left alone.

Sources are stripped only when their text starts with the same block.
The existing rebuild command is the one-off re-embed for notes already stored.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from commands.embedding_commands import (
    EmbedInsightInput,
    EmbedNoteInput,
    EmbedSourceInput,
    RebuildEmbeddingsInput,
    embed_insight_command,
    embed_note_command,
    embed_source_command,
    rebuild_embeddings_command,
)

BODY = "Tomatoes need water.\n"
NOTE = (
    "---\n"
    "title: Garden\n"
    "date: 2026-04-01\n"
    "publish: true\n"
    "summary: Tomatoes and rain\n"
    "tag: garden\n"
    "cover: cover.jpg\n"
    "slug: garden-notes\n"
    "pinned: true\n"
    "graph: true\n"
    "---\n" + BODY
)
CRLF_NOTE = (
    "\ufeff\r\n---\r\n"
    "title: Garden\r\n"
    "publish: true\r\n"
    "summary: Tomatoes and rain\r\n"
    "---\r\n" + "Tomatoes need water.\r\n"
)
EMPTY_BODY = "---\ntitle: only\npublish: false\nsummary: nothing follows\n---\n   \n"
MALFORMED = "---\npublish: true\nsummary: kept because there is no closer\n" + BODY


class _Record:
    def __init__(self, content: str):
        self.id = "note:garden"
        self.content = content


class _Source:
    def __init__(self, full_text: str, file_path: str | None = None):
        self.id = "source:garden"
        self.full_text = full_text
        self.asset = SimpleNamespace(file_path=file_path) if file_path else None


def _note_patches(content: str):
    record = _Record(content)
    embedded: list[str] = []
    queries: list[tuple[str, dict]] = []

    async def fake_embed(text, content_type=None, command_id=None):
        embedded.append(text)
        return [0.1, 0.2]

    async def fake_query(query, params=None):
        queries.append((query, params or {}))
        return []

    return (
        record,
        embedded,
        queries,
        patch(
            "commands.embedding_commands.Note.get",
            new=AsyncMock(return_value=record),
        ),
        patch("commands.embedding_commands.generate_embedding", new=fake_embed),
        patch("commands.embedding_commands.repo_query", new=fake_query),
    )


@pytest.mark.asyncio
async def test_note_embedding_receives_the_body_only() -> None:
    record, embedded, queries, get_note, embed, query = _note_patches(NOTE)
    with get_note, embed, query:
        result = await embed_note_command(EmbedNoteInput(note_id="note:garden"))

    assert result.success is True
    assert result.error_message is None
    assert embedded == [BODY]
    assert "publish:" not in embedded[0]
    assert "summary:" not in embedded[0]
    assert record.content == NOTE
    assert len(queries) == 1
    statement, params = queries[0]
    assert statement == "UPDATE $record_id SET embedding = $embedding"
    assert "content" not in statement
    assert params["embedding"] == [0.1, 0.2]
    assert params["record_id"]


@pytest.mark.asyncio
async def test_note_embedding_strips_a_crlf_block() -> None:
    _record, embedded, _queries, get_note, embed, query = _note_patches(CRLF_NOTE)
    with get_note, embed, query:
        result = await embed_note_command(EmbedNoteInput(note_id="note:garden"))

    assert result.success is True
    assert embedded == ["Tomatoes need water.\r\n"]
    assert "publish:" not in embedded[0]


@pytest.mark.asyncio
async def test_note_without_front_matter_is_embedded_whole() -> None:
    text = "A plain note about tomatoes.\n"
    _record, embedded, queries, get_note, embed, query = _note_patches(text)
    with get_note, embed, query:
        result = await embed_note_command(EmbedNoteInput(note_id="note:garden"))

    assert result.success is True
    assert embedded == [text]
    assert queries[0][0] == "UPDATE $record_id SET embedding = $embedding"


@pytest.mark.asyncio
async def test_malformed_front_matter_is_embedded_as_is() -> None:
    record, embedded, _queries, get_note, embed, query = _note_patches(MALFORMED)
    with get_note, embed, query:
        result = await embed_note_command(EmbedNoteInput(note_id="note:garden"))

    assert result.success is True
    assert embedded == [MALFORMED]
    assert record.content == MALFORMED


@pytest.mark.asyncio
async def test_empty_body_clears_the_embedding_and_skips_the_model() -> None:
    record, embedded, queries, get_note, embed, query = _note_patches(EMPTY_BODY)
    with get_note, embed, query:
        result = await embed_note_command(EmbedNoteInput(note_id="note:garden"))

    assert result.success is True
    assert result.error_message is None
    assert embedded == []
    assert record.content == EMPTY_BODY
    assert len(queries) == 1
    statement, params = queries[0]
    assert statement == "UPDATE $record_id SET embedding = NONE"
    assert "content" not in statement
    assert "embedding" not in params


@pytest.mark.asyncio
async def test_insight_embedding_keeps_front_matter() -> None:
    record = _Record(NOTE)
    embedded: list[str] = []

    async def fake_embed(text, content_type=None, command_id=None):
        embedded.append(text)
        return [0.3, 0.4]

    with (
        patch(
            "commands.embedding_commands.SourceInsight.get",
            new=AsyncMock(return_value=record),
        ),
        patch("commands.embedding_commands.generate_embedding", new=fake_embed),
        patch("commands.embedding_commands.repo_query", new=AsyncMock(return_value=[])),
    ):
        result = await embed_insight_command(
            EmbedInsightInput(insight_id="source_insight:1")
        )

    assert result.success is True
    assert embedded == [NOTE]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("full_text", "expected"),
    [
        ("A normal upload about proteins.\n", "A normal upload about proteins.\n"),
        (
            "Extracted PDF text.\n\n---\ntitle: not at the start\n---\nlater\n",
            "Extracted PDF text.\n\n---\ntitle: not at the start\n---\nlater\n",
        ),
        (MALFORMED, MALFORMED),
        (NOTE, BODY),
        (CRLF_NOTE, "Tomatoes need water.\r\n"),
    ],
)
async def test_source_embedding_strips_only_a_leading_block(full_text, expected):
    source = _Source(full_text, file_path="/data/uploads/garden.md")
    embedded: list[list[str]] = []
    inserted: list[dict] = []

    async def fake_embeddings(texts, command_id=None):
        embedded.append(list(texts))
        return [[0.5, 0.6] for _ in texts]

    async def fake_insert(table, records):
        assert table == "source_embedding"
        inserted.extend(records)

    with (
        patch(
            "commands.embedding_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch("commands.embedding_commands.generate_embeddings", new=fake_embeddings),
        patch("commands.embedding_commands.repo_insert", new=fake_insert),
        patch("commands.embedding_commands.repo_query", new=AsyncMock(return_value=[])),
    ):
        result = await embed_source_command(EmbedSourceInput(source_id="source:garden"))

    assert result.success is True
    assert result.chunks_created == 1
    assert source.full_text == full_text
    assert embedded == [[expected]]
    assert inserted[0]["content"] == expected
    if expected == BODY or expected.startswith("Tomatoes"):
        assert "publish:" not in expected


@pytest.mark.asyncio
async def test_source_with_only_front_matter_stores_no_chunks() -> None:
    source = _Source(EMPTY_BODY)
    inserted: list[dict] = []
    queries: list[str] = []

    async def fake_query(query, params=None):
        queries.append(query)
        return []

    async def fake_embeddings(texts, command_id=None):
        raise AssertionError(f"model should not see {texts!r}")

    async def fake_insert(table, records):
        inserted.extend(records)

    with (
        patch(
            "commands.embedding_commands.Source.get",
            new=AsyncMock(return_value=source),
        ),
        patch("commands.embedding_commands.generate_embeddings", new=fake_embeddings),
        patch("commands.embedding_commands.repo_insert", new=fake_insert),
        patch("commands.embedding_commands.repo_query", new=fake_query),
    ):
        result = await embed_source_command(EmbedSourceInput(source_id="source:garden"))

    assert result.success is True
    assert result.chunks_created == 0
    assert result.error_message is None
    assert source.full_text == EMPTY_BODY
    assert queries == ["DELETE source_embedding WHERE source = $source_id"]
    assert inserted == []


@pytest.mark.asyncio
async def test_rebuild_notes_submits_embed_note_only() -> None:
    async def fake_query(query, params=None):
        assert "FROM note" in query
        assert "source_embedding" not in query
        assert "source_insight" not in query
        return [{"id": "note:a"}, {"id": "note:b"}]

    with (
        patch(
            "commands.embedding_commands.model_manager.get_embedding_model",
            new=AsyncMock(return_value=object()),
        ),
        patch("commands.embedding_commands.repo_query", new=fake_query),
        patch("commands.embedding_commands.submit_command") as submit,
    ):
        result = await rebuild_embeddings_command(
            RebuildEmbeddingsInput(
                mode="all",
                include_sources=False,
                include_notes=True,
                include_insights=False,
            )
        )

    assert result.success is True
    assert result.total_items == 2
    assert result.notes_submitted == 2
    assert result.sources_submitted == 0
    assert result.insights_submitted == 0
    assert result.failed_submissions == 0
    assert [call.args for call in submit.call_args_list] == [
        ("open_notebook", "embed_note", {"note_id": "note:a"}),
        ("open_notebook", "embed_note", {"note_id": "note:b"}),
    ]


def test_rebuild_endpoint_queues_notes_and_stays_behind_the_password() -> None:
    from api.main import app

    found = False
    for middleware in app.user_middleware:
        if getattr(middleware.cls, "__name__", "") == "PasswordAuthMiddleware":
            found = True
            excluded = middleware.kwargs.get("excluded_paths", [])
            assert isinstance(excluded, list)
            assert "/api/embeddings/rebuild" not in excluded
    assert found

    with (
        patch(
            "api.routers.embedding_rebuild.repo_query",
            new=AsyncMock(return_value=[2]),
        ) as query,
        patch(
            "api.routers.embedding_rebuild.CommandService.submit_command_job",
            new=AsyncMock(return_value="command:rebuild-notes"),
        ) as submit,
    ):
        client = TestClient(app)
        response = client.post(
            "/api/embeddings/rebuild",
            json={
                "mode": "all",
                "include_sources": False,
                "include_notes": True,
                "include_insights": False,
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["command_id"] == "command:rebuild-notes"
    assert body["total_items"] == 2
    assert query.await_count == 1
    note_query = query.await_args
    assert note_query is not None
    assert "FROM note" in note_query.args[0]
    assert "source_embedding" not in note_query.args[0]
    submitted = submit.await_args
    assert submitted is not None
    assert submitted.args[0] == "open_notebook"
    assert submitted.args[1] == "rebuild_embeddings"
    assert submitted.args[2] == {
        "mode": "all",
        "include_sources": False,
        "include_notes": True,
        "include_insights": False,
    }
