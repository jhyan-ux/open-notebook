"""Proxy the fork's sync page to the internal brain-sync API.

``GET /api/brain/sync/state`` and ``POST /api/brain/sync/run`` forward to
``$BRAIN_GRAPH_URL/sync/state`` and ``/sync/run`` with
``Authorization: Bearer $BRAIN_TOKEN``. No other brain-sync route is exposed.

The token stays on the server: it is never written to logs and never copied
into a response. Calls bypass ``HTTP_PROXY`` / ``HTTPS_PROXY`` / ``ALL_PROXY``
(``trust_env=False``). Redirects are not followed, so the bearer token cannot
be sent to another host. Reading state times out after 5 seconds. Starting a
sync uses that same connect, write, and pool limit, and waits up to 120
seconds to read the response: a manual run writes to the site and GitHub
before it answers. A read timeout is still a connection failure.

Missing configuration, a connection failure, and an upstream 401 are all 503,
so the browser does not treat them as a notebook logout. A downstream 409
(a sync is already running) is returned unchanged.
"""

import os

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from loguru import logger

router = APIRouter(prefix="/brain/sync")

_TIMEOUT = httpx.Timeout(5.0)
# A manual sync answers only after the site write and the GitHub commit.
_RUN_TIMEOUT = httpx.Timeout(5.0, read=120.0)

_NOT_CONFIGURED = "Sync service is not configured."
_OFFLINE = "Sync service is offline."
_REJECTED = "Sync service rejected the admin credentials."

_FORWARDED_RESPONSE_HEADERS = ("content-type", "cache-control")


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
    return _error(503, "sync_not_configured", _NOT_CONFIGURED)


def _offline() -> JSONResponse:
    return _error(503, "sync_offline", _OFFLINE)


def _rejected() -> JSONResponse:
    return _error(503, "sync_unauthorized", _REJECTED)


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
    if "cache-control" not in headers:
        headers["cache-control"] = "no-store"
    return headers


async def _proxy(
    method: str,
    upstream_path: str,
    *,
    body: bytes | None = None,
    timeout: httpx.Timeout | None = None,
) -> Response:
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
            timeout=_TIMEOUT if timeout is None else timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.request(method, url, headers=headers, content=body)
            payload = response.content
            status = response.status_code
            forwarded = _forward_headers(response, token)
    except httpx.RequestError as exc:
        logger.warning(f"Sync service request failed ({type(exc).__name__})")
        return _offline()

    if status == 401 or 300 <= status < 400:
        if status == 401:
            return _rejected()
        logger.warning("Sync service returned a redirect; not following it")
        return _offline()

    payload = _scrub(payload, token)
    forwarded["content-length"] = str(len(payload))
    return Response(content=payload, status_code=status, headers=forwarded)


@router.get("/state")
async def sync_state() -> Response:
    return await _proxy("GET", "sync/state")


@router.post("/run")
async def sync_run() -> Response:
    # The panel does not send a body. brain-sync accepts ``{}``.
    return await _proxy("POST", "sync/run", body=b"{}", timeout=_RUN_TIMEOUT)
