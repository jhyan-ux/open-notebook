"""Background job that writes one source article.

The HTTP request only queues this command. The worker runs the model call,
which can take several minutes, and saves the model's text as an insight.
The whole generation is tried at most twice: a second run after a successful
save would store a second article. Validation and incomplete output are not
retried at all.
"""

import time
from http.client import RemoteDisconnected
from typing import List, Literal, Optional

import httpcore
import httpx
import openai
from loguru import logger
from pydantic import BaseModel, Field
from surreal_commands import CommandInput, CommandOutput, command

from open_notebook.articles import (
    ConversationTurn,
    conversation_for_article,
    generate_source_article,
)
from open_notebook.domain.notebook import Source
from open_notebook.exceptions import (
    ConfigurationError,
    ContextLengthExceededError,
    IncompleteGenerationError,
    InvalidInputError,
    NotFoundError,
)

# Raised as-is so the job is marked failed. Listed in retry.stop_on so a
# second attempt cannot create another article from the same bad input.
# Timeouts and dropped connections are permanent too: the call may already
# have run for minutes, and a retry would start it over.
_PERMANENT = (
    ValueError,
    ConfigurationError,
    InvalidInputError,
    IncompleteGenerationError,
    NotFoundError,
    ContextLengthExceededError,
    TimeoutError,
    httpx.ReadTimeout,
    httpx.RemoteProtocolError,
    RemoteDisconnected,
    httpcore.ReadTimeout,
    httpcore.RemoteProtocolError,
    openai.APITimeoutError,
    openai.APIConnectionError,
)


def _article_command_id(input_data: CommandInput) -> Optional[str]:
    """The job id, when the worker injected one. Missing context is not a key."""
    context = input_data.execution_context
    if context is None:
        return None
    raw = getattr(context, "command_id", None)
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


class GenerateArticleMessage(BaseModel):
    role: str
    content: str = ""


class GenerateArticleInput(CommandInput):
    """Same inputs as article generation: one source, and a chat or messages."""

    source_id: str
    session_id: Optional[str] = None
    messages: List[GenerateArticleMessage] = Field(default_factory=list)
    instructions: str = ""
    # Absent uses ARTICLE_REASONING_EFFORT. The HTTP layer rejects other values.
    reasoning_effort: Optional[Literal["low", "medium", "high", "xhigh"]] = None


class GenerateArticleOutput(CommandOutput):
    success: bool
    source_id: str
    title: str = ""
    insight_id: Optional[str] = None
    insight_type: str = ""
    processing_time: float
    error_message: Optional[str] = None


@command(
    "generate_article",
    app="open_notebook",
    retry={
        "max_attempts": 2,  # The first try, plus at most one retry
        "wait_strategy": "exponential_jitter",
        "wait_min": 1,
        "wait_max": 60,
        "stop_on": list(_PERMANENT),
        "retry_log_level": "warning",
    },
)
async def generate_article_command(
    input_data: GenerateArticleInput,
) -> GenerateArticleOutput:
    """Run ``generate_source_article`` for one queued request."""
    start_time = time.time()
    try:
        logger.info(f"Generating article for source {input_data.source_id}")
        source = await Source.get(input_data.source_id)
        if not source:
            raise NotFoundError(f"Source '{input_data.source_id}' not found")

        turns = await conversation_for_article(
            input_data.source_id,
            session_id=input_data.session_id,
            messages=[
                ConversationTurn(role=message.role, content=message.content)
                for message in input_data.messages
            ],
        )
        result = await generate_source_article(
            source,
            messages=turns,
            instructions=input_data.instructions,
            command_id=_article_command_id(input_data),
            reasoning_effort=input_data.reasoning_effort,
        )
        processing_time = time.time() - start_time
        logger.info(
            f"Generated article for source {input_data.source_id} "
            f"in {processing_time:.2f}s"
        )
        return GenerateArticleOutput(
            success=True,
            source_id=str(source.id),
            title=result.title,
            insight_id=result.insight_id,
            insight_type=result.insight_type,
            processing_time=processing_time,
        )
    except _PERMANENT as exc:
        logger.error(
            f"Article generation failed (permanent) for source "
            f"{input_data.source_id}: {exc}"
        )
        raise
    except Exception as exc:
        logger.debug(
            f"Transient error generating article for source "
            f"{input_data.source_id}: {exc}"
        )
        raise
