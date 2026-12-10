"""GET /api/commands/jobs reads the command table. surreal-commands has no list API."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from api.command_service import CommandService


@pytest.mark.asyncio
async def test_list_command_jobs_reads_recent_rows():
    rows = [
        {
            "id": "command:9",
            "name": "generate_article",
            "status": "failed",
            "created": None,
            "updated": None,
            "error_message": "   ",
        }
    ]
    with patch(
        "api.command_service.repo_query",
        new=AsyncMock(return_value=rows),
    ) as query:
        jobs = await CommandService.list_command_jobs(
            command_filter="generate_article",
            status_filter="failed",
            limit=500,
        )

    saved_call = query.await_args
    assert saved_call is not None
    sql, params = saved_call.args
    assert "FROM command" in sql
    assert "ORDER BY id DESC" in sql
    assert "args" not in sql
    assert params == {
        "limit": 200,
        "name": "generate_article",
        "status": "failed",
    }
    assert jobs == [
        {
            "job_id": "command:9",
            "command": "generate_article",
            "status": "failed",
            "created": None,
            "updated": None,
            "error_message": None,
        }
    ]


def test_jobs_endpoint_returns_the_list():
    from api.main import app

    client = TestClient(app, raise_server_exceptions=False)
    payload = [
        {
            "job_id": "command:1",
            "command": "generate_article",
            "status": "running",
            "created": None,
            "updated": None,
            "error_message": None,
        }
    ]
    with patch(
        "api.routers.commands.CommandService.list_command_jobs",
        new=AsyncMock(return_value=payload),
    ):
        response = client.get(
            "/api/commands/jobs",
            params={"command_filter": "generate_article", "limit": 10},
        )
    assert response.status_code == 200
    assert response.json() == payload
