"""Queue a website article from a source and its chat.

Generation runs in the worker. This route checks the source and the session,
then returns the job id. ``?wait=true`` runs the same command in the request
for tests and the CLI; the page does not use it, because a tunnel will close
a request that stays open for minutes.
"""

from typing import List, Literal, Optional

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field

from api.command_service import CommandService
from api.routers._chat_shared import get_source_or_404, get_verified_source_session
from commands.article_commands import (
    GenerateArticleInput,
    GenerateArticleMessage,
    generate_article_command,
)
from open_notebook.exceptions import InvalidInputError, OpenNotebookError

router = APIRouter()


class ArticleMessageIn(BaseModel):
    type: Literal["human", "ai"]
    content: str = ""


class GenerateArticleRequest(BaseModel):
    session_id: Optional[str] = Field(
        None,
        description="Source chat session whose messages are the conversation. "
        "When set, messages in this body are ignored.",
    )
    messages: Optional[List[ArticleMessageIn]] = Field(
        None,
        description="Conversation to write from when session_id is omitted.",
    )
    instructions: str = Field(
        "",
        description="Optional extra writing instructions for this request.",
    )
    reasoning_effort: Optional[Literal["low", "medium", "high", "xhigh"]] = Field(
        None,
        description="Thinking effort for this article. Omit to use "
        "ARTICLE_REASONING_EFFORT (default medium). "
        "low, medium, high, or xhigh.",
    )


class GenerateArticleResponse(BaseModel):
    command_id: Optional[str] = None
    status: str
    title: Optional[str] = None
    insight_id: Optional[str] = None
    insight_type: Optional[str] = None


def _job_input(
    source_id: str,
    request: GenerateArticleRequest,
    session_id: Optional[str],
) -> GenerateArticleInput:
    messages: list[GenerateArticleMessage] = []
    if not session_id:
        for message in request.messages or []:
            text = message.content.strip()
            if text:
                messages.append(GenerateArticleMessage(role=message.type, content=text))
    return GenerateArticleInput(
        source_id=source_id,
        session_id=session_id,
        messages=messages,
        instructions=request.instructions,
        reasoning_effort=request.reasoning_effort,
    )


def _command_args(job: GenerateArticleInput) -> dict:
    return {
        "source_id": job.source_id,
        "session_id": job.session_id,
        "messages": [message.model_dump() for message in job.messages],
        "instructions": job.instructions,
        "reasoning_effort": job.reasoning_effort,
    }


@router.post(
    "/sources/{source_id}/article",
    response_model=GenerateArticleResponse,
    response_model_exclude_none=True,
    status_code=202,
)
async def generate_article(
    request: GenerateArticleRequest,
    source_id: str = Path(..., description="Source ID"),
    wait: bool = Query(
        False,
        description="Run the article in this request and return it. "
        "The default queues a background job and returns immediately.",
    ),
):
    """Queue an article for this source. The worker saves it as an insight."""
    try:
        full_session_id: Optional[str] = None
        if request.session_id:
            (
                full_source_id,
                source,
                full_session_id,
                _session,
            ) = await get_verified_source_session(source_id, request.session_id)
        else:
            full_source_id, source = await get_source_or_404(source_id)

        if not source.full_text or not source.full_text.strip():
            raise InvalidInputError("Source has no text content")

        job = _job_input(full_source_id, request, full_session_id)
        if wait:
            result = await generate_article_command(job)
            body = GenerateArticleResponse(
                status="completed",
                title=result.title or None,
                insight_id=result.insight_id,
                insight_type=result.insight_type or None,
            )
            return JSONResponse(
                status_code=200, content=body.model_dump(exclude_none=True)
            )

        command_id = await CommandService.submit_command_job(
            "open_notebook",
            "generate_article",
            _command_args(job),
        )
        return GenerateArticleResponse(command_id=command_id, status="queued")
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        logger.error(f"Error generating article for source {source_id}: {exc}")
        raise HTTPException(status_code=500, detail="Error generating the article")
