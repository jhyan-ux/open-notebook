"""Proxy the fork's graph page to the internal brain-sync API.

``GET /api/brain/graph`` forwards to ``$BRAIN_GRAPH_URL/graph``.
The query may include ``min_score``, ``kinds``, ``notebook``, and
``level`` (``doc`` or ``chunk``). Any other ``level`` is rejected here.
``POST /api/brain/graph/edges/{a}/{b}/status`` forwards to
``/edges/{a}/{b}/status``. Nothing else is forwarded: the host comes only
from ``BRAIN_GRAPH_URL``, and the path is this whitelist.

``BRAIN_TOKEN`` is sent as ``Authorization: Bearer`` and is never written to
logs or copied into a response. Calls bypass ``HTTP_PROXY`` /
``HTTPS_PROXY`` / ``ALL_PROXY`` (``trust_env=False``), do not follow
redirects, time out after 5 seconds, and are not retried.

A connection failure, a timeout, or a redirect is
``502 {"detail": "brain-sync unavailable"}``. Missing configuration and an
upstream 401 are 503, so the browser does not treat them as a notebook logout.
"""

import json
import math
import os
import re

import httpx
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response
from loguru import logger

router = APIRouter(prefix="/brain")

_TIMEOUT = httpx.Timeout(5.0)

_NODE_ID = re.compile(r"^(note|source):[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_KINDS = ("related", "contradicts", "extends")
_STATUSES = {"suggested", "accepted", "rejected"}

_NOT_CONFIGURED = "Graph service is not configured."
_UNAVAILABLE = "brain-sync unavailable"
_REJECTED = "Graph service rejected the admin credentials."
_INVALID_QUERY = "Invalid graph query."
_INVALID_STATUS = "status must be suggested, accepted, or rejected."

_FORWARDED_RESPONSE_HEADERS = ("content-type", "cache-control")
_MAX_BODY = 4096


def _credentials() -> tuple[str, str] | None:
    base = os.environ.get("BRAIN_GRAPH_URL", "").strip().rstrip("/")
    token = os.environ.get("BRAIN_TOKEN", "").strip()
    if not base or not token:
        return None
    return base, token


def _error(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"detail": detail, "error": detail, "code": code},
        headers={"Cache-Control": "no-store"},
    )


def _not_configured() -> JSONResponse:
    return _error(503, "graph_not_configured", _NOT_CONFIGURED)


def _unavailable() -> JSONResponse:
    return _error(502, "graph_offline", _UNAVAILABLE)


def _rejected() -> JSONResponse:
    return _error(503, "graph_unauthorized", _REJECTED)


def _not_found() -> JSONResponse:
    return _error(404, "not_found", "Not found")


def _invalid_query() -> JSONResponse:
    return _error(400, "invalid_query", _INVALID_QUERY)


def _invalid_status() -> JSONResponse:
    return _error(400, "invalid_status", _INVALID_STATUS)


def _scrub(value: bytes, token: str) -> bytes:
    raw = token.encode("utf-8")
    if raw and raw in value:
        return value.replace(raw, b"[redacted]")
    return value


def _scrub_text(value: str, token: str) -> str:
    if token and token in value:
        return value.replace(token, "[redacted]")
    return value


def _forward_headers(response: httpx.Response, token: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for name in _FORWARDED_RESPONSE_HEADERS:
        value = response.headers.get(name)
        if value is not None:
            headers[name] = _scrub_text(value, token)
    headers["cache-control"] = "no-store"
    return headers


def _parse_score(raw: str | None) -> float | None | bool:
    """Return the score, None when it was omitted, or False when it is invalid."""
    if raw is None or raw.strip() == "":
        return None
    text = raw.strip()
    if len(text) > 32:
        return False
    try:
        value = float(text)
    except ValueError:
        return False
    if not math.isfinite(value) or value < 0 or value > 1:
        return False
    return value


def _parse_kinds(raw: str | None) -> str | None | bool:
    """Return a canonical kinds list, None when omitted, or False when invalid."""
    if raw is None or raw.strip() == "":
        return None
    if len(raw) > 80 or any(ord(char) < 32 for char in raw):
        return False
    chosen: list[str] = []
    for piece in raw.split(","):
        item = piece.strip()
        if not item:
            continue
        if item not in _KINDS:
            return False
        if item not in chosen:
            chosen.append(item)
    if not chosen:
        return None
    return ",".join(chosen)


def _parse_level(raw: str | None) -> str | None | bool:
    """Return ``doc`` or ``chunk``, None when omitted, or False when invalid."""
    if raw is None or raw.strip() == "":
        return None
    text = raw.strip()
    if text not in ("doc", "chunk"):
        return False
    return text


def _parse_notebooks(values: list[str] | None) -> list[str] | None | bool:
    """Return notebook names, None when omitted, or False when invalid."""
    if not values:
        return None
    if len(values) > 40:
        return False
    chosen: list[str] = []
    for value in values:
        if len(value) > 200 or any(ord(char) < 32 for char in value):
            return False
        text = value.strip()
        if text and text not in chosen:
            chosen.append(text)
    if not chosen:
        return None
    return chosen


def _graph_query(
    min_score: str | None,
    kinds: str | None,
    notebooks: list[str] | None,
    level: str | None,
) -> dict[str, str | list[str]] | None | JSONResponse:
    score = _parse_score(min_score)
    kind_list = _parse_kinds(kinds)
    notebook_list = _parse_notebooks(notebooks)
    parsed_level = _parse_level(level)
    if (
        score is False
        or kind_list is False
        or notebook_list is False
        or parsed_level is False
    ):
        return _invalid_query()
    params: dict[str, str | list[str]] = {}
    if isinstance(score, float):
        params["min_score"] = format(score, "g")
    if isinstance(kind_list, str):
        params["kinds"] = kind_list
    if isinstance(notebook_list, list):
        params["notebook"] = notebook_list
    if isinstance(parsed_level, str):
        params["level"] = parsed_level
    return params or None


def _parse_status(raw: bytes) -> str | None:
    if len(raw) > _MAX_BODY:
        return None
    try:
        payload = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    status = payload.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        return None
    return status


def _safe_upstream(path: str) -> bool:
    if not path or path.startswith("/") or path.startswith("\\"):
        return False
    if "\\" in path or ".." in path or "?" in path or "#" in path or "@" in path:
        return False
    return True


async def _proxy(
    method: str,
    upstream_path: str,
    *,
    params: dict[str, str | list[str]] | None = None,
    body: bytes | None = None,
) -> Response:
    if not _safe_upstream(upstream_path):
        return _not_found()
    creds = _credentials()
    if creds is None:
        return _not_configured()
    base, token = creds
    url = f"{base}/{upstream_path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"

    try:
        async with httpx.AsyncClient(
            timeout=_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.request(
                method, url, headers=headers, params=params, content=body
            )
            payload = response.content
            status = response.status_code
            forwarded = _forward_headers(response, token)
    except httpx.RequestError as exc:
        logger.warning(f"Graph service request failed ({type(exc).__name__})")
        return _unavailable()

    if status == 401 or 300 <= status < 400:
        if status == 401:
            return _rejected()
        logger.warning("Graph service returned a redirect; not following it")
        return _unavailable()

    payload = _scrub(payload, token)
    forwarded["content-length"] = str(len(payload))
    return Response(content=payload, status_code=status, headers=forwarded)


@router.get("/graph")
async def graph_snapshot(
    min_score: str | None = Query(default=None),
    kinds: str | None = Query(default=None),
    notebook: list[str] | None = Query(default=None),
    level: str | None = Query(default=None),
) -> Response:
    params = _graph_query(min_score, kinds, notebook, level)
    if isinstance(params, JSONResponse):
        return params
    return await _proxy("GET", "graph", params=params)


@router.post("/graph/edges/{source_id}/{target_id}/status")
async def graph_edge_status(
    source_id: str, target_id: str, request: Request
) -> Response:
    if _NODE_ID.fullmatch(source_id) is None or _NODE_ID.fullmatch(target_id) is None:
        return _not_found()
    status = _parse_status(await request.body())
    if status is None:
        return _invalid_status()
    body = json.dumps({"status": status}, separators=(",", ":")).encode()
    return await _proxy(
        "POST",
        f"edges/{source_id}/{target_id}/status",
        body=body,
    )
