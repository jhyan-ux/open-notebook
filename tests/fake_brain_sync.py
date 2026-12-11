"""In-process stand-in for brain-sync's internal API.

Used by pytest and by the local screenshot run. The application does not
import this module.
"""

from __future__ import annotations

import argparse
import copy
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

OK_POST_ID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
PENDING_POST_ID = "b2c3d4e5-f6a7-8901-bcde-f12345678901"

MANUAL_FINISHED_AT = "2026-12-07T12:11:00Z"


def sample_state(*, running: bool = False) -> dict[str, Any]:
    """A fresh copy of the sync snapshot the fake serves."""
    return {
        "dry_run": False,
        "enabled": True,
        "running": running,
        "import_done": True,
        "viewpoints_enabled": False,
        "breaker": {"open": False},
        "counts": {
            "post": {"ok": 1, "invalid": 1, "pending": 1, "hidden": 1},
            "memory": {},
        },
        "last_run": {
            "reason": "poll",
            "started_at": "2026-12-07T12:05:08Z",
            "finished_at": "2026-12-07T12:05:10Z",
            "dry_run": False,
            "result": "ok",
            "failed": False,
            "skipped": "",
            "errors": [],
            "counts": {
                "planned": 0,
                "written": 1,
                "unchanged": 4,
                "invalid": 1,
                "deferred": 0,
                "withdrawn": 0,
                "unlinked": 0,
                "imported": 0,
                "memories_written": 0,
            },
        },
        "notes": [
            {
                "note_id": "note:aaaok111111111111",
                "title": "把笔记写到网站上",
                "status": "ok",
                "reason": "",
                "site_post_id": OK_POST_ID,
                "last_synced_at": "2026-12-07T12:05:10Z",
            },
            {
                "note_id": "note:mmmhidden11111111",
                "title": "不公开的备忘",
                "status": "hidden",
                "reason": "笔记没有（或无法识别）publish 字段，同步不会动站点",
                "site_post_id": None,
                "last_synced_at": None,
            },
            {
                "note_id": "note:ppppending1111111",
                "title": "刚改过标题的一篇",
                "status": "pending",
                "reason": "等待下一轮同步",
                "site_post_id": PENDING_POST_ID,
                "last_synced_at": "2026-12-06T02:00:00Z",
            },
            {
                "note_id": "note:zzzinvalid111111",
                "title": "没有日期的草稿",
                "status": "invalid",
                "reason": "date 必须是 YYYY-MM-DD",
                "site_post_id": None,
                "last_synced_at": None,
            },
            {
                "note_id": "note:vvpending11111111",
                "title": "一个观点",
                "status": "pending",
                "reason": "等待同步",
                "kind": "viewpoint",
                "site_post_id": None,
                "last_synced_at": None,
            },
            {
                "note_id": "note:vvhidden111111111",
                "title": "未公开的观点",
                "status": "hidden",
                "reason": "publish 不是 true",
                "kind": "viewpoint",
                "site_post_id": None,
                "last_synced_at": None,
            },
        ],
        "conflicts": [],
        "mappings": [
            {
                "kind": "post",
                "note_id": "note:aaaok111111111111",
                "remote_id": OK_POST_ID,
                "state": "ok",
                "last_error": "",
                "last_write_at": "2026-12-07T12:05:10Z",
            }
        ],
    }


class FakeBrainSync(ThreadingHTTPServer):
    def __init__(self, token: str, host: str, port: int) -> None:
        super().__init__((host, port), _Handler)
        self.daemon_threads = True
        self.token = token
        self.state = sample_state()
        self.running = False
        self.hang = False
        self.hang_seconds = 1.5
        self.redirect = False
        self.fail_status: int | None = None
        self.seen: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return _base_url(self.server_address)

    def close(self) -> None:
        self.shutdown()
        self.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _sync(self) -> FakeBrainSync:
        server = self.server
        if not isinstance(server, FakeBrainSync):
            raise RuntimeError("handler is not bound to FakeBrainSync")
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

    def _record(self, server: FakeBrainSync, parsed: Any, body: bytes) -> None:
        with server.lock:
            server.seen.append(
                {
                    "method": self.command,
                    "path": parsed.path,
                    "query": parsed.query,
                    "authorization": self.headers.get("Authorization"),
                    "body": body.decode("utf-8", errors="replace"),
                }
            )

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

    def _authorized(self, server: FakeBrainSync) -> bool:
        if self.headers.get("Authorization") == f"Bearer {server.token}":
            return True
        self._send_json(
            401,
            {"error": "missing or invalid bearer token", "code": "unauthorized"},
        )
        return False

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        parsed = urlparse(self.path)
        server = self._sync()
        body = self._read_body()
        self._record(server, parsed, body)
        with server.lock:
            hang = server.hang
            hang_seconds = server.hang_seconds
        if hang:
            time.sleep(hang_seconds)
        if not self._authorized(server):
            return
        if parsed.path == "/sync/state" and self.command == "GET":
            self._state(server)
            return
        if parsed.path == "/sync/run" and self.command == "POST":
            self._run(server)
            return
        if parsed.path == "/sync/publish" and self.command == "POST":
            self._publish(server, body)
            return
        self._send_json(404, {"error": "not found", "code": "not_found"})

    def _state(self, server: FakeBrainSync) -> None:
        with server.lock:
            if server.redirect:
                self.send_response(302)
                location = f"{server.base_url}/sync/state-followed"
                self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if server.fail_status is not None:
                self._send_json(
                    server.fail_status,
                    {"error": "upstream failed", "code": "boom"},
                )
                return
            payload = copy.deepcopy(server.state)
            payload["running"] = server.running
        self._send_json(200, payload)

    def _run(self, server: FakeBrainSync) -> None:
        with server.lock:
            if server.running:
                self._send_json(
                    409,
                    {"error": "已有一轮同步在跑", "code": "running"},
                )
                return
            last_run = server.state["last_run"]
            last_run["reason"] = "manual"
            last_run["started_at"] = "2026-12-07T12:10:58Z"
            last_run["finished_at"] = MANUAL_FINISHED_AT
            last_run["result"] = "ok"
            last_run["failed"] = False
            last_run["skipped"] = ""
            last_run["errors"] = []
            payload = {
                "reason": "manual",
                "dry_run": False,
                "started_at": last_run["started_at"],
                "finished_at": last_run["finished_at"],
                "skipped": "",
                "failed": False,
                "errors": [],
                "planned": [],
                "written": [
                    {
                        "note_id": "note:aaaok111111111111",
                        "remote_id": OK_POST_ID,
                        "title": "把笔记写到网站上",
                    }
                ],
                "unchanged": [],
                "invalid": [
                    {
                        "note_id": "note:zzzinvalid111111",
                        "title": "没有日期的草稿",
                        "error": "date 必须是 YYYY-MM-DD",
                    }
                ],
                "deferred": [],
                "withdrawn": [],
                "unlinked": [],
                "imported": [],
                "memories_written": [],
            }
        self._send_json(200, payload)

    def _publish(self, server: FakeBrainSync, body: bytes) -> None:
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(
                400, {"error": "note_id is required", "code": "invalid_note"}
            )
            return
        note_id = payload.get("note_id") if isinstance(payload, dict) else None
        if not isinstance(note_id, str) or not note_id:
            self._send_json(
                400, {"error": "note_id is required", "code": "invalid_note"}
            )
            return
        with server.lock:
            notes = server.state.get("notes")
            match = None
            if isinstance(notes, list):
                match = next(
                    (
                        item
                        for item in notes
                        if isinstance(item, dict) and item.get("note_id") == note_id
                    ),
                    None,
                )
            if not isinstance(match, dict):
                self._send_json(404, {"error": "note not found", "code": "not_found"})
                return
            # hidden means publish is not true. Viewpoints fail the write.
            if match.get("status") == "hidden":
                self._send_json(
                    400,
                    {"error": "publish 不是 true", "code": "not_published"},
                )
                return
            match["status"] = "ok"
            match["reason"] = ""
            self._send_json(200, {"note_id": note_id, "status": "ok"})


def _base_url(address: tuple[Any, ...] | str) -> str:
    if isinstance(address, str):
        raise RuntimeError("server address is missing a port")
    raw_host, raw_port = address[0], address[1]
    host = raw_host.decode() if isinstance(raw_host, bytes) else str(raw_host)
    return f"http://{host}:{int(raw_port)}"


def start_background(token: str, port: int = 0) -> FakeBrainSync:
    server = FakeBrainSync(token, "127.0.0.1", port)
    thread = threading.Thread(
        target=server.serve_forever, name="fake-brain-sync", daemon=True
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
    raise RuntimeError("fake brain-sync did not start listening")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake brain-sync internal API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--token", required=True)
    parser.add_argument(
        "--running",
        action="store_true",
        help="Report a sync already in progress and reject POST /sync/run with 409",
    )
    args = parser.parse_args()
    server = FakeBrainSync(args.token, args.host, args.port)
    server.running = args.running
    print(f"fake brain-sync at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.close()


if __name__ == "__main__":
    main()
