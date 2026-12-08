"""Chunk vectors from GET /api/brain/embeddings, and one chunk's text on demand."""

import hashlib
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from api.auth import PasswordAuthMiddleware
from api.routers.brain_embeddings import router
from open_notebook.exceptions import InvalidInputError, NotFoundError
from open_notebook.utils.front_matter import split_leading_front_matter

NOTE_BODY = "note-body-should-not-leak"
CHUNK_ONE = "alpha-chunk-one-should-not-leak"
CHUNK_TWO = "alpha-chunk-two-should-not-leak"
SOURCE_BODY = f"{CHUNK_ONE}\n\n{CHUNK_TWO}"
MISPLACED = "missing-from-text-should-not-leak"
UPLOAD_PATH = "/data/secret-upload.pdf"
BETA_CHUNK = "beta-chunk-should-not-leak"

NOTEBOOKS = [
    {
        "id": "notebook:alpha",
        "name": "Alpha",
        "description": "secret-notebook-description",
    },
    {"id": "notebook:beta", "name": "Beta"},
    {"id": "notebook:empty", "name": "Empty"},
]

NOTES = [
    {
        "note": {
            "id": "note:embedded",
            "title": "Embedded note",
            "content": NOTE_BODY,
            "embedding": [0.25, 0.75],
            "updated": "2026-01-02T03:04:05",
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "note": {
            "id": "note:bare",
            "title": "Bare note",
            "content": "bare-note-body",
            "embedding": None,
            "updated": "2026-01-04T00:00:00",
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "note": {
            "id": "note:shared",
            "title": "Shared note",
            "content": "shared-note-body",
            "embedding": [1.0, 1.0],
            "updated": "2026-01-05T00:00:00",
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "note": {
            "id": "note:shared",
            "title": "Shared note",
            "content": "shared-note-body",
            "embedding": [1.0, 1.0],
            "updated": "2026-01-05T00:00:00",
        },
        "notebook_id": "notebook:beta",
    },
]

SOURCES = [
    {
        "source": {
            "id": "source:paper",
            "title": "Paper",
            "full_text": SOURCE_BODY,
            "updated": "2026-02-01T00:00:00",
            "asset": {"file_path": UPLOAD_PATH},
            "topics": ["secret-topic"],
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "source": {
            "id": "source:plain",
            "title": "Plain source",
            "full_text": None,
            "updated": "2026-02-02T00:00:00",
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "source": {
            "id": "source:blank",
            "title": "Blank text source",
            "full_text": "   ",
            "updated": "2026-02-03T00:00:00",
        },
        "notebook_id": "notebook:alpha",
    },
    {
        "source": {
            "id": "source:beta",
            "title": "Beta only",
            "full_text": "beta-source-body",
            "updated": "2026-02-04T00:00:00",
        },
        "notebook_id": "notebook:beta",
    },
]

# c2 is listed before c1 so the response order has to come from `order`.
EMBEDDINGS = [
    {
        "id": "source_embedding:c2",
        "source": "source:paper",
        "order": 1,
        "content": CHUNK_TWO,
        "embedding": [3.0, 7.0],
    },
    {
        "id": "source_embedding:c1",
        "source": "source:paper",
        "order": 0,
        "content": CHUNK_ONE,
        "embedding": [1.0, 3.0],
    },
    {
        "id": "source_embedding:blank",
        "source": "source:blank",
        "order": 0,
        "content": MISPLACED,
        "embedding": [4.0, 4.0],
    },
    {
        "id": "source_embedding:beta",
        "source": "source:beta",
        "order": 0,
        "content": BETA_CHUNK,
        "embedding": [8.0, 8.0],
    },
]

ITEM_KEYS = {
    "id",
    "kind",
    "title",
    "notebook_id",
    "notebook_name",
    "updated",
    "content_hash",
    "chunks",
}
CHUNK_KEYS = {"chunk_id", "order", "char_start", "char_end", "vector"}
TOP_KEYS = {"model", "dim", "items", "missing_notebooks", "next_cursor"}

SECRETS = [
    NOTE_BODY,
    "bare-note-body",
    "shared-note-body",
    SOURCE_BODY,
    CHUNK_ONE,
    CHUNK_TWO,
    MISPLACED,
    "beta-source-body",
    BETA_CHUNK,
    UPLOAD_PATH,
    "secret-topic",
    "secret-notebook-description",
]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _bound(values: Any) -> set[str]:
    return {str(value) for value in values}


def _item(body: dict[str, Any], record_id: str, notebook_name: str) -> dict[str, Any]:
    matches = [
        item
        for item in body["items"]
        if item["id"] == record_id and item["notebook_name"] == notebook_name
    ]
    assert len(matches) == 1
    return matches[0]


def _unique_docs(rows: list[dict[str, Any]], key: str, allowed: set[str]) -> list:
    seen: set[str] = set()
    docs = []
    for row in rows:
        document = row[key]
        record_id = str(document["id"])
        if record_id in allowed and record_id not in seen:
            seen.add(record_id)
            docs.append(document)
    return docs


def _client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    notebooks: Optional[list[dict[str, Any]]] = None,
    notes: Optional[list[dict[str, Any]]] = None,
    sources: Optional[list[dict[str, Any]]] = None,
    embeddings: Optional[list[dict[str, Any]]] = None,
    model_id: Optional[str] = "model:embed",
    model_name: str = "nomic-embed-text",
    password: Optional[str] = None,
) -> tuple[TestClient, list[dict[str, Any]]]:
    tables = {
        "notebooks": NOTEBOOKS if notebooks is None else notebooks,
        "notes": NOTES if notes is None else notes,
        "sources": SOURCES if sources is None else sources,
        "embeddings": EMBEDDINGS if embeddings is None else embeddings,
    }
    calls: list[dict[str, Any]] = []

    async def fake_query(query: str, vars: Optional[dict[str, Any]] = None) -> list:
        compact = " ".join(query.split())
        variables = vars or {}
        calls.append({"query": compact, "vars": vars})
        if "source_embedding" in compact:
            if "chunk_id" in variables:
                wanted = str(variables["chunk_id"])
                return [
                    row for row in tables["embeddings"] if str(row.get("id")) == wanted
                ]
            if "source_id" in variables:
                wanted = str(variables["source_id"])
                return [
                    row
                    for row in tables["embeddings"]
                    if str(row.get("source")) == wanted
                ]
            allowed = _bound(variables.get("source_ids", []))
            return [
                row for row in tables["embeddings"] if str(row.get("source")) in allowed
            ]
        if "FROM artifact" in compact:
            allowed = _bound(variables.get("notebook_ids", []))
            return [
                row for row in tables["notes"] if str(row.get("notebook_id")) in allowed
            ]
        if "FROM reference" in compact:
            allowed = _bound(variables.get("notebook_ids", []))
            return [
                row
                for row in tables["sources"]
                if str(row.get("notebook_id")) in allowed
            ]
        if "FROM notebook" in compact:
            return list(tables["notebooks"])
        if "FROM note" in compact:
            if "note_ids" in variables:
                allowed = _bound(variables["note_ids"])
            else:
                allowed = {str(variables.get("chunk_id"))}
            return _unique_docs(tables["notes"], "note", allowed)
        if " FROM source " in compact:
            if "source_ids" in variables:
                allowed = _bound(variables["source_ids"])
            else:
                allowed = {str(variables.get("source_id"))}
            return _unique_docs(tables["sources"], "source", allowed)
        raise AssertionError(compact)

    async def fake_defaults(*_args: Any, **_kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(default_embedding_model=model_id)

    async def fake_info(*_args: Any, **_kwargs: Any) -> dict[str, dict[str, str]]:
        if not model_id:
            return {}
        return {model_id: {"name": model_name, "provider": "ollama"}}

    monkeypatch.setattr("api.routers.brain_embeddings.repo_query", fake_query)
    monkeypatch.setattr(
        "api.routers.brain_embeddings.DefaultModels.get_instance",
        fake_defaults,
    )
    monkeypatch.setattr(
        "api.routers.brain_embeddings.Model.get_display_info_for_ids",
        fake_info,
    )

    app = FastAPI()
    app.include_router(router, prefix="/api")

    @app.exception_handler(InvalidInputError)
    async def _invalid(_request: Any, exc: InvalidInputError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(NotFoundError)
    async def _missing(_request: Any, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    if password is not None:
        app.add_middleware(PasswordAuthMiddleware, excluded_paths=["/", "/health"])
    return TestClient(app), calls


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, list[dict[str, Any]]]:
    return _client(monkeypatch)


def test_password_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    client, _calls = _client(monkeypatch, password="notebook-secret")

    missing = client.get("/api/brain/embeddings")
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Missing authorization header"

    wrong = client.get(
        "/api/brain/chunks/note:embedded",
        headers={"Authorization": "Bearer wrong-password"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Invalid password"


def test_password_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    client, _calls = _client(monkeypatch, password="notebook-secret")
    headers = {"Authorization": "Bearer notebook-secret"}

    listing = client.get("/api/brain/embeddings", headers=headers)
    assert listing.status_code == 200
    chunk = client.get("/api/brain/chunks/note:embedded", headers=headers)
    assert chunk.status_code == 200
    assert chunk.json()["text"] == NOTE_BODY


def test_route_is_registered_and_not_auth_exempt() -> None:
    from api.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/brain/embeddings" in paths
    assert "/api/brain/chunks/{chunk_id:path}" in paths
    assert "/api/brain/chunk/{chunk_id}" in paths

    found = False
    for middleware in app.user_middleware:
        if getattr(middleware.cls, "__name__", "") == "PasswordAuthMiddleware":
            found = True
            excluded = middleware.kwargs.get("excluded_paths", [])
            assert isinstance(excluded, list)
            assert "/api/brain/embeddings" not in excluded
            assert not any(str(path).startswith("/api/brain") for path in excluded)
    assert found


def test_note_vector_is_passed_through(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    note = _item(body, "note:embedded", "Alpha")
    assert note["kind"] == "note"
    assert note["title"] == "Embedded note"
    assert note["notebook_id"] == "notebook:alpha"
    assert note["updated"] == "2026-01-02T03:04:05"
    assert note["content_hash"] == _sha(NOTE_BODY)
    assert note["chunks"] == [
        {
            "chunk_id": "note:embedded",
            "order": 0,
            "char_start": 0,
            "char_end": len(NOTE_BODY),
            "vector": [0.25, 0.75],
        }
    ]
    assert body["model"] == "nomic-embed-text"
    assert body["dim"] == 2
    assert body["next_cursor"] is None


def test_source_chunks_keep_stored_vectors_and_offsets(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()
    paper = _item(body, "source:paper", "Alpha")

    assert paper["content_hash"] == _sha(SOURCE_BODY)
    assert [chunk["chunk_id"] for chunk in paper["chunks"]] == [
        "source_embedding:c1",
        "source_embedding:c2",
    ]
    assert [chunk["order"] for chunk in paper["chunks"]] == [0, 1]
    assert [chunk["vector"] for chunk in paper["chunks"]] == [[1.0, 3.0], [3.0, 7.0]]
    assert paper["chunks"][0]["char_start"] == 0
    assert paper["chunks"][0]["char_end"] == len(CHUNK_ONE)
    assert paper["chunks"][1]["char_start"] == len(CHUNK_ONE) + 2
    assert paper["chunks"][1]["char_end"] == len(SOURCE_BODY)
    assert [2.0, 5.0] not in [chunk["vector"] for chunk in paper["chunks"]]


def test_missing_embedding_returns_no_chunks(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    assert _item(body, "note:bare", "Alpha")["chunks"] == []
    plain = _item(body, "source:plain", "Alpha")
    assert plain["chunks"] == []
    assert plain["content_hash"] == _sha("Plain source")


def test_unlocatable_chunk_has_null_offsets(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()
    blank = _item(body, "source:blank", "Alpha")

    assert blank["content_hash"] == _sha("Blank text source")
    assert blank["chunks"] == [
        {
            "chunk_id": "source_embedding:blank",
            "order": 0,
            "char_start": None,
            "char_end": None,
            "vector": [4.0, 4.0],
        }
    ]


def test_filters_by_notebook_name_and_reports_missing(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    response = client.get(
        "/api/brain/embeddings",
        params={"notebooks": " Alpha , alpha , Missing , Missing ", "limit": 1},
    )
    assert response.status_code == 200
    body = response.json()

    assert body["missing_notebooks"] == ["alpha", "Missing"]
    assert "Empty" not in body["missing_notebooks"]
    assert len(body["items"]) == 1
    assert body["items"][0]["notebook_name"] == "Alpha"
    assert body["next_cursor"] is not None

    artifact = [call for call in calls if "FROM artifact" in call["query"]]
    assert len(artifact) == 1
    assert _bound(artifact[0]["vars"]["notebook_ids"]) == {"notebook:alpha"}


def test_unknown_names_do_not_query_documents(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    body = client.get("/api/brain/embeddings", params={"notebooks": "Nope"}).json()

    assert body["items"] == []
    assert body["missing_notebooks"] == ["Nope"]
    assert body["dim"] == 0
    assert body["next_cursor"] is None
    assert not any("FROM artifact" in call["query"] for call in calls)
    assert not any("FROM reference" in call["query"] for call in calls)
    assert not any("source_embedding" in call["query"] for call in calls)


def test_blank_notebooks_param_means_all(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    everything = client.get("/api/brain/embeddings").json()
    blank = client.get("/api/brain/embeddings", params={"notebooks": " , "}).json()

    assert blank["missing_notebooks"] == []
    assert [(item["id"], item["notebook_id"]) for item in blank["items"]] == [
        (item["id"], item["notebook_id"]) for item in everything["items"]
    ]


def test_document_in_several_notebooks_is_one_row_each(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    shared = [item for item in body["items"] if item["id"] == "note:shared"]
    assert [(item["notebook_id"], item["notebook_name"]) for item in shared] == [
        ("notebook:alpha", "Alpha"),
        ("notebook:beta", "Beta"),
    ]
    assert shared[0]["chunks"] == shared[1]["chunks"]
    assert shared[0]["chunks"][0]["vector"] == [1.0, 1.0]
    assert shared[0]["chunks"][0]["chunk_id"] == "note:shared"
    assert [item["notebook_name"] for item in body["items"]] == [
        "Alpha",
        "Alpha",
        "Alpha",
        "Alpha",
        "Alpha",
        "Alpha",
        "Beta",
        "Beta",
    ]


def test_pages_documents_with_cursor_and_offset(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    first = client.get("/api/brain/embeddings", params={"limit": 3}).json()
    assert len(first["items"]) == 3
    assert first["next_cursor"]

    second = client.get(
        "/api/brain/embeddings",
        params={"limit": 3, "cursor": first["next_cursor"]},
    ).json()
    assert [item["id"] for item in second["items"]] == [
        "source:blank",
        "source:paper",
        "source:plain",
    ]
    by_offset = client.get(
        "/api/brain/embeddings", params={"limit": 3, "offset": 3}
    ).json()
    assert [item["id"] for item in by_offset["items"]] == [
        item["id"] for item in second["items"]
    ]

    seen: list[tuple[str, str]] = []
    cursor = None
    for _page in range(10):
        params: dict[str, Any] = {"limit": 3}
        if cursor is not None:
            params["cursor"] = cursor
        page = client.get("/api/brain/embeddings", params=params).json()
        seen.extend((item["id"], item["notebook_id"]) for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 8
    assert len(set(seen)) == 8

    both = client.get(
        "/api/brain/embeddings",
        params={"cursor": first["next_cursor"], "offset": 1},
    )
    assert both.status_code == 400
    assert (
        client.get(
            "/api/brain/embeddings", params={"cursor": "not-a-cursor"}
        ).status_code
        == 400
    )
    assert client.get("/api/brain/embeddings", params={"limit": 0}).status_code == 422
    assert client.get("/api/brain/embeddings", params={"limit": 201}).status_code == 422


def test_since_filters_on_updated(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    body = client.get(
        "/api/brain/embeddings", params={"since": "2026-02-01T00:00:00Z"}
    ).json()

    assert [item["id"] for item in body["items"]] == [
        "source:blank",
        "source:paper",
        "source:plain",
        "source:beta",
    ]
    assert (
        client.get("/api/brain/embeddings", params={"since": "not-a-date"}).status_code
        == 400
    )
    future = client.get(
        "/api/brain/embeddings",
        params={"since": "2099-01-01T00:00:00Z", "notebooks": "Nope"},
    ).json()
    assert future["items"] == []
    assert future["missing_notebooks"] == ["Nope"]


def test_chunk_text_endpoint_returns_one_passage(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    source = client.get("/api/brain/chunks/source_embedding:c1")
    assert source.status_code == 200
    body = source.json()
    assert body == {
        "chunk_id": "source_embedding:c1",
        "parent_id": "source:paper",
        "order": 0,
        "char_start": 0,
        "char_end": len(CHUNK_ONE),
        "text": CHUNK_ONE,
    }

    note = client.get("/api/brain/chunks/note:embedded").json()
    assert note["parent_id"] == "note:embedded"
    assert note["order"] == 0
    assert note["char_start"] == 0
    assert note["char_end"] == len(NOTE_BODY)
    assert note["text"] == NOTE_BODY

    assert client.get("/api/brain/chunks/source_embedding:missing").status_code == 404
    assert client.get("/api/brain/chunks/note:bare").status_code == 404
    assert client.get("/api/brain/chunks/notebook:alpha").status_code == 404


def test_graph_chunk_route_reads_one_stored_passage(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    note = client.get("/api/brain/chunk/note:embedded")
    assert note.status_code == 200
    assert note.json()["text"] == NOTE_BODY
    assert note.json()["chunk_id"] == "note:embedded"
    assert note.json()["parent_id"] == "note:embedded"

    source = client.get("/api/brain/chunk/source_embedding:c1")
    assert source.status_code == 200
    assert source.json()["text"] == CHUNK_ONE
    assert "secret" not in source.text

    before = len(calls)
    missing = client.get("/api/brain/chunk/notebook:alpha")
    assert missing.status_code == 404
    traversal = client.get("/api/brain/chunk/note:..%2F..%2Fsecret")
    assert traversal.status_code == 404
    blank = client.get("/api/brain/chunk/note:")
    assert blank.status_code == 404
    assert len(calls) == before


def test_embeddings_response_does_not_include_text(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    response = client.get("/api/brain/embeddings")
    body = response.json()

    assert set(body) == TOP_KEYS
    assert body["items"]
    for item in body["items"]:
        assert set(item) == ITEM_KEYS
        for chunk in item["chunks"]:
            assert set(chunk) == CHUNK_KEYS
    for secret in SECRETS:
        assert secret not in response.text

    embed_queries = [call for call in calls if "source_embedding" in call["query"]]
    assert len(embed_queries) == 1
    assert "content" in embed_queries[0]["query"]


def test_chunk_vectors_are_loaded_only_for_the_page(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    page = client.get("/api/brain/embeddings", params={"limit": 1, "offset": 4}).json()
    assert page["items"][0]["id"] == "source:paper"

    embed_queries = [call for call in calls if "source_embedding" in call["query"]]
    assert len(embed_queries) == 1
    assert _bound(embed_queries[0]["vars"]["source_ids"]) == {"source:paper"}

    calls.clear()
    notes_only = client.get("/api/brain/embeddings", params={"limit": 1}).json()
    assert notes_only["items"][0]["kind"] == "note"
    assert not any("source_embedding" in call["query"] for call in calls)


def test_queries_are_batched(api: tuple[TestClient, list]) -> None:
    client, calls = api
    assert client.get("/api/brain/embeddings").status_code == 200

    assert sum("FROM notebook" in call["query"] for call in calls) == 1
    assert sum("FROM artifact" in call["query"] for call in calls) == 1
    assert sum("FROM reference" in call["query"] for call in calls) == 1
    assert sum("source_embedding" in call["query"] for call in calls) == 1
    assert sum("FROM note WHERE" in call["query"] for call in calls) == 1

    embed = next(call for call in calls if "source_embedding" in call["query"])
    assert _bound(embed["vars"]["source_ids"]) == {
        "source:paper",
        "source:plain",
        "source:blank",
        "source:beta",
    }


def test_model_is_null_when_no_default_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _calls = _client(monkeypatch, model_id=None)
    body = client.get("/api/brain/embeddings").json()
    assert body["model"] is None
    assert body["items"]


def _note_row(note_id: str, content: str, embedding: Optional[list[float]]) -> dict:
    return {
        "note": {
            "id": note_id,
            "title": note_id,
            "content": content,
            "embedding": embedding,
            "updated": "2026-03-01T00:00:00",
        },
        "notebook_id": "notebook:alpha",
    }


def test_note_offsets_and_chunk_text_follow_the_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """char_start is the body inside the stored note, and the chunk is that body."""
    front = (
        "\ufeff\r\n---\r\n"
        "title: Garden\r\n"
        "date: 2026-04-01\r\n"
        "publish: true\r\n"
        "summary: FM-SUMMARY-xyz\r\n"
        "tag: garden\r\n"
        "cover: cover.jpg\r\n"
        "slug: garden-notes\r\n"
        "pinned: true\r\n"
        "graph: true\r\n"
        "---\r\n"
    )
    body = "BODY-TOKEN-xyz\r\n"
    content = front + body
    split = split_leading_front_matter(content)
    assert split.found is True
    assert split.text == body
    assert content[split.start : split.end] == body

    empty = "---\ntitle: only\npublish: false\n---\n"
    empty_split = split_leading_front_matter(empty)
    malformed = "---\npublish: true\nno closing fence\nBODY-TOKEN-xyz"
    plain = "note-body-should-not-leak"

    client, _calls = _client(
        monkeypatch,
        notes=[
            _note_row("note:front", content, [0.5, 0.5]),
            _note_row("note:emptybody", empty, [0.2, 0.2]),
            _note_row("note:malformed", malformed, [0.3, 0.3]),
            _note_row("note:plain", plain, [0.4, 0.4]),
        ],
        sources=[],
        embeddings=[],
    )

    listing = client.get("/api/brain/embeddings")
    assert listing.status_code == 200
    listed = listing.json()
    assert "FM-SUMMARY-xyz" not in listing.text
    assert "BODY-TOKEN-xyz" not in listing.text
    assert "publish" not in listing.text

    front_item = _item(listed, "note:front", "Alpha")
    assert front_item["content_hash"] == _sha(content)
    assert front_item["chunks"] == [
        {
            "chunk_id": "note:front",
            "order": 0,
            "char_start": split.start,
            "char_end": split.end,
            "vector": [0.5, 0.5],
        }
    ]
    assert front_item["chunks"][0]["char_start"] > 0
    assert content[split.start : split.end] == body

    empty_item = _item(listed, "note:emptybody", "Alpha")
    assert empty_item["content_hash"] == _sha(empty)
    assert empty_item["chunks"][0]["char_start"] == empty_split.start
    assert empty_item["chunks"][0]["char_end"] == empty_split.end
    assert empty_item["chunks"][0]["char_start"] == empty_item["chunks"][0]["char_end"]

    malformed_item = _item(listed, "note:malformed", "Alpha")
    assert malformed_item["chunks"][0]["char_start"] == 0
    assert malformed_item["chunks"][0]["char_end"] == len(malformed)

    plain_item = _item(listed, "note:plain", "Alpha")
    assert plain_item["chunks"][0]["char_start"] == 0
    assert plain_item["chunks"][0]["char_end"] == len(plain)

    chunk = client.get("/api/brain/chunks/note:front")
    assert chunk.status_code == 200
    assert chunk.json() == {
        "chunk_id": "note:front",
        "parent_id": "note:front",
        "order": 0,
        "char_start": split.start,
        "char_end": split.end,
        "text": body,
    }
    assert "FM-SUMMARY-xyz" not in chunk.json()["text"]
    assert "publish" not in chunk.json()["text"]

    empty_chunk = client.get("/api/brain/chunks/note:emptybody").json()
    assert empty_chunk["text"] == empty_split.text
    assert empty_chunk["char_start"] == empty_split.start
    assert empty_chunk["char_end"] == empty_split.end
    assert "publish" not in (empty_chunk["text"] or "")

    malformed_chunk = client.get("/api/brain/chunks/note:malformed").json()
    assert malformed_chunk["text"] == malformed
    assert malformed_chunk["char_start"] == 0
    assert malformed_chunk["char_end"] == len(malformed)
