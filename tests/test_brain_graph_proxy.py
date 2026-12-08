"""The graph proxy forwards only the whitelisted brain-sync routes."""

import socket
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from loguru import logger

from api.auth import PasswordAuthMiddleware
from api.routers import brain_graph
from api.routers.brain_graph import router
from tests.fake_brain_graph import start_background

TOKEN = "test-brain-token"


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return app


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def brain():
    server = start_background(TOKEN)
    yield server
    server.close()


def _client_for(brain, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("BRAIN_GRAPH_URL", brain.base_url)
    monkeypatch.setenv("BRAIN_TOKEN", TOKEN)
    return TestClient(_app())


@pytest.fixture
def client(brain, monkeypatch):
    return _client_for(brain, monkeypatch)


def test_timeout_is_five_seconds():
    assert brain_graph._TIMEOUT.connect == 5.0
    assert brain_graph._TIMEOUT.read == 5.0
    assert brain_graph._TIMEOUT.write == 5.0
    assert brain_graph._TIMEOUT.pool == 5.0


def test_not_configured_when_url_or_token_missing(monkeypatch):
    monkeypatch.delenv("BRAIN_GRAPH_URL", raising=False)
    monkeypatch.delenv("BRAIN_TOKEN", raising=False)
    client = TestClient(_app())

    missing_both = client.get("/api/brain/graph")
    assert missing_both.status_code == 503
    assert missing_both.json()["code"] == "graph_not_configured"
    assert missing_both.json()["detail"] != "brain-sync unavailable"

    monkeypatch.setenv("BRAIN_GRAPH_URL", "http://brain-sync:8790")
    missing_token = client.get("/api/brain/graph")
    assert missing_token.status_code == 503
    assert missing_token.json()["code"] == "graph_not_configured"
    assert "http://brain-sync:8790" not in missing_token.text

    monkeypatch.setenv("BRAIN_GRAPH_URL", "   ")
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    blank = client.get("/api/brain/graph")
    assert blank.status_code == 503
    assert "brain-token-do-not-leak" not in blank.text


def test_offline_is_502_and_not_an_auth_failure(monkeypatch):
    monkeypatch.setenv("BRAIN_GRAPH_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        response = TestClient(_app()).get("/api/brain/graph")
    finally:
        logger.remove(sink)

    assert response.status_code == 502
    assert response.json()["detail"] == "brain-sync unavailable"
    assert response.json()["code"] == "graph_offline"
    assert response.status_code != 401
    blob = response.text + "\n".join(messages)
    assert "brain-token-do-not-leak" not in blob


def test_upstream_401_does_not_become_a_notebook_logout(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_GRAPH_URL", brain.base_url)
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    response = TestClient(_app()).get("/api/brain/graph")
    assert response.status_code == 503
    assert response.json()["code"] == "graph_unauthorized"
    assert "brain-token-do-not-leak" not in response.text
    assert "www-authenticate" not in {name.lower() for name in response.headers}


def test_read_timeout_is_unavailable(brain, monkeypatch):
    brain.hang = True
    monkeypatch.setattr(brain_graph, "_TIMEOUT", httpx.Timeout(0.2))
    response = _client_for(brain, monkeypatch).get("/api/brain/graph")
    assert response.status_code == 502
    assert response.json()["detail"] == "brain-sync unavailable"
    assert len(brain.seen) == 1


def test_bypasses_http_proxy(client, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("all_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    response = client.get("/api/brain/graph")
    assert response.status_code == 200
    assert response.json()["nodes"][0]["id"] == "note:alpha"


def test_replaces_the_incoming_authorization_header(client, brain):
    response = client.get(
        "/api/brain/graph",
        headers={"Authorization": "Bearer notebook-password"},
    )
    assert response.status_code == 200
    assert brain.seen[-1]["authorization"] == f"Bearer {TOKEN}"
    assert "notebook-password" not in brain.seen[-1]["authorization"]


def test_forwards_only_the_whitelist_query(client, brain):
    response = client.get(
        "/api/brain/graph",
        params=[
            ("min_score", "0.40"),
            ("kinds", "extends, related"),
            ("notebook", "网站文章"),
            ("notebook", "Voice inbox"),
            ("url", "http://evil.example/secret"),
            ("path", "/sync/run"),
        ],
    )
    assert response.status_code == 200
    assert response.json()["edges"][0]["status"] == "suggested"
    assert response.headers["cache-control"] == "no-store"
    seen = brain.seen[-1]
    assert seen["path"] == "/graph"
    assert seen["method"] == "GET"
    query = parse_qs(seen["query"])
    assert query["min_score"] == ["0.4"]
    assert query["kinds"] == ["extends,related"]
    assert query["notebook"] == ["网站文章", "Voice inbox"]
    assert "url" not in query
    assert "path" not in query
    assert "level" not in query
    assert "evil.example" not in seen["query"]


def test_forwards_level_doc_and_chunk(client, brain):
    chunk = client.get(
        "/api/brain/graph",
        params={"level": "chunk", "min_score": "0.5"},
    )
    assert chunk.status_code == 200
    body = chunk.json()
    ids = [node["id"] for node in body["nodes"]]
    assert "chunk:note:alpha" in ids
    assert "chunk:source_embedding:c1" in ids
    assert body["tau"] == 0.72
    assert body["top_k"] == 8
    similar = next(edge for edge in body["edges"] if edge["type"] == "similar")
    assert similar["kind"] == "related"
    assert similar["score"] == 0.77
    assert similar["source_doc"] == "note:alpha"
    assert similar["target_doc"] == "source:beta"
    assert "status" not in similar
    belongs = next(edge for edge in body["edges"] if edge["type"] == "belongs_to")
    assert "score" not in belongs
    assert "status" not in belongs
    query = parse_qs(brain.seen[-1]["query"])
    assert query["level"] == ["chunk"]
    assert query["min_score"] == ["0.5"]

    doc = client.get("/api/brain/graph", params={"level": "doc"})
    assert doc.status_code == 200
    assert doc.json()["nodes"][0]["id"] == "note:alpha"
    assert parse_qs(brain.seen[-1]["query"])["level"] == ["doc"]

    padded = client.get("/api/brain/graph", params={"level": " chunk "})
    assert padded.status_code == 200
    assert parse_qs(brain.seen[-1]["query"])["level"] == ["chunk"]


def test_blank_level_is_omitted(client, brain):
    response = client.get("/api/brain/graph", params={"level": "  "})
    assert response.status_code == 200
    assert response.json()["nodes"][0]["id"] == "note:alpha"
    assert "level" not in parse_qs(brain.seen[-1]["query"])


def test_invalid_level_is_not_forwarded(client, brain):
    for level in ("token", "DOC", "document", "chunk,doc"):
        response = client.get("/api/brain/graph", params={"level": level})
        assert response.status_code == 400, level
        assert response.json()["code"] == "invalid_query"
    assert brain.seen == []


def test_chunk_edge_status_is_not_forwarded(client, brain):
    response = client.post(
        "/api/brain/graph/edges/chunk:note:alpha/chunk:source_embedding:c1/status",
        json={"status": "accepted"},
    )
    assert response.status_code == 404
    assert brain.seen == []


def test_invalid_query_is_not_forwarded(client, brain):
    bad_score = client.get("/api/brain/graph", params={"min_score": "2"})
    assert bad_score.status_code == 400
    bad_kind = client.get("/api/brain/graph", params={"kinds": "secret"})
    assert bad_kind.status_code == 400
    bad_notebook = client.get("/api/brain/graph", params={"notebook": "line\nbreak"})
    assert bad_notebook.status_code == 400
    assert brain.seen == []


def test_status_updates_the_edge_and_drops_extra_fields(client, brain):
    updated = client.post(
        "/api/brain/graph/edges/note:alpha/source:beta/status",
        json={"status": "accepted", "content": "do not write this into the note"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "accepted"
    assert brain.seen[-1]["path"] == "/edges/note:alpha/source:beta/status"
    assert brain.seen[-1]["method"] == "POST"
    assert brain.seen[-1]["body"] == '{"status":"accepted"}'

    snapshot = client.get("/api/brain/graph")
    assert snapshot.json()["edges"][0]["status"] == "accepted"
    assert snapshot.json()["nodes"][0]["title"] == "笔记甲"


def test_rejected_and_suggested_are_forwarded(client, brain):
    rejected = client.post(
        "/api/brain/graph/edges/note:alpha/source:beta/status",
        json={"status": "rejected"},
    )
    assert rejected.status_code == 200
    suggested = client.post(
        "/api/brain/graph/edges/note:alpha/source:beta/status",
        json={"status": "suggested"},
    )
    assert suggested.status_code == 200
    assert brain.seen[-1]["body"] == '{"status":"suggested"}'


def test_invalid_status_or_id_is_not_forwarded(client, brain):
    bad_status = client.post(
        "/api/brain/graph/edges/note:alpha/source:beta/status",
        json={"status": "deleted"},
    )
    assert bad_status.status_code == 400
    traversal = client.post(
        "/api/brain/graph/edges/note:..%2F..%2Fsync/source:beta/status",
        json={"status": "accepted"},
    )
    assert traversal.status_code == 404
    foreign = client.post(
        "/api/brain/graph/edges/http:%2F%2Fevil.example/source:beta/status",
        json={"status": "accepted"},
    )
    assert foreign.status_code == 404
    assert brain.seen == []


def test_does_not_forward_routes_outside_the_whitelist(client, brain):
    secret = client.get("/api/brain/graph/secret")
    assert secret.status_code == 404
    run = client.post("/api/brain/sync/run")
    assert run.status_code == 404
    arbitrary = client.post("/api/brain/graph/http://evil.example/path")
    assert arbitrary.status_code == 404
    assert brain.seen == []


def test_other_upstream_statuses_pass_through_once(client, brain):
    brain.fail_status = 500
    response = client.get("/api/brain/graph")
    assert response.status_code == 500
    assert response.json()["code"] == "boom"
    assert len(brain.seen) == 1


def test_redirect_is_not_followed(client, brain):
    brain.redirect = True
    response = client.get("/api/brain/graph")
    assert response.status_code == 502
    assert response.json()["detail"] == "brain-sync unavailable"
    assert len(brain.seen) == 1
    assert "location" not in {name.lower() for name in response.headers}


def test_scrubs_the_token_from_an_upstream_body(client, brain):
    brain.leak_token = True
    response = client.get("/api/brain/graph")
    assert response.status_code == 200
    assert TOKEN not in response.text
    assert "[redacted]" in response.text


def test_notebook_password_still_protects_graph_routes(monkeypatch):
    monkeypatch.delenv("BRAIN_GRAPH_URL", raising=False)
    monkeypatch.delenv("BRAIN_TOKEN", raising=False)
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.add_middleware(PasswordAuthMiddleware, excluded_paths=["/", "/health"])
    guarded = TestClient(app)

    blocked = guarded.get("/api/brain/graph")
    assert blocked.status_code == 401
    assert blocked.json()["detail"] == "Missing authorization header"

    allowed = guarded.get(
        "/api/brain/graph",
        headers={"Authorization": "Bearer notebook-secret"},
    )
    assert allowed.status_code == 503
    assert allowed.json()["code"] == "graph_not_configured"


def test_router_is_registered_and_not_auth_exempt():
    from api.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/brain/graph" in paths
    assert "/api/brain/graph/edges/{source_id}/{target_id}/status" in paths

    found = False
    for middleware in app.user_middleware:
        if getattr(middleware.cls, "__name__", "") == "PasswordAuthMiddleware":
            found = True
            excluded = middleware.kwargs.get("excluded_paths", [])
            assert isinstance(excluded, list)
            assert not any(str(path).startswith("/api/brain") for path in excluded)
    assert found


def test_token_is_absent_from_proxy_logs(client):
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="DEBUG")
    try:
        assert client.get("/api/brain/graph").status_code == 200
    finally:
        logger.remove(sink)
    assert TOKEN not in "\n".join(messages)


def test_httpx_client_is_constructed_without_trusting_the_environment(monkeypatch):
    seen: dict[str, Any] = {}
    real = httpx.AsyncClient

    def capture(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", capture)
    monkeypatch.setenv("BRAIN_GRAPH_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("BRAIN_TOKEN", TOKEN)
    TestClient(_app()).get("/api/brain/graph")
    assert seen.get("trust_env") is False
    assert seen.get("follow_redirects") is False
