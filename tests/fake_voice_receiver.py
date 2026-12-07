"""In-process stand-in for voice-receiver's internal admin API.

Used by pytest and by the local screenshot run. The application does not
import this module.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import socket
import struct
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

DONE_ID = "29728ef3"
FAILED_ID = "b19a04c2"
FAILED_NO_AUDIO_ID = "0aa11ee0"
PENDING_ID = "a1b2c3d4"
PROCESSING_ID = "c0ffee01"
WAITING_ID = "d00d1234"

_STATUSES = ("pending", "processing", "done", "failed")
_FIELDS = (
    "id",
    "status",
    "createdAt",
    "updatedAt",
    "durationSec",
    "bytes",
    "originalName",
    "attempts",
    "maxAttempts",
    "nextAttemptAt",
    "lastError",
    "noteKey",
    "hasAudio",
    "transcriptPreview",
    "sourceId",
    "pushState",
    "pushError",
)


def _item(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "00000000",
        "status": "pending",
        "createdAt": "2026-12-07T00:00:00.000Z",
        "updatedAt": "2026-12-07T00:00:00.000Z",
        "durationSec": None,
        "bytes": None,
        "originalName": None,
        "attempts": 0,
        "maxAttempts": 5,
        "nextAttemptAt": None,
        "lastError": None,
        "noteKey": None,
        "hasAudio": True,
        "transcriptPreview": None,
        "sourceId": None,
        "pushState": None,
        "pushError": None,
        "transcript": None,
    }
    base.update(overrides)
    return base


def sample_items() -> list[dict[str, Any]]:
    """A fresh copy of the recordings the fake serves."""
    transcript = (
        "[00:03] 说话人1：今天把语音页接到笔记本上。\n"
        "[00:11] 说话人2：转写好了就能在来源里打开。"
    )
    return copy.deepcopy(
        [
            _item(
                id=DONE_ID,
                status="done",
                createdAt="2026-12-07T05:16:08.123Z",
                updatedAt="2026-12-07T05:16:08.123Z",
                durationSec=47.3,
                bytes=482113,
                originalName="新录音 12.m4a",
                attempts=1,
                noteKey="2026-12-07/20261207-131608-29728ef3.md",
                transcriptPreview="今天把语音页接到笔记本上。转写好了就能在来源里打开。",
                sourceId="source:x1y2z3",
                pushState="pushed",
                transcript=transcript,
            ),
            _item(
                id=FAILED_ID,
                status="failed",
                createdAt="2026-12-07T04:10:11.020Z",
                updatedAt="2026-12-07T04:25:40.512Z",
                durationSec=12.0,
                bytes=98211,
                attempts=5,
                noteKey="2026-12-07/20261207-121011-b19a04c2.md",
                lastError="STT HTTP 500 volc=55000031: server busy",
            ),
            _item(
                id=PENDING_ID,
                status="pending",
                createdAt="2026-12-07T03:02:00.000Z",
                updatedAt="2026-12-07T03:05:00.000Z",
                durationSec=8.5,
                bytes=64000,
                originalName="语音备忘.m4a",
                attempts=2,
                nextAttemptAt="2026-12-07T03:20:00.000Z",
                lastError="STT timeout",
            ),
            _item(
                id=PROCESSING_ID,
                status="processing",
                createdAt="2026-12-07T02:40:00.000Z",
                updatedAt="2026-12-07T02:41:00.000Z",
                durationSec=30.0,
                bytes=220000,
                originalName="会议片段.m4a",
                attempts=1,
            ),
            _item(
                id=WAITING_ID,
                status="done",
                createdAt="2026-12-06T15:53:26.538Z",
                updatedAt="2026-12-06T15:54:02.114Z",
                durationSec=21.0,
                bytes=150000,
                originalName="晚饭后的想法.m4a",
                attempts=1,
                noteKey="2026-12-06/20261206-235326-d00d1234.md",
                transcriptPreview="笔记已经写好，还没推进笔记本。",
                pushState="waiting",
                transcript="笔记已经写好，还没推进笔记本。",
            ),
            _item(
                id=FAILED_NO_AUDIO_ID,
                status="failed",
                createdAt="2026-12-06T08:00:00.000Z",
                updatedAt="2026-12-06T08:10:00.000Z",
                durationSec=None,
                bytes=None,
                attempts=5,
                hasAudio=False,
                lastError="audio file is gone",
            ),
        ]
    )


def silent_wav(seconds: float = 0.4, rate: int = 8000) -> bytes:
    """A tiny valid PCM WAV so an <audio> element can open it."""
    count = int(seconds * rate)
    data = b"\x00\x00" * count
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(data),
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        rate,
        rate * 2,
        2,
        16,
        b"data",
        len(data),
    )
    return header + data


def _view(item: dict[str, Any], *, detail: bool) -> dict[str, Any]:
    shown = {key: item[key] for key in _FIELDS}
    if detail:
        shown["transcript"] = item.get("transcript")
    return shown


def _encode_cursor(item: dict[str, Any]) -> str:
    raw = json.dumps([item["createdAt"], item["id"]], separators=(",", ":")).encode(
        "utf-8"
    )
    return base64.b64encode(raw).decode("ascii")


def _decode_cursor(raw: str) -> tuple[str, str] | None:
    try:
        padded = raw + "=" * (-len(raw) % 4)
        data = json.loads(base64.b64decode(padded))
    except (ValueError, json.JSONDecodeError):
        return None
    if (
        isinstance(data, list)
        and len(data) == 2
        and all(isinstance(part, str) for part in data)
    ):
        return data[0], data[1]
    return None


def _parse_range(header: str | None, size: int) -> tuple[int, int] | None | str:
    """Inclusive range, None for the whole file, or ``"bad"``."""
    if not header or not header.startswith("bytes="):
        return None
    spec = header[6:].strip()
    if spec == "" or "," in spec:
        return None
    if spec.startswith("-"):
        suffix = spec[1:]
        if not suffix.isdigit() or int(suffix) == 0:
            return "bad"
        count = int(suffix)
        return (max(size - count, 0), size - 1)
    if "-" not in spec:
        return "bad"
    start_s, end_s = spec.split("-", 1)
    if not start_s.isdigit():
        return "bad"
    start = int(start_s)
    if end_s == "":
        end = size - 1
    elif not end_s.isdigit():
        return "bad"
    else:
        end = int(end_s)
    if start >= size or start > end:
        return "bad"
    return (start, min(end, size - 1))


class FakeVoiceServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, token: str, host: str = "127.0.0.1", port: int = 0) -> None:
        super().__init__((host, port), _Handler)
        self.token = token
        self.items = sample_items()
        self.audio = silent_wav(47)
        self.seen: list[dict[str, Any]] = []
        # Records removed by delete. sourceId is kept so a test can see the
        # notebook source was not part of the removal.
        self.removed: list[dict[str, Any]] = []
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

    def _voice(self) -> FakeVoiceServer:
        server = self.server
        if not isinstance(server, FakeVoiceServer):
            raise RuntimeError("handler is not bound to FakeVoiceServer")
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

    def _record(self, voice: FakeVoiceServer, parsed: Any, body: bytes) -> None:
        text = body.decode("utf-8", errors="replace") if body else ""
        with voice.lock:
            voice.seen.append(
                {
                    "method": self.command,
                    "path": parsed.path,
                    "query": parse_qs(parsed.query, keep_blank_values=True),
                    "authorization": self.headers.get("Authorization"),
                    "range": self.headers.get("Range"),
                    "body": text,
                }
            )

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        extra: dict[str, str] | None = None,
        write_body: bool = True,
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if status == 401:
            self.send_header("WWW-Authenticate", 'Bearer realm="voice-internal"')
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if write_body and self.command != "HEAD":
            self.wfile.write(body)

    def _authorized(self, voice: FakeVoiceServer, write_body: bool) -> bool:
        if self.headers.get("Authorization") == f"Bearer {voice.token}":
            return True
        self._send_json(
            401,
            {"error": "missing or invalid bearer token", "code": "unauthorized"},
            write_body=write_body,
        )
        return False

    def do_GET(self) -> None:
        self._dispatch(write_body=True)

    def do_HEAD(self) -> None:
        self._dispatch(write_body=False)

    def do_POST(self) -> None:
        self._dispatch(write_body=True)

    def _dispatch(self, *, write_body: bool) -> None:
        parsed = urlparse(self.path)
        voice = self._voice()
        body = self._read_body()
        self._record(voice, parsed, body)
        if not self._authorized(voice, write_body):
            return
        path = parsed.path
        query = parse_qs(parsed.query, keep_blank_values=True)
        if path == "/internal/items":
            self._items(voice, query, write_body)
            return
        if path == "/internal/items/retry-failed":
            self._retry_failed(voice, write_body)
            return
        if path == "/internal/items/delete":
            self._delete(voice, body, write_body)
            return
        if path == "/internal/stats":
            self._stats(voice, write_body)
            return
        if path == "/internal/notebook/kick":
            self._kick(write_body)
            return
        if path.startswith("/internal/items/") and path.endswith("/audio"):
            item_id = path[len("/internal/items/") : -len("/audio")]
            self._audio(voice, item_id, write_body)
            return
        if path.startswith("/internal/items/") and path.endswith("/retry"):
            item_id = path[len("/internal/items/") : -len("/retry")]
            self._retry_one(voice, item_id, write_body)
            return
        if path.startswith("/internal/items/"):
            self._item(voice, path[len("/internal/items/") :], write_body)
            return
        self._send_json(
            404, {"error": "not found", "code": "not_found"}, write_body=write_body
        )

    def _require(self, method: str, write_body: bool) -> bool:
        if self.command == method or (method == "GET" and self.command == "HEAD"):
            return True
        self._send_json(
            405,
            {"error": "method not allowed", "code": "method_not_allowed"},
            write_body=write_body,
        )
        return False

    def _find(self, voice: FakeVoiceServer, item_id: str) -> dict[str, Any] | None:
        if not item_id or any(char not in "0123456789abcdef" for char in item_id):
            return None
        if len(item_id) > 32:
            return None
        for item in voice.items:
            if item["id"] == item_id:
                return item
        return None

    def _items(
        self, voice: FakeVoiceServer, query: dict[str, list[str]], write_body: bool
    ) -> None:
        if not self._require("GET", write_body):
            return
        status_values = query.get("status", [""])
        status = status_values[0] if status_values else ""
        limit_values = query.get("limit", [])
        cursor_values = query.get("cursor", [])
        with voice.lock:
            items = list(voice.items)
        filtered = items
        if status:
            wanted = [part.strip() for part in status.split(",") if part.strip()]
            if not wanted or any(part not in _STATUSES for part in wanted):
                self._send_json(
                    400,
                    {"error": "unknown status", "code": "invalid_status"},
                    write_body=write_body,
                )
                return
            filtered = [item for item in filtered if item["status"] in set(wanted)]
        ordered = sorted(
            filtered,
            key=lambda item: (item["createdAt"], item["id"]),
            reverse=True,
        )
        if limit_values:
            raw_limit = limit_values[0]
            if not raw_limit.isdigit() or not 1 <= int(raw_limit) <= 200:
                self._send_json(
                    400,
                    {"error": "limit must be 1-200", "code": "invalid_limit"},
                    write_body=write_body,
                )
                return
            limit = int(raw_limit)
        else:
            limit = 50
        start = 0
        if cursor_values and cursor_values[0]:
            decoded = _decode_cursor(cursor_values[0])
            if decoded is None:
                self._send_json(
                    400,
                    {"error": "cursor is not usable", "code": "invalid_cursor"},
                    write_body=write_body,
                )
                return
            created, item_id = decoded
            found = False
            for index, item in enumerate(ordered):
                if item["createdAt"] == created and item["id"] == item_id:
                    start = index + 1
                    found = True
                    break
            if not found:
                self._send_json(
                    400,
                    {"error": "cursor is not usable", "code": "invalid_cursor"},
                    write_body=write_body,
                )
                return
        page = ordered[start : start + limit]
        next_cursor = (
            _encode_cursor(page[-1]) if page and start + limit < len(ordered) else None
        )
        self._send_json(
            200,
            {
                "items": [_view(item, detail=False) for item in page],
                "nextCursor": next_cursor,
            },
            write_body=write_body,
        )

    def _item(self, voice: FakeVoiceServer, item_id: str, write_body: bool) -> None:
        if not self._require("GET", write_body):
            return
        with voice.lock:
            item = self._find(voice, item_id)
            payload = _view(item, detail=True) if item is not None else None
        if payload is None:
            self._send_json(
                404, {"error": "not found", "code": "not_found"}, write_body=write_body
            )
            return
        self._send_json(200, {"item": payload}, write_body=write_body)

    def _retry_one(
        self, voice: FakeVoiceServer, item_id: str, write_body: bool
    ) -> None:
        if self.command != "POST":
            self._send_json(
                405,
                {"error": "method not allowed", "code": "method_not_allowed"},
                write_body=write_body,
            )
            return
        with voice.lock:
            item = self._find(voice, item_id)
            if item is None:
                payload: tuple[int, dict[str, Any]] = (
                    404,
                    {"error": "not found", "code": "not_found"},
                )
            elif item["status"] in {"processing", "done"}:
                payload = (
                    409,
                    {
                        "error": (
                            f"item is {item['status']}; only pending/failed can be retried"
                        ),
                        "code": "invalid_state",
                    },
                )
            elif not item["hasAudio"]:
                payload = (
                    409,
                    {"error": "audio file is missing", "code": "audio_missing"},
                )
            else:
                item["status"] = "pending"
                item["attempts"] = 0
                item["nextAttemptAt"] = None
                item["lastError"] = None
                payload = (200, {"item": _view(item, detail=False)})
        status, body = payload
        self._send_json(status, body, write_body=write_body)

    def _retry_failed(self, voice: FakeVoiceServer, write_body: bool) -> None:
        if self.command != "POST":
            self._send_json(
                405,
                {"error": "method not allowed", "code": "method_not_allowed"},
                write_body=write_body,
            )
            return
        with voice.lock:
            requeued = 0
            for item in voice.items:
                if item["status"] != "failed":
                    continue
                item["status"] = "pending"
                item["attempts"] = 0
                item["nextAttemptAt"] = None
                requeued += 1
        self._send_json(200, {"requeued": requeued}, write_body=write_body)

    def _delete(self, voice: FakeVoiceServer, body: bytes, write_body: bool) -> None:
        if self.command != "POST":
            self._send_json(
                405,
                {"error": "method not allowed", "code": "method_not_allowed"},
                write_body=write_body,
            )
            return
        try:
            payload = json.loads(body) if body else None
        except json.JSONDecodeError:
            payload = None
        ids = payload.get("ids") if isinstance(payload, dict) else None
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 200
            or any(not isinstance(item, str) for item in ids)
        ):
            self._send_json(
                400,
                {
                    "error": "ids must be an array of 1 to 200 strings",
                    "code": "invalid_body",
                },
                write_body=write_body,
            )
            return
        deleted: list[str] = []
        skipped: list[dict[str, str]] = []
        with voice.lock:
            for item_id in ids:
                item = self._find(voice, item_id)
                if item is None:
                    skipped.append({"id": item_id, "reason": "not_found"})
                    continue
                if item["status"] == "processing":
                    skipped.append({"id": item_id, "reason": "processing"})
                    continue
                voice.items.remove(item)
                voice.removed.append(
                    {
                        "id": item_id,
                        "audio": bool(item.get("hasAudio")),
                        "transcript": bool(
                            item.get("noteKey") or item.get("transcript")
                        ),
                        "sourceId": item.get("sourceId"),
                    }
                )
                deleted.append(item_id)
        self._send_json(
            200,
            {"deleted": deleted, "skipped": skipped},
            write_body=write_body,
        )

    def _kick(self, write_body: bool) -> None:
        if self.command != "POST":
            self._send_json(
                405,
                {"error": "method not allowed", "code": "method_not_allowed"},
                write_body=write_body,
            )
            return
        self._send_json(200, {"kicked": True}, write_body=write_body)

    def _stats(self, voice: FakeVoiceServer, write_body: bool) -> None:
        if not self._require("GET", write_body):
            return
        with voice.lock:
            items = list(voice.items)
        counts = {status: 0 for status in _STATUSES}
        for item in items:
            counts[item["status"]] += 1
        done_at = [item["updatedAt"] for item in items if item["status"] == "done"]
        unfinished = [
            item["createdAt"]
            for item in items
            if item["status"] in {"pending", "processing"}
        ]
        errors = [item for item in items if item.get("lastError")]
        errors.sort(key=lambda item: item["updatedAt"], reverse=True)
        last_error = None
        if errors:
            latest = errors[0]
            last_error = {
                "id": latest["id"],
                "at": latest["updatedAt"],
                "message": latest["lastError"],
            }
        unpushed = sum(
            1
            for item in items
            if item["status"] == "done" and item["pushState"] in {"waiting", "retrying"}
        )
        retrying = sum(1 for item in items if item["pushState"] == "retrying")
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        self._send_json(
            200,
            {
                "counts": counts,
                "total": len(items),
                "lastSuccessAt": max(done_at) if done_at else None,
                "oldestUnfinishedAt": min(unfinished) if unfinished else None,
                "lastError": last_error,
                "sttConfigured": True,
                "maxAttempts": 5,
                "notebookSync": {
                    "enabled": True,
                    "unpushed": unpushed,
                    "retrying": retrying,
                },
                "serverTime": now,
            },
            write_body=write_body,
        )

    def _audio(self, voice: FakeVoiceServer, item_id: str, write_body: bool) -> None:
        if self.command not in {"GET", "HEAD"}:
            self._send_json(
                405,
                {"error": "method not allowed", "code": "method_not_allowed"},
                write_body=write_body,
            )
            return
        with voice.lock:
            item = self._find(voice, item_id)
            audio = voice.audio
        if item is None:
            self._send_json(
                404, {"error": "not found", "code": "not_found"}, write_body=write_body
            )
            return
        if not item["hasAudio"]:
            self._send_json(
                404,
                {"error": "audio file is missing", "code": "audio_missing"},
                write_body=write_body,
            )
            return
        size = len(audio)
        parsed = _parse_range(self.headers.get("Range"), size)
        if parsed == "bad":
            self._send_json(
                416,
                {"error": "range not satisfiable", "code": "range_not_satisfiable"},
                extra={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
                write_body=write_body,
            )
            return
        if isinstance(parsed, tuple):
            start, end = parsed
            status = 206
        else:
            start, end = 0, size - 1
            status = 200
        chunk = audio[start : end + 1]
        self.send_response(status)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(chunk)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if write_body and self.command != "HEAD":
            self.wfile.write(chunk)


def _base_url(address: tuple[Any, ...] | str) -> str:
    if isinstance(address, str):
        raise RuntimeError("server address is missing a port")
    raw_host, raw_port = address[0], address[1]
    host = raw_host.decode() if isinstance(raw_host, bytes) else str(raw_host)
    return f"http://{host}:{int(raw_port)}"


def start_background(token: str, port: int = 0) -> FakeVoiceServer:
    server = FakeVoiceServer(token, "127.0.0.1", port)
    thread = threading.Thread(
        target=server.serve_forever, name="fake-voice-receiver", daemon=True
    )
    server._thread = thread
    thread.start()
    base = _base_url(server.server_address)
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
    raise RuntimeError("fake voice-receiver did not start listening")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake voice-receiver internal API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--token", required=True)
    args = parser.parse_args()
    server = FakeVoiceServer(args.token, args.host, args.port)
    print(f"fake voice-receiver at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.close()


if __name__ == "__main__":
    main()
