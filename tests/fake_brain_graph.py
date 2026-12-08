"""In-process stand-in for brain-sync's graph API.

Used by pytest. The application does not import this module.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


def sample_graph() -> dict[str, Any]:
    return {
        "nodes": [
            {
                "id": "note:alpha",
                "kind": "note",
                "title": "笔记甲",
                "notebook": "网站文章",
                "degree": 2,
                "updated": "2026-12-07T12:00:00Z",
            },
            {
                "id": "source:beta",
                "kind": "source",
                "title": "语音乙",
                "notebook": "Voice inbox",
                "degree": 1,
                "updated": "2026-12-07T12:00:00Z",
            },
        ],
        "edges": [
            {
                "source": "note:alpha",
                "target": "source:beta",
                "kind": "related",
                "score": 0.82,
                "reason": "都在说同步",
                "status": "suggested",
            }
        ],
        "generated_at": "2026-12-07T12:00:00Z",
        "stale": False,
    }


def sample_chunk_graph() -> dict[str, Any]:
    """Chunk-level snapshot: chunk nodes, document anchors, belongs_to, similar."""
    return {
        "nodes": [
            {
                "id": "chunk:note:alpha",
                "kind": "chunk",
                "chunk_id": "note:alpha",
                "doc_id": "note:alpha",
                "doc_kind": "note",
                "doc_title": "笔记甲",
                "notebook": "网站文章",
                "order": 0,
                "char_start": 0,
                "char_end": 18,
                "chars": 18,
                "text_preview": "笔记里也在说同步",
                "degree": 1,
                "updated": "2026-12-08T00:00:00Z",
            },
            {
                "id": "chunk:source_embedding:c1",
                "kind": "chunk",
                "chunk_id": "source_embedding:c1",
                "doc_id": "source:beta",
                "doc_kind": "source",
                "doc_title": "语音乙",
                "notebook": "Voice inbox",
                "order": 3,
                "char_start": 12,
                "char_end": 24,
                "chars": 12,
                "text_preview": "第一段在说同步",
                "degree": 1,
                "updated": "2026-12-08T00:00:00Z",
            },
            {
                "id": "note:alpha",
                "kind": "note",
                "title": "笔记甲",
                "notebook": "网站文章",
                "degree": 1,
                "chunk_count": 1,
                "has_vectors": True,
                "updated": "2026-12-08T00:00:00Z",
            },
            {
                "id": "source:beta",
                "kind": "source",
                "title": "语音乙",
                "notebook": "Voice inbox",
                "degree": 1,
                "chunk_count": 1,
                "has_vectors": True,
                "updated": "2026-12-08T00:00:00Z",
            },
        ],
        "edges": [
            {
                "source": "chunk:note:alpha",
                "target": "note:alpha",
                "type": "belongs_to",
            },
            {
                "source": "chunk:source_embedding:c1",
                "target": "source:beta",
                "type": "belongs_to",
            },
            {
                "source": "chunk:note:alpha",
                "target": "chunk:source_embedding:c1",
                "type": "similar",
                "kind": "related",
                "score": 0.77,
                "source_doc": "note:alpha",
                "target_doc": "source:beta",
            },
        ],
        "doc_edges": [],
        "counts": {"nodes": 4, "edges": 3},
        "tau": 0.72,
        "top_k": 8,
        "generated_at": "2026-12-08T00:00:00Z",
        "stale": False,
        "missing_vectors": [],
    }


class FakeBrainGraph(ThreadingHTTPServer):
    def __init__(self, token: str, host: str, port: int) -> None:
        super().__init__((host, port), _Handler)
        self.daemon_threads = True
        self.token = token
        self.graph = sample_graph()
        self.hang = False
        self.hang_seconds = 1.5
        self.redirect = False
        self.fail_status: int | None = None
        self.leak_token = False
        self.seen: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        address = self.server_address
        if isinstance(address, str):
            raise RuntimeError("server address is missing a port")
        raw_host, raw_port = address[0], address[1]
        host = raw_host.decode() if isinstance(raw_host, bytes) else str(raw_host)
        return f"http://{host}:{int(raw_port)}"

    def close(self) -> None:
        self.shutdown()
        self.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _graph(self) -> FakeBrainGraph:
        server = self.server
        if not isinstance(server, FakeBrainGraph):
            raise RuntimeError("handler is not bound to FakeBrainGraph")
        return server

    def _read_body(self) -> bytes:
        length = self.headers.get("Content-Length")
        if not length or not length.isdigit():
            return b""
        remaining = int(length)
        chunks: list[bytes] = []
        while remaining:
            chunk = self.rfile.read(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if status == 401:
            self.send_header("WWW-Authenticate", 'Bearer realm="brain-sync"')
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        parsed = urlparse(self.path)
        server = self._graph()
        body = self._read_body()
        with server.lock:
            server.seen.append(
                {
                    "method": self.command,
                    "path": unquote(parsed.path),
                    "query": parsed.query,
                    "authorization": self.headers.get("Authorization"),
                    "body": body.decode("utf-8", errors="replace"),
                }
            )
            hang = server.hang
            hang_seconds = server.hang_seconds
        if hang:
            time.sleep(hang_seconds)
        if self.headers.get("Authorization") != f"Bearer {server.token}":
            self._send_json(
                401,
                {"error": "missing or invalid bearer token", "code": "unauthorized"},
            )
            return
        path = unquote(parsed.path)
        if path == "/graph" and self.command == "GET":
            self._graph_snapshot(server)
            return
        if (
            path.startswith("/edges/")
            and path.endswith("/status")
            and self.command == "POST"
        ):
            self._set_status(server, path, body)
            return
        self._send_json(404, {"error": "not found", "code": "not_found"})

    def _graph_snapshot(self, server: FakeBrainGraph) -> None:
        with server.lock:
            if server.redirect:
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1/redirected")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if server.fail_status is not None:
                self._send_json(
                    server.fail_status,
                    {"error": "upstream failed", "code": "boom"},
                )
                return
            level = parse_qs(urlparse(self.path).query).get("level", [None])[0]
            if level == "chunk":
                payload = sample_chunk_graph()
            else:
                payload = json.loads(json.dumps(server.graph))
            if server.leak_token:
                payload["leak"] = server.token
        self._send_json(200, payload)

    def _set_status(self, server: FakeBrainGraph, path: str, body: bytes) -> None:
        parts = path.strip("/").split("/")
        # edges/{a}/{b}/status
        if len(parts) != 4:
            self._send_json(404, {"error": "not found", "code": "not_found"})
            return
        source, target = parts[1], parts[2]
        try:
            payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            payload = {}
        status = payload.get("status") if isinstance(payload, dict) else None
        with server.lock:
            edges = server.graph["edges"]
            for edge in edges:
                if edge["source"] == source and edge["target"] == target:
                    edge["status"] = status
                    self._send_json(
                        200, {"source": source, "target": target, "status": status}
                    )
                    return
        self._send_json(404, {"error": "not found", "code": "not_found"})


def start_background(token: str, port: int = 0) -> FakeBrainGraph:
    server = FakeBrainGraph(token, "127.0.0.1", port)
    thread = threading.Thread(
        target=server.serve_forever, name="fake-brain-graph", daemon=True
    )
    server._thread = thread
    thread.start()
    base = server.base_url
    host = base.removeprefix("http://").rsplit(":", 1)[0]
    bound_port = int(base.rsplit(":", 1)[1])
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            with socket.create_connection((host, bound_port), timeout=0.2):
                return server
        except OSError:
            time.sleep(0.02)
    server.close()
    raise RuntimeError("fake brain-graph did not start listening")
