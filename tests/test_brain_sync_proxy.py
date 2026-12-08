"""The sync proxy forwards only the whitelisted brain-sync routes."""

import socket
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from loguru import logger

from api.auth import PasswordAuthMiddleware
from api.routers import brain_sync
from api.routers.brain_sync import router
from tests.fake_brain_sync import MANUAL_FINISHED_AT, start_background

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
    assert brain_sync._TIMEOUT.connect == 5.0
    assert brain_sync._TIMEOUT.read == 5.0
    assert brain_sync._TIMEOUT.write == 5.0
    assert brain_sync._TIMEOUT.pool == 5.0


def test_run_read_timeout_is_two_minutes():
    assert brain_sync._RUN_TIMEOUT.read == 120.0
    assert brain_sync._RUN_TIMEOUT.connect == 5.0
    assert brain_sync._RUN_TIMEOUT.write == 5.0
    assert brain_sync._RUN_TIMEOUT.pool == 5.0


def test_slow_run_is_not_cut_off_by_the_state_timeout(brain, monkeypatch):
    seen: list[httpx.Timeout] = []
    real = httpx.AsyncClient

    def capture(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        timeout = kwargs.get("timeout")
        if isinstance(timeout, httpx.Timeout):
            seen.append(timeout)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", capture)
    brain.hang = True
    brain.hang_seconds = 0.4
    monkeypatch.setattr(brain_sync, "_TIMEOUT", httpx.Timeout(0.2))
    client = _client_for(brain, monkeypatch)

    ran = client.post("/api/brain/sync/run")
    assert ran.status_code == 200
    assert ran.json()["reason"] == "manual"
    assert ran.json()["failed"] is False
    assert seen[-1].read == 120.0
    assert seen[-1].connect == 5.0
    assert seen[-1].write == 5.0
    assert seen[-1].pool == 5.0

    state = client.get("/api/brain/sync/state")
    assert state.status_code == 503
    assert state.json()["code"] == "sync_offline"
    assert seen[-1].read == 0.2


def test_run_connection_failure_stays_offline(monkeypatch):
    monkeypatch.setenv("BRAIN_GRAPH_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    response = TestClient(_app()).post("/api/brain/sync/run")
    assert response.status_code == 503
    assert response.json()["code"] == "sync_offline"
    assert "brain-token-do-not-leak" not in response.text


def test_not_configured_when_url_or_token_missing(monkeypatch):
    monkeypatch.delenv("BRAIN_GRAPH_URL", raising=False)
    monkeypatch.delenv("BRAIN_TOKEN", raising=False)
    client = TestClient(_app())

    missing_both = client.get("/api/brain/sync/state")
    assert missing_both.status_code == 503
    assert missing_both.json()["code"] == "sync_not_configured"

    monkeypatch.setenv("BRAIN_GRAPH_URL", "http://brain-sync:8790")
    missing_token = client.get("/api/brain/sync/state")
    assert missing_token.status_code == 503
    assert missing_token.json()["code"] == "sync_not_configured"
    assert "http://brain-sync:8790" not in missing_token.text

    monkeypatch.setenv("BRAIN_GRAPH_URL", "   ")
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    blank = client.get("/api/brain/sync/state")
    assert blank.status_code == 503
    assert "brain-token-do-not-leak" not in blank.text


def test_offline_is_not_an_auth_failure(monkeypatch):
    monkeypatch.setenv("BRAIN_GRAPH_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        response = TestClient(_app()).get("/api/brain/sync/state")
    finally:
        logger.remove(sink)

    assert response.status_code == 503
    assert response.json()["code"] == "sync_offline"
    assert response.status_code != 401
    blob = response.text + "\n".join(messages)
    assert "brain-token-do-not-leak" not in blob


def test_upstream_401_does_not_become_a_notebook_logout(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_GRAPH_URL", brain.base_url)
    monkeypatch.setenv("BRAIN_TOKEN", "brain-token-do-not-leak")
    response = TestClient(_app()).get("/api/brain/sync/state")
    assert response.status_code == 503
    assert response.json()["code"] == "sync_unauthorized"
    assert "brain-token-do-not-leak" not in response.text
    assert "www-authenticate" not in {name.lower() for name in response.headers}


def test_read_timeout_is_offline(brain, monkeypatch):
    brain.hang = True
    monkeypatch.setattr(brain_sync, "_TIMEOUT", httpx.Timeout(0.2))
    response = _client_for(brain, monkeypatch).get("/api/brain/sync/state")
    assert response.status_code == 503
    assert response.json()["code"] == "sync_offline"


def test_bypasses_http_proxy(client, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("all_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    response = client.get("/api/brain/sync/state")
    assert response.status_code == 200
    assert response.json()["last_run"]["result"] == "ok"


def test_replaces_the_incoming_authorization_header(client, brain):
    response = client.get(
        "/api/brain/sync/state",
        headers={"Authorization": "Bearer notebook-password"},
    )
    assert response.status_code == 200
    assert brain.seen[-1]["authorization"] == f"Bearer {TOKEN}"
    assert "notebook-password" not in brain.seen[-1]["authorization"]


def test_state_is_forwarded_without_the_query_string(client, brain):
    response = client.get("/api/brain/sync/state", params={"slug": "do-not-forward"})
    assert response.status_code == 200
    body = response.json()
    assert body["conflicts"] == []
    assert body["breaker"] == {"open": False}
    assert body["notes"][0]["note_id"] == "note:aaaok111111111111"
    assert response.headers["cache-control"] == "no-store"
    assert brain.seen[-1]["path"] == "/sync/state"
    assert brain.seen[-1]["query"] == ""
    assert brain.seen[-1]["method"] == "GET"


def test_run_updates_state_and_posts_an_empty_object(client, brain):
    ran = client.post("/api/brain/sync/run", json={"ignored": True})
    assert ran.status_code == 200
    assert ran.json()["reason"] == "manual"
    assert ran.json()["failed"] is False
    assert brain.seen[-1]["path"] == "/sync/run"
    assert brain.seen[-1]["method"] == "POST"
    assert brain.seen[-1]["body"] == "{}"

    state = client.get("/api/brain/sync/state")
    assert state.status_code == 200
    assert state.json()["last_run"]["reason"] == "manual"
    assert state.json()["last_run"]["finished_at"] == MANUAL_FINISHED_AT


def test_running_conflict_is_passed_through(client, brain):
    brain.running = True
    response = client.post("/api/brain/sync/run")
    assert response.status_code == 409
    assert response.json()["code"] == "running"
    assert response.json()["error"]
    state = client.get("/api/brain/sync/state")
    assert state.json()["running"] is True


def test_other_upstream_statuses_pass_through(client, brain):
    brain.fail_status = 500
    response = client.get("/api/brain/sync/state")
    assert response.status_code == 500
    assert response.json()["code"] == "boom"


def test_redirect_is_not_followed(client, brain):
    brain.redirect = True
    response = client.get("/api/brain/sync/state")
    assert response.status_code == 503
    assert response.json()["code"] == "sync_offline"
    assert len(brain.seen) == 1
    assert "location" not in {name.lower() for name in response.headers}


def test_does_not_forward_routes_outside_the_whitelist(client, brain):
    publish = client.post("/api/brain/sync/publish", json={"note_id": "note:abc"})
    assert publish.status_code == 404
    resolve = client.post("/api/brain/sync/conflicts/note:abc/resolve")
    assert resolve.status_code == 404
    assert brain.seen == []


def test_scrubs_the_token_from_an_upstream_body(client, brain):
    brain.state["notes"][0]["title"] = TOKEN
    response = client.get("/api/brain/sync/state")
    assert response.status_code == 200
    assert TOKEN not in response.text
    assert "[redacted]" in response.text


def test_notebook_password_still_protects_sync_routes(monkeypatch):
    monkeypatch.delenv("BRAIN_GRAPH_URL", raising=False)
    monkeypatch.delenv("BRAIN_TOKEN", raising=False)
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.add_middleware(PasswordAuthMiddleware, excluded_paths=["/", "/health"])
    guarded = TestClient(app)

    blocked = guarded.get("/api/brain/sync/state")
    assert blocked.status_code == 401
    assert blocked.json()["detail"] == "Missing authorization header"

    allowed = guarded.get(
        "/api/brain/sync/state",
        headers={"Authorization": "Bearer notebook-secret"},
    )
    assert allowed.status_code == 503
    assert allowed.json()["code"] == "sync_not_configured"


def test_router_is_registered_and_not_auth_exempt():
    from api.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/brain/sync/state" in paths
    assert "/api/brain/sync/run" in paths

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
        assert client.get("/api/brain/sync/state").status_code == 200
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
    TestClient(_app()).get("/api/brain/sync/state")
    assert seen.get("trust_env") is False
    assert seen.get("follow_redirects") is False
