"""Proxy the fork's voice page to the internal voice-receiver admin API.

``/api/brain/voice/*`` forwards only the whitelisted routes to
``$BRAIN_VOICE_URL/internal/*`` with ``Authorization: Bearer $VOICE_ADMIN_TOKEN``.
The notebook password middleware still runs in front of these routes.

``POST /items/delete`` is forwarded to ``/internal/items/delete`` only after
``ids`` is checked here: a JSON array of 1 to 200 strings. A bad body is 400
and is not sent upstream.

The admin token is never written to logs and never copied into a response.
Upstream 401 is turned into 503 so the browser client does not treat it as a
notebook logout. Connection failures are the same kind of 503, not a 401.

Calls bypass ``HTTP_PROXY`` / ``HTTPS_PROXY`` / ``ALL_PROXY`` (``trust_env=False``).
Redirects are not followed, so the bearer token cannot be sent to another host.
"""

import json
import os
import re
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from loguru import logger

router = APIRouter(prefix="/brain/voice")

_ITEM_ID = re.compile(r"^[0-9a-f]{1,32}$")
_ITEM_PATH = re.compile(r"^items/([0-9a-f]{1,32})$")
_RETRY_PATH = re.compile(r"^items/([0-9a-f]{1,32})/retry$")
_AUDIO_PATH = re.compile(r"^items/([0-9a-f]{1,32})/audio$")

_FORWARDED_RESPONSE_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
    "cache-control",
)

_TIMEOUT = httpx.Timeout(connect=3.0, read=120.0, write=30.0, pool=3.0)

_NOT_CONFIGURED = "Voice service is not configured."
_OFFLINE = "Voice service is offline."
_REJECTED = "Voice service rejected the admin credentials."
_INVALID_DELETE_IDS = "ids must be an array of 1 to 200 strings."
_DELETE_LIMIT = 200


def _credentials() -> tuple[str, str] | None:
    base = os.environ.get("BRAIN_VOICE_URL", "").strip().rstrip("/")
    token = os.environ.get("VOICE_ADMIN_TOKEN", "").strip()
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
    return _error(503, "voice_not_configured", _NOT_CONFIGURED)


def _offline() -> JSONResponse:
    return _error(503, "voice_offline", _OFFLINE)


def _rejected() -> JSONResponse:
    return _error(503, "voice_unauthorized", _REJECTED)


def _not_found() -> JSONResponse:
    return _error(404, "not_found", "Not found")


def _scrub(value: bytes, token: str) -> bytes:
    raw = token.encode("utf-8")
    if raw and raw in value:
        return value.replace(raw, b"[redacted]")
    return value


def _scrub_text(value: str, token: str) -> str:
    if token and token in value:
        return value.replace(token, "[redacted]")
    return value


def _allowed(method: str, path: str) -> bool:
    if method == "GET" and path in {"items", "stats"}:
        return True
    if method == "POST" and path in {
        "items/retry-failed",
        "items/delete",
        "notebook/kick",
    }:
        return True
    if method == "GET" and _ITEM_PATH.fullmatch(path):
        return True
    if method == "POST" and _RETRY_PATH.fullmatch(path):
        return True
    if method in {"GET", "HEAD"} and _AUDIO_PATH.fullmatch(path):
        return True
    return False


def _safe_range(value: str | None) -> str | None:
    if not value:
        return None
    if "\n" in value or "\r" in value or len(value) > 256:
        return None
    return value


def _forward_headers(response: httpx.Response, token: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for name in _FORWARDED_RESPONSE_HEADERS:
        value = response.headers.get(name)
        if value is not None:
            headers[name] = _scrub_text(value, token)
    return headers


async def _iter_bytes(
    response: httpx.Response, client: httpx.AsyncClient
) -> AsyncIterator[bytes]:
    try:
        async for chunk in response.aiter_bytes():
            if chunk:
                yield chunk
    finally:
        await response.aclose()
        await client.aclose()


def _parse_delete_ids(raw: bytes) -> list[str] | None:
    """Return the id list, or None when the body is not the delete contract."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    ids = payload.get("ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= _DELETE_LIMIT:
        return None
    parsed: list[str] = []
    for item in ids:
        if not isinstance(item, str):
            return None
        parsed.append(item)
    return parsed


def _invalid_delete_ids() -> JSONResponse:
    return _error(400, "invalid_body", _INVALID_DELETE_IDS)


async def _proxy(
    request: Request,
    method: str,
    upstream_path: str,
    *,
    params: dict[str, str] | None = None,
    content: bytes | None = None,
    stream_body: bool = False,
) -> Response:
    creds = _credentials()
    if creds is None:
        return _not_configured()
    base, token = creds
    if not _allowed(method, upstream_path):
        return _not_found()

    url = f"{base}/internal/{upstream_path}"
    headers = {"Authorization": f"Bearer {token}"}
    incoming_range = _safe_range(request.headers.get("range"))
    if incoming_range and method in {"GET", "HEAD"}:
        headers["Range"] = incoming_range
    if content is not None:
        headers["Content-Type"] = "application/json"

    client = httpx.AsyncClient(
        timeout=_TIMEOUT,
        follow_redirects=False,
        trust_env=False,
    )
    try:
        upstream = client.build_request(
            method,
            url,
            headers=headers,
            params=params,
            content=content,
        )
        response = await client.send(upstream, stream=True)
    except httpx.RequestError as exc:
        await client.aclose()
        logger.warning(f"Voice receiver request failed ({type(exc).__name__})")
        return _offline()

    status = response.status_code
    if status == 401 or 300 <= status < 400:
        await response.aclose()
        await client.aclose()
        if status == 401:
            return _rejected()
        logger.warning("Voice receiver returned a redirect; not following it")
        return _offline()

    forwarded = _forward_headers(response, token)
    if stream_body and status < 400 and method != "HEAD":
        return StreamingResponse(
            _iter_bytes(response, client),
            status_code=status,
            headers=forwarded,
        )

    try:
        body = await response.aread()
    except httpx.RequestError as exc:
        logger.warning(f"Voice receiver request failed ({type(exc).__name__})")
        return _offline()
    finally:
        await response.aclose()
        await client.aclose()

    if method == "HEAD":
        return Response(status_code=status, headers=forwarded)

    body = _scrub(body, token)
    if "content-length" in forwarded:
        forwarded["content-length"] = str(len(body))
    return Response(content=body, status_code=status, headers=forwarded)


def _list_params(
    status: str | None, limit: str | None, cursor: str | None
) -> dict[str, str] | None:
    params: dict[str, str] = {}
    if status:
        params["status"] = status
    if limit:
        params["limit"] = limit
    if cursor:
        params["cursor"] = cursor
    return params or None


@router.get("/stats")
async def voice_stats(request: Request) -> Response:
    return await _proxy(request, "GET", "stats")


@router.get("/items")
async def voice_items(
    request: Request,
    status: str | None = Query(default=None),
    limit: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> Response:
    return await _proxy(
        request,
        "GET",
        "items",
        params=_list_params(status, limit, cursor),
    )


@router.post("/items/retry-failed")
async def voice_retry_failed(request: Request) -> Response:
    return await _proxy(request, "POST", "items/retry-failed")


@router.post("/items/delete")
async def voice_delete_items(request: Request) -> Response:
    ids = _parse_delete_ids(await request.body())
    if ids is None:
        return _invalid_delete_ids()
    encoded = json.dumps({"ids": ids}, separators=(",", ":")).encode()
    return await _proxy(request, "POST", "items/delete", content=encoded)


@router.post("/notebook/kick")
async def voice_kick(request: Request) -> Response:
    return await _proxy(request, "POST", "notebook/kick")


@router.get("/items/{item_id}")
async def voice_item(request: Request, item_id: str) -> Response:
    if _ITEM_ID.fullmatch(item_id) is None:
        return _not_found()
    return await _proxy(request, "GET", f"items/{item_id}")


@router.post("/items/{item_id}/retry")
async def voice_retry(request: Request, item_id: str) -> Response:
    if _ITEM_ID.fullmatch(item_id) is None:
        return _not_found()
    return await _proxy(request, "POST", f"items/{item_id}/retry")


@router.api_route("/items/{item_id}/audio", methods=["GET", "HEAD"])
async def voice_audio(request: Request, item_id: str) -> Response:
    if _ITEM_ID.fullmatch(item_id) is None:
        return _not_found()
    return await _proxy(
        request,
        request.method.upper(),
        f"items/{item_id}/audio",
        stream_body=True,
    )
