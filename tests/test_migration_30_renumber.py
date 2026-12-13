"""Fork migration 29 stays the article command_id change; text search is 30.

Production databases have already applied migration 29
(source_insight.command_id). Upstream's text-search rewrite (7836c77, #1641)
was also numbered 29, so it is registered as 30. A database whose latest
version is 29 must run only that new migration.
"""

from unittest.mock import AsyncMock, patch

import pytest

from open_notebook.database.async_migrate import AsyncMigration, AsyncMigrationManager

# Migration N is index N - 1.
COMMAND_ID_INDEX = 28
TEXT_SEARCH_INDEX = 29


def test_migration_29_is_the_command_id_field_and_30_is_text_search() -> None:
    manager = AsyncMigrationManager()
    assert len(manager.up_migrations) == 30
    assert len(manager.up_migrations) == len(manager.down_migrations)

    command_id = manager.up_migrations[COMMAND_ID_INDEX].sql
    assert "command_id" in command_id
    assert "idx_source_insight_command_id" in command_id
    assert "fn::text_search" not in command_id

    text_search = manager.up_migrations[TEXT_SEARCH_INDEX].sql
    assert "fn::text_search" in text_search
    assert "WITH INDEX" in text_search
    assert "command_id" not in text_search

    assert "command_id" in manager.down_migrations[COMMAND_ID_INDEX].sql
    rolled_back = manager.down_migrations[TEXT_SEARCH_INDEX].sql
    assert "fn::text_search" in rolled_back
    assert "!$scoped" in rolled_back
    assert "WITH INDEX" not in rolled_back


async def _migrations_run_from(version: int) -> list[str]:
    manager = AsyncMigrationManager()
    ran: list[str] = []

    async def record(self: AsyncMigration, bump: bool = True) -> None:
        ran.append(self.sql)

    with (
        patch(
            "open_notebook.database.async_migrate.get_latest_version",
            new=AsyncMock(return_value=version),
        ),
        patch.object(AsyncMigration, "run", record),
    ):
        assert await manager.needs_migration() is (version < len(manager.up_migrations))
        await manager.runner.run_all()
    return ran


@pytest.mark.asyncio
async def test_a_database_at_version_29_runs_only_the_text_search_migration() -> None:
    manager = AsyncMigrationManager()
    ran = await _migrations_run_from(29)
    assert ran == [manager.up_migrations[TEXT_SEARCH_INDEX].sql]


@pytest.mark.asyncio
async def test_a_database_at_version_28_still_runs_command_id_then_text_search() -> (
    None
):
    manager = AsyncMigrationManager()
    ran = await _migrations_run_from(28)
    assert ran == [
        manager.up_migrations[COMMAND_ID_INDEX].sql,
        manager.up_migrations[TEXT_SEARCH_INDEX].sql,
    ]


@pytest.mark.asyncio
async def test_a_database_at_version_30_runs_nothing() -> None:
    assert await _migrations_run_from(30) == []
