"""GET /api/brain/embeddings returns stored vectors and no document text."""

import hashlib
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import PasswordAuthMiddleware
from api.routers.brain_embeddings import router

NOTE_BODY = "note-body-should-not-leak"
SOURCE_BODY = "source-body-should-not-leak"
CHUNK_BODY = "chunk-text-should-not-leak"
UPLOAD_PATH = "/data/secret-upload.pdf"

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

EMBEDDINGS = [
    {
        "source": "source:paper",
        "order": 0,
        "content": CHUNK_BODY,
        "embedding": [1.0, 3.0],
    },
    {
        "source": "source:paper",
        "order": 1,
        "content": "second-chunk-should-not-leak",
        "embedding": [3.0, 7.0],
    },
    {
        "source": "source:beta",
        "order": 0,
        "content": "beta-chunk-should-not-leak",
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
    "chunk_count",
    "vector",
}

SECRETS = [
    NOTE_BODY,
    "bare-note-body",
    "shared-note-body",
    SOURCE_BODY,
    "beta-source-body",
    CHUNK_BODY,
    "second-chunk-should-not-leak",
    "beta-chunk-should-not-leak",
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
        calls.append({"query": compact, "vars": vars})
        if "FROM source_embedding" in compact:
            allowed = _bound((vars or {}).get("source_ids", []))
            return [
                row for row in tables["embeddings"] if str(row.get("source")) in allowed
            ]
        if "FROM artifact" in compact:
            allowed = _bound((vars or {}).get("notebook_ids", []))
            return [
                row for row in tables["notes"] if str(row.get("notebook_id")) in allowed
            ]
        if "FROM reference" in compact:
            allowed = _bound((vars or {}).get("notebook_ids", []))
            return [
                row
                for row in tables["sources"]
                if str(row.get("notebook_id")) in allowed
            ]
        if "FROM notebook" in compact:
            return list(tables["notebooks"])
        raise AssertionError(compact)

    async def fake_defaults(*_args: Any, **_kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(default_embedding_model=model_id)

    async def fake_info(*_args: Any, **_kwargs: Any) -> dict[str, dict[str, str]]:
        if not model_id:
            return {}
        return {model_id: {"name": model_name, "provider": "ollama"}}

    monkeypatch.setattr(
        "api.routers.brain_embeddings.repo_query",
        fake_query,
    )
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
        "/api/brain/embeddings",
        headers={"Authorization": "Bearer wrong-password"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Invalid password"


def test_password_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    client, _calls = _client(monkeypatch, password="notebook-secret")

    response = client.get(
        "/api/brain/embeddings",
        headers={"Authorization": "Bearer notebook-secret"},
    )
    assert response.status_code == 200
    assert response.json()["model"] == "nomic-embed-text"


def test_route_is_registered_and_not_auth_exempt() -> None:
    from api.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/brain/embeddings" in paths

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
    assert note["vector"] == [0.25, 0.75]
    assert note["chunk_count"] == 1
    assert note["content_hash"] == _sha(NOTE_BODY)
    assert note["content_hash"] != _sha("Embedded note")
    assert body["model"] == "nomic-embed-text"
    assert body["dim"] == 2


def test_source_vector_is_the_mean_of_its_chunks(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    paper = _item(body, "source:paper", "Alpha")
    assert paper["kind"] == "source"
    assert paper["chunk_count"] == 2
    assert paper["vector"] == pytest.approx([2.0, 5.0])
    assert paper["content_hash"] == _sha(SOURCE_BODY)
    assert paper["content_hash"] != _sha("Paper")


def test_missing_embedding_is_null(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    bare = _item(body, "note:bare", "Alpha")
    assert bare["vector"] is None
    assert bare["chunk_count"] == 0

    plain = _item(body, "source:plain", "Alpha")
    assert plain["vector"] is None
    assert plain["chunk_count"] == 0
    assert plain["content_hash"] == _sha("Plain source")


def test_filters_by_notebook_name_and_reports_missing(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    response = client.get(
        "/api/brain/embeddings",
        params={"notebooks": " Alpha , alpha , Missing , Missing "},
    )
    assert response.status_code == 200
    body = response.json()

    assert body["missing_notebooks"] == ["alpha", "Missing"]
    assert "Empty" not in body["missing_notebooks"]
    assert {item["notebook_name"] for item in body["items"]} == {"Alpha"}
    assert _item(body, "note:shared", "Alpha")["notebook_id"] == "notebook:alpha"
    assert not any(item["id"] == "source:beta" for item in body["items"])
    assert not any(
        item["id"] == "note:shared" and item["notebook_name"] == "Beta"
        for item in body["items"]
    )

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
    assert not any("FROM artifact" in call["query"] for call in calls)
    assert not any("FROM reference" in call["query"] for call in calls)
    assert not any("FROM source_embedding" in call["query"] for call in calls)


def test_blank_notebooks_param_means_all(api: tuple[TestClient, list]) -> None:
    client, _calls = api
    everything = client.get("/api/brain/embeddings").json()
    blank = client.get("/api/brain/embeddings", params={"notebooks": " , "}).json()

    assert blank["missing_notebooks"] == []
    assert [item["id"] for item in blank["items"]] == [
        item["id"] for item in everything["items"]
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
    assert shared[0]["vector"] == shared[1]["vector"] == [1.0, 1.0]
    assert shared[0]["content_hash"] == shared[1]["content_hash"]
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


def test_duplicate_notebook_names_are_all_included(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _calls = _client(
        monkeypatch,
        notebooks=[
            {"id": "notebook:one", "name": "Same"},
            {"id": "notebook:two", "name": "Same"},
        ],
        notes=[
            {
                "note": {
                    "id": "note:a",
                    "title": "A",
                    "content": "a-body",
                    "embedding": [1.0, 0.0],
                    "updated": "2026-01-01",
                },
                "notebook_id": "notebook:one",
            },
            {
                "note": {
                    "id": "note:b",
                    "title": "B",
                    "content": "b-body",
                    "embedding": [0.0, 1.0],
                    "updated": "2026-01-01",
                },
                "notebook_id": "notebook:two",
            },
        ],
        sources=[],
        embeddings=[],
    )
    body = client.get("/api/brain/embeddings", params={"notebooks": "Same"}).json()

    assert body["missing_notebooks"] == []
    assert {item["notebook_id"] for item in body["items"]} == {
        "notebook:one",
        "notebook:two",
    }


def test_content_hash_falls_back_to_the_title(
    api: tuple[TestClient, list],
) -> None:
    client, _calls = api
    body = client.get("/api/brain/embeddings").json()

    blank = _item(body, "source:blank", "Alpha")
    assert blank["content_hash"] == _sha("Blank text source")
    assert blank["content_hash"] != _sha("   ")


def test_response_does_not_include_note_or_source_text(
    api: tuple[TestClient, list],
) -> None:
    client, calls = api
    response = client.get("/api/brain/embeddings")
    body = response.json()

    assert set(body) == {"model", "dim", "items", "missing_notebooks"}
    assert body["items"]
    for item in body["items"]:
        assert set(item) == ITEM_KEYS
    for secret in SECRETS:
        assert secret not in response.text

    embed_queries = [call for call in calls if "FROM source_embedding" in call["query"]]
    assert len(embed_queries) == 1
    assert "content" not in embed_queries[0]["query"]
    assert "full_text" not in embed_queries[0]["query"]


def test_queries_are_batched(api: tuple[TestClient, list]) -> None:
    client, calls = api
    assert client.get("/api/brain/embeddings").status_code == 200

    assert sum("FROM notebook" in call["query"] for call in calls) == 1
    assert sum("FROM artifact" in call["query"] for call in calls) == 1
    assert sum("FROM reference" in call["query"] for call in calls) == 1
    assert sum("FROM source_embedding" in call["query"] for call in calls) == 1

    artifact = next(call for call in calls if "FROM artifact" in call["query"])
    reference = next(call for call in calls if "FROM reference" in call["query"])
    assert "FETCH note" in artifact["query"]
    assert "FETCH source" in reference["query"]

    embed = next(call for call in calls if "FROM source_embedding" in call["query"])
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
