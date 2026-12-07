"""The voice proxy forwards only the whitelisted internal routes."""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from loguru import logger

from api.auth import PasswordAuthMiddleware
from api.routers.brain_voice import router
from tests.fake_voice_receiver import (
    DONE_ID,
    FAILED_ID,
    FAILED_NO_AUDIO_ID,
    PROCESSING_ID,
    start_background,
)

TOKEN = "test-voice-token"


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return app


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class _Background:
    def __init__(self, handler: type[BaseHTTPRequestHandler]) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        raw_host = self.server.server_address[0]
        port = int(self.server.server_address[1])
        host = raw_host.decode() if isinstance(raw_host, bytes) else str(raw_host)
        return f"http://{host}:{port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


@pytest.fixture
def voice():
    server = start_background(TOKEN)
    yield server
    server.close()


@pytest.fixture
def client(voice, monkeypatch):
    monkeypatch.setenv("BRAIN_VOICE_URL", voice.base_url)
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", TOKEN)
    return TestClient(_app())


def test_not_configured_when_url_or_token_missing(monkeypatch):
    monkeypatch.delenv("BRAIN_VOICE_URL", raising=False)
    monkeypatch.delenv("VOICE_ADMIN_TOKEN", raising=False)
    client = TestClient(_app())

    missing_both = client.get("/api/brain/voice/stats")
    assert missing_both.status_code == 503
    assert missing_both.json()["code"] == "voice_not_configured"

    monkeypatch.setenv("BRAIN_VOICE_URL", "http://voice-receiver:8788")
    missing_token = client.get("/api/brain/voice/stats")
    assert missing_token.status_code == 503
    assert missing_token.json()["code"] == "voice_not_configured"
    assert "http://voice-receiver:8788" not in missing_token.text

    monkeypatch.setenv("BRAIN_VOICE_URL", "   ")
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", "voice-admin-token-do-not-leak")
    blank = client.get("/api/brain/voice/stats")
    assert blank.status_code == 503
    assert "voice-admin-token-do-not-leak" not in blank.text


def test_offline_is_not_an_auth_failure(monkeypatch):
    monkeypatch.setenv("BRAIN_VOICE_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", "voice-admin-token-do-not-leak")
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        response = TestClient(_app()).get("/api/brain/voice/stats")
    finally:
        logger.remove(sink)

    assert response.status_code == 503
    assert response.json()["code"] == "voice_offline"
    assert response.status_code != 401
    blob = response.text + "\n".join(messages)
    assert "voice-admin-token-do-not-leak" not in blob


def test_upstream_401_does_not_become_a_notebook_logout(voice, monkeypatch):
    monkeypatch.setenv("BRAIN_VOICE_URL", voice.base_url)
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", "voice-admin-token-do-not-leak")
    response = TestClient(_app()).get("/api/brain/voice/stats")
    assert response.status_code == 503
    assert response.json()["code"] == "voice_unauthorized"
    assert "voice-admin-token-do-not-leak" not in response.text
    assert "www-authenticate" not in {name.lower() for name in response.headers}


def test_bypasses_http_proxy(client, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("all_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    response = client.get("/api/brain/voice/stats")
    assert response.status_code == 200
    assert response.json()["counts"]["done"] >= 1


def test_replaces_the_incoming_authorization_header(client, voice):
    response = client.get(
        "/api/brain/voice/stats",
        headers={"Authorization": "Bearer notebook-password"},
    )
    assert response.status_code == 200
    assert voice.seen[-1]["authorization"] == f"Bearer {TOKEN}"
    assert "notebook-password" not in voice.seen[-1]["authorization"]


def test_list_detail_stats_and_cursor(client, voice):
    listing = client.get("/api/brain/voice/items", params={"limit": "2"})
    assert listing.status_code == 200
    body = listing.json()
    assert len(body["items"]) == 2
    assert "transcript" not in body["items"][0]
    assert body["nextCursor"]
    assert listing.headers["cache-control"] == "no-store"

    page = client.get(
        "/api/brain/voice/items",
        params={"limit": "2", "cursor": body["nextCursor"]},
    )
    assert page.status_code == 200
    first_ids = {item["id"] for item in body["items"]}
    second_ids = {item["id"] for item in page.json()["items"]}
    assert first_ids.isdisjoint(second_ids)

    odd_cursor = client.get(
        "/api/brain/voice/items",
        params={"limit": "1", "cursor": "abc+def/zz=="},
    )
    assert odd_cursor.status_code == 400
    assert voice.seen[-1]["query"]["cursor"] == ["abc+def/zz=="]

    filtered = client.get(
        "/api/brain/voice/items",
        params={"status": "pending,processing"},
    )
    assert filtered.status_code == 200
    assert {item["status"] for item in filtered.json()["items"]} == {
        "pending",
        "processing",
    }
    assert voice.seen[-1]["query"]["status"] == ["pending,processing"]

    detail = client.get(f"/api/brain/voice/items/{DONE_ID}")
    assert detail.status_code == 200
    assert "说话人1" in detail.json()["item"]["transcript"]

    stats = client.get("/api/brain/voice/stats")
    assert stats.status_code == 200
    assert stats.json()["counts"]["failed"] == 2
    assert stats.json()["lastSuccessAt"] == "2026-12-07T05:16:08.123Z"


def test_retry_retry_failed_and_kick(client):
    blocked = client.post(f"/api/brain/voice/items/{PROCESSING_ID}/retry")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "invalid_state"

    missing_audio = client.post(f"/api/brain/voice/items/{FAILED_NO_AUDIO_ID}/retry")
    assert missing_audio.status_code == 409
    assert missing_audio.json()["code"] == "audio_missing"

    retried = client.post(f"/api/brain/voice/items/{FAILED_ID}/retry")
    assert retried.status_code == 200
    assert retried.json()["item"]["status"] == "pending"
    assert retried.json()["item"]["attempts"] == 0
    assert "transcript" not in retried.json()["item"]

    # The no-audio failure is still failed; the one above is pending now.
    requeued = client.post("/api/brain/voice/items/retry-failed")
    assert requeued.status_code == 200
    assert requeued.json()["requeued"] == 1
    again = client.post("/api/brain/voice/items/retry-failed")
    assert again.json()["requeued"] == 0

    kicked = client.post("/api/brain/voice/notebook/kick")
    assert kicked.status_code == 200
    assert kicked.json() == {"kicked": True}


def test_delete_removes_the_record_and_keeps_the_notebook_source(client, voice):
    before = len(voice.seen)
    response = client.post(
        "/api/brain/voice/items/delete",
        json={"ids": [DONE_ID, PROCESSING_ID, "abcdef01", FAILED_NO_AUDIO_ID]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["deleted"] == [DONE_ID, FAILED_NO_AUDIO_ID]
    assert body["skipped"] == [
        {"id": PROCESSING_ID, "reason": "processing"},
        {"id": "abcdef01", "reason": "not_found"},
    ]
    forwarded = voice.seen[-1]
    assert forwarded["method"] == "POST"
    assert forwarded["path"] == "/internal/items/delete"
    assert forwarded["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(forwarded["body"]) == {
        "ids": [DONE_ID, PROCESSING_ID, "abcdef01", FAILED_NO_AUDIO_ID]
    }
    assert len(voice.seen) == before + 1
    removed = {entry["id"]: entry for entry in voice.removed}
    assert removed[DONE_ID] == {
        "id": DONE_ID,
        "audio": True,
        "transcript": True,
        "sourceId": "source:x1y2z3",
    }
    assert removed[FAILED_NO_AUDIO_ID]["audio"] is False
    assert removed[FAILED_NO_AUDIO_ID]["sourceId"] is None
    assert all("/source" not in entry["path"] for entry in voice.seen)

    listing = client.get("/api/brain/voice/items", params={"limit": "50"})
    ids = {item["id"] for item in listing.json()["items"]}
    assert DONE_ID not in ids
    assert FAILED_NO_AUDIO_ID not in ids
    assert PROCESSING_ID in ids
    assert client.get(f"/api/brain/voice/items/{DONE_ID}").status_code == 404
    stats = client.get("/api/brain/voice/stats")
    assert stats.json()["counts"]["done"] == 1
    assert stats.json()["counts"]["processing"] == 1
    assert stats.json()["counts"]["failed"] == 1


def test_delete_rejects_a_bad_body_without_forwarding(client, voice):
    before = len(voice.seen)
    cases: list[Any] = [
        {},
        {"ids": []},
        {"ids": "abc"},
        {"ids": [1]},
        {"ids": [None]},
        {"ids": ["ok", 2]},
        {"extra": True},
        [],
        "nope",
    ]
    for payload in cases:
        response = client.post("/api/brain/voice/items/delete", json=payload)
        assert response.status_code == 400, payload
        assert response.json()["code"] == "invalid_body"
        assert TOKEN not in response.text

    raw = client.post(
        "/api/brain/voice/items/delete",
        content=b"not-json",
        headers={"Content-Type": "application/json"},
    )
    assert raw.status_code == 400
    empty = client.post("/api/brain/voice/items/delete", content=b"")
    assert empty.status_code == 400
    too_many = client.post(
        "/api/brain/voice/items/delete",
        json={"ids": [f"{index:08x}" for index in range(201)]},
    )
    assert too_many.status_code == 400
    not_a_delete = client.get("/api/brain/voice/items/delete")
    assert not_a_delete.status_code == 404
    assert len(voice.seen) == before


def test_delete_accepts_two_hundred_ids(client, voice):
    ids = [f"{index:08x}" for index in range(200)]
    response = client.post("/api/brain/voice/items/delete", json={"ids": ids})
    assert response.status_code == 200
    assert response.json()["deleted"] == []
    assert len(response.json()["skipped"]) == 200
    assert {item["reason"] for item in response.json()["skipped"]} == {"not_found"}
    assert voice.seen[-1]["path"] == "/internal/items/delete"
    assert json.loads(voice.seen[-1]["body"])["ids"] == ids


def test_delete_validation_does_not_need_the_voice_service(monkeypatch):
    monkeypatch.delenv("BRAIN_VOICE_URL", raising=False)
    monkeypatch.delenv("VOICE_ADMIN_TOKEN", raising=False)
    api = TestClient(_app())
    bad = api.post("/api/brain/voice/items/delete", json={"ids": []})
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_body"
    offline = api.post("/api/brain/voice/items/delete", json={"ids": ["abc"]})
    assert offline.status_code == 503
    assert offline.json()["code"] == "voice_not_configured"


def test_fake_delete_rejects_a_bad_body(voice):
    response = httpx.post(
        f"{voice.base_url}/internal/items/delete",
        json={"ids": []},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_body"


def test_audio_range_head_and_passthrough(client, voice):
    full = client.get(f"/api/brain/voice/items/{DONE_ID}/audio")
    assert full.status_code == 200
    assert full.headers["content-type"].startswith("audio/wav")
    assert full.headers["accept-ranges"] == "bytes"
    assert full.content == voice.audio

    partial = client.get(
        f"/api/brain/voice/items/{DONE_ID}/audio",
        headers={"Range": "bytes=0-3"},
    )
    assert partial.status_code == 206
    assert partial.headers["content-range"].startswith("bytes 0-3/")
    assert partial.content == voice.audio[:4]
    assert voice.seen[-1]["range"] == "bytes=0-3"

    suffix = client.get(
        f"/api/brain/voice/items/{DONE_ID}/audio",
        headers={"Range": "bytes=-4"},
    )
    assert suffix.status_code == 206
    assert suffix.content == voice.audio[-4:]

    multipart = client.get(
        f"/api/brain/voice/items/{DONE_ID}/audio",
        headers={"Range": "bytes=0-1,5-6"},
    )
    assert multipart.status_code == 200
    assert multipart.content == voice.audio

    unsatisfiable = client.get(
        f"/api/brain/voice/items/{DONE_ID}/audio",
        headers={"Range": "bytes=-0"},
    )
    assert unsatisfiable.status_code == 416
    assert unsatisfiable.headers["content-range"].startswith("bytes */")
    assert unsatisfiable.json()["code"] == "range_not_satisfiable"

    head = client.head(f"/api/brain/voice/items/{DONE_ID}/audio")
    assert head.status_code == 200
    assert head.content == b""
    assert head.headers["content-type"].startswith("audio/wav")
    assert int(head.headers["content-length"]) == len(voice.audio)
    assert any(entry["method"] == "HEAD" for entry in voice.seen)


def test_unknown_paths_and_bad_ids_are_not_forwarded(client, voice):
    before = len(voice.seen)
    unknown = client.get("/api/brain/voice/upload")
    assert unknown.status_code == 404
    upper = client.get("/api/brain/voice/items/ABCDEF01")
    assert upper.status_code == 404
    too_long = client.get("/api/brain/voice/items/" + ("a" * 33))
    assert too_long.status_code == 404
    assert len(voice.seen) == before

    missing = client.get("/api/brain/voice/items/" + ("b" * 32))
    assert missing.status_code == 404
    assert voice.seen[-1]["path"] == "/internal/items/" + ("b" * 32)


def test_response_scrubs_a_token_echoed_by_upstream(monkeypatch):
    token = "voice-admin-token-do-not-leak"

    class Echo(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            body = json.dumps({"echo": self.headers.get("Authorization", "")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = _Background(Echo)
    monkeypatch.setenv("BRAIN_VOICE_URL", server.base_url)
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", token)
    try:
        response = TestClient(_app()).get("/api/brain/voice/stats")
    finally:
        server.close()

    assert response.status_code == 200
    assert token not in response.text
    assert "[redacted]" in response.text


def test_does_not_follow_redirects(monkeypatch):
    class Redirect(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/stolen")
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = _Background(Redirect)
    monkeypatch.setenv("BRAIN_VOICE_URL", server.base_url)
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", TOKEN)
    try:
        response = TestClient(_app()).get("/api/brain/voice/stats")
    finally:
        server.close()

    assert response.status_code == 503
    assert response.json()["code"] == "voice_offline"
    assert "stolen" not in response.text
    assert "location" not in {name.lower() for name in response.headers}


def test_audio_is_streamed_before_the_rest_of_the_file(monkeypatch):
    """The proxy yields the first bytes before the upstream file is finished.

    The TestClient buffers the ASGI body, so the clock is inside the
    generator that talks to voice-receiver, not around the test client.
    """
    from api.routers import brain_voice

    marks: dict[str, float] = {}

    class Slow(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                self.send_response(401)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            first = b"HELLO"
            rest = b"WORLD" * 50
            body = first + rest
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(first)
            self.wfile.flush()
            time.sleep(1.0)
            marks["rest_sent"] = time.monotonic()
            self.wfile.write(rest)
            self.wfile.flush()

    real_iter = brain_voice._iter_bytes

    async def watching(response: httpx.Response, client: httpx.AsyncClient):
        async for chunk in real_iter(response, client):
            marks.setdefault("first_yield", time.monotonic())
            yield chunk

    monkeypatch.setattr(brain_voice, "_iter_bytes", watching)
    server = _Background(Slow)
    monkeypatch.setenv("BRAIN_VOICE_URL", server.base_url)
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", TOKEN)
    try:
        response = TestClient(_app()).get("/api/brain/voice/items/29728ef3/audio")
    finally:
        server.close()

    assert response.status_code == 200
    assert response.content.startswith(b"HELLO")
    assert b"WORLD" in response.content
    assert marks["first_yield"] < marks["rest_sent"]


def test_notebook_password_still_protects_voice_routes(monkeypatch):
    monkeypatch.delenv("BRAIN_VOICE_URL", raising=False)
    monkeypatch.delenv("VOICE_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("OPEN_NOTEBOOK_PASSWORD", "notebook-secret")
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.add_middleware(PasswordAuthMiddleware, excluded_paths=["/", "/health"])
    client = TestClient(app)

    blocked = client.get("/api/brain/voice/stats")
    assert blocked.status_code == 401
    assert blocked.json()["detail"] == "Missing authorization header"

    allowed = client.get(
        "/api/brain/voice/stats",
        headers={"Authorization": "Bearer notebook-secret"},
    )
    assert allowed.status_code == 503
    assert allowed.json()["code"] == "voice_not_configured"


def test_router_is_registered_and_not_auth_exempt():
    from api.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/brain/voice/stats" in paths
    assert "/api/brain/voice/items/delete" in paths
    assert "/api/brain/voice/items/{item_id}/audio" in paths
    audio = next(
        route
        for route in app.routes
        if getattr(route, "path", "") == "/api/brain/voice/items/{item_id}/audio"
    )
    methods = getattr(audio, "methods", None)
    assert isinstance(methods, set)
    assert {"GET", "HEAD"} <= methods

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
        assert client.get("/api/brain/voice/stats").status_code == 200
    finally:
        logger.remove(sink)
    assert TOKEN not in "\n".join(messages)


def test_httpx_client_is_constructed_without_trusting_the_environment(monkeypatch):
    """Locks the kwarg even if a future proxy bypass would hide a regression."""
    seen: dict[str, Any] = {}
    real = httpx.AsyncClient

    def capture(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", capture)
    # The assertion runs against a refused port so we do not depend on a server.
    monkeypatch.setenv("BRAIN_VOICE_URL", f"http://127.0.0.1:{_closed_port()}")
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", TOKEN)
    TestClient(_app()).get("/api/brain/voice/stats")
    assert seen.get("trust_env") is False
    assert seen.get("follow_redirects") is False
