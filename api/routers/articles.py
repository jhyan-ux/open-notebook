"""Generate a website article from a source and its chat."""

import asyncio
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Path
from langchain_core.runnables import RunnableConfig
from loguru import logger
from pydantic import BaseModel, Field

from api.routers._chat_shared import get_source_or_404, get_verified_source_session
from open_notebook.articles import ConversationTurn, generate_source_article
from open_notebook.exceptions import OpenNotebookError
from open_notebook.graphs.source_chat import source_chat_graph
from open_notebook.utils.text_utils import extract_text_content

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


class GenerateArticleResponse(BaseModel):
    title: str
    insight_id: str
    insight_type: str


def _turns_from_request(
    messages: Optional[List[ArticleMessageIn]],
) -> list[ConversationTurn]:
    turns: list[ConversationTurn] = []
    for message in messages or []:
        text = message.content.strip()
        if text:
            turns.append(ConversationTurn(role=message.type, content=text))
    return turns


async def _turns_from_session(full_session_id: str) -> list[ConversationTurn]:
    thread_state = await asyncio.to_thread(
        source_chat_graph.get_state,
        config=RunnableConfig(configurable={"thread_id": full_session_id}),
    )
    raw_messages: list[Any] = []
    if thread_state and thread_state.values:
        raw_messages = thread_state.values.get("messages") or []

    turns: list[ConversationTurn] = []
    for message in raw_messages:
        role = getattr(message, "type", None)
        if role not in {"human", "ai"}:
            continue
        text = extract_text_content(getattr(message, "content", "")).strip()
        if text:
            turns.append(ConversationTurn(role=role, content=text))
    return turns


@router.post("/sources/{source_id}/article", response_model=GenerateArticleResponse)
async def generate_article(
    request: GenerateArticleRequest,
    source_id: str = Path(..., description="Source ID"),
):
    """Write an article from this source and save it as a source insight."""
    try:
        if request.session_id:
            (
                _source_record_id,
                source,
                full_session_id,
                _session,
            ) = await get_verified_source_session(source_id, request.session_id)
            turns = await _turns_from_session(full_session_id)
        else:
            _source_record_id, source = await get_source_or_404(source_id)
            turns = _turns_from_request(request.messages)

        result = await generate_source_article(
            source,
            messages=turns,
            instructions=request.instructions,
        )
        return GenerateArticleResponse(
            title=result.title,
            insight_id=result.insight_id,
            insight_type=result.insight_type,
        )
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        logger.error(f"Error generating article for source {source_id}: {exc}")
        raise HTTPException(status_code=500, detail="Error generating the article")
