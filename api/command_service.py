from typing import Any, Dict, List, Optional

from loguru import logger
from surreal_commands import get_command_status, submit_command

from open_notebook.database.repository import repo_query
from open_notebook.exceptions import InvalidInputError


def _command_job_summary(row: Dict[str, Any]) -> Dict[str, Any]:
    error = row.get("error_message")
    if isinstance(error, str) and not error.strip():
        error = None
    created = row.get("created")
    updated = row.get("updated")
    return {
        "job_id": str(row.get("id") or ""),
        "command": row.get("name"),
        "status": row.get("status"),
        "created": None if created is None else str(created),
        "updated": None if updated is None else str(updated),
        "error_message": error,
    }


def _contains_nul_byte(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(
            _contains_nul_byte(k) or _contains_nul_byte(v) for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_nul_byte(v) for v in value)
    return False


def reject_nul_bytes(value: object) -> None:
    # submit_command writes the row before SurrealDB rejects a NUL
    # byte, and never returns its id; the row then breaks the
    # worker's queue query (#1558).
    if _contains_nul_byte(value):
        raise InvalidInputError(
            "Command input contains a NUL byte (\\x00), which the database can't store"
        )


class CommandService:
    """Generic service layer for command operations"""

    @staticmethod
    async def submit_command_job(
        module_name: str,  # Actually app_name for surreal-commands
        command_name: str,
        command_args: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Submit a generic command job for background processing"""
        try:
            # Ensure command modules are imported before submitting
            # This is needed because submit_command validates against local registry
            try:
                import commands.podcast_commands  # noqa: F401
            except ImportError as import_err:
                logger.error(f"Failed to import command modules: {import_err}")
                raise ValueError("Command modules not available")

            reject_nul_bytes(command_args)

            # surreal-commands expects: submit_command(app_name, command_name, args)
            cmd_id = submit_command(
                module_name,  # This is actually the app name (e.g., "open_notebook")
                command_name,  # Command name (e.g., "generate_podcast")
                command_args,  # Input data
            )
            # Convert RecordID to string if needed
            if not cmd_id:
                raise ValueError("Failed to get cmd_id from submit_command")
            cmd_id_str = str(cmd_id)
            logger.info(
                f"Submitted command job: {cmd_id_str} for {module_name}.{command_name}"
            )
            return cmd_id_str

        except Exception as e:
            logger.error(f"Failed to submit command job: {e}")
            raise

    @staticmethod
    async def get_command_status(job_id: str) -> Dict[str, Any]:
        """Get status of any command job"""
        try:
            status = await get_command_status(job_id)
            return {
                "job_id": job_id,
                "status": status.status if status else "unknown",
                "result": status.result if status else None,
                "error_message": getattr(status, "error_message", None)
                if status
                else None,
                "created": str(status.created)
                if status and hasattr(status, "created") and status.created
                else None,
                "updated": str(status.updated)
                if status and hasattr(status, "updated") and status.updated
                else None,
                "progress": getattr(status, "progress", None) if status else None,
            }
        except Exception as e:
            logger.error(f"Failed to get command status: {e}")
            raise

    @staticmethod
    async def list_command_jobs(
        module_filter: Optional[str] = None,
        command_filter: Optional[str] = None,
        status_filter: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """List recent command jobs.

        surreal-commands has no list API. Jobs are rows in the ``command``
        table (same database as the app): ``id``, ``name``, ``status``,
        ``error_message``, and ``created`` / ``updated`` when present.
        Version 1.3 does not write the timestamps, so they are often null
        and the order is by record id.
        """
        try:
            capped = max(1, min(int(limit), 200))
            clauses: List[str] = []
            params: Dict[str, Any] = {"limit": capped}
            if module_filter:
                clauses.append("app = $app")
                params["app"] = module_filter
            if command_filter:
                clauses.append("name = $name")
                params["name"] = command_filter
            if status_filter:
                clauses.append("status = $status")
                params["status"] = status_filter
            where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
            rows = await repo_query(
                "SELECT id, name, status, created, updated, error_message "
                f"FROM command {where}"
                "ORDER BY id DESC LIMIT $limit",
                params,
            )
            return [_command_job_summary(row) for row in rows]
        except Exception as e:
            logger.error(f"Failed to list command jobs: {e}")
            raise

    @staticmethod
    async def cancel_command_job(job_id: str) -> bool:
        """Cancel a running command job"""
        try:
            # Implementation depends on surreal-commands cancellation support
            # For now, just log the attempt
            logger.info(f"Attempting to cancel job: {job_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to cancel command job: {e}")
            raise
