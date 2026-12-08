"""Write a website article from one source and its chat, and save it as an insight.

Source chat does not call tools. ``POST /api/sources/{source_id}/article``
queues ``generate_article`` instead of waiting on the model. The source chat
page polls that job.

The system prompt is the default transformation instructions plus the
transformation named by ``ARTICLE_TRANSFORMATION`` (default ``Article Draft``),
plus today's calendar date in Asia/Shanghai. That date is context for the
model. Whatever the prompt asks the model to write is stored as the insight,
with no schema and no fields filled in by this module. A leading YAML block is
read only to name the insight in the UI; the stored text is the model output.
"""

import asyncio
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

from ai_prompter import Prompter
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from loguru import logger
from surreal_commands import submit_command

from open_notebook.ai.provision import provision_langchain_model
from open_notebook.database.repository import ensure_record_id, repo_query
from open_notebook.domain.notebook import Source
from open_notebook.domain.transformation import DefaultPrompts, Transformation
from open_notebook.exceptions import (
    ConfigurationError,
    DatabaseOperationError,
    IncompleteGenerationError,
    InvalidInputError,
    NotFoundError,
    OpenNotebookError,
)
from open_notebook.utils import clean_thinking_content
from open_notebook.utils.error_classifier import classify_error
from open_notebook.utils.front_matter import read_front_matter_title
from open_notebook.utils.text_utils import extract_text_content

ARTICLE_TRANSFORMATION_ENV = "ARTICLE_TRANSFORMATION"
DEFAULT_ARTICLE_TRANSFORMATION = "Article Draft"
SHANGHAI = ZoneInfo("Asia/Shanghai")
# Monday is 0, matching ``datetime.weekday``.
_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")

_SAVE_ATTEMPTS = 3


@dataclass(frozen=True)
class ConversationTurn:
    role: str  # "human" or "ai"
    content: str


@dataclass(frozen=True)
class ArticleResult:
    title: str
    insight_id: str
    insight_type: str
    content: str


def _matches_transformation(item: Transformation, chosen: str) -> bool:
    item_id = str(item.id or "")
    bare = item_id.split(":", 1)[1] if item_id.startswith("transformation:") else ""
    return chosen in {item.name, item.title, item_id, bare}


async def resolve_article_transformation(
    selector: Optional[str] = None,
) -> Transformation:
    """The writing-rules transformation, by name, title, or record id."""
    chosen = (
        selector
        if selector is not None
        else os.environ.get(ARTICLE_TRANSFORMATION_ENV, "")
    ).strip()
    if not chosen:
        chosen = DEFAULT_ARTICLE_TRANSFORMATION

    if ":" in chosen:
        record_id = (
            chosen
            if chosen.startswith("transformation:")
            else f"transformation:{chosen}"
        )
        try:
            return await Transformation.get(record_id)
        except NotFoundError as exc:
            raise ConfigurationError(
                f"No transformation with id {record_id}. "
                "Set ARTICLE_TRANSFORMATION to a transformation name or id "
                f"(default {DEFAULT_ARTICLE_TRANSFORMATION!r})."
            ) from exc

    items = await Transformation.get_all()
    for item in items:
        if _matches_transformation(item, chosen):
            return item
    raise ConfigurationError(
        f"No transformation named {chosen!r}. "
        "Set ARTICLE_TRANSFORMATION to a transformation name or id "
        f"(default {DEFAULT_ARTICLE_TRANSFORMATION!r})."
    )


def _conversation_text(messages: Sequence[ConversationTurn]) -> str:
    lines: list[str] = []
    for turn in messages:
        text = turn.content.strip()
        if not text or turn.role not in {"human", "ai"}:
            continue
        speaker = "User" if turn.role == "human" else "Assistant"
        lines.append(f"{speaker}: {text}")
    if not lines:
        return (
            "No conversation yet. Use the source only, and do not invent "
            "views the owner did not state."
        )
    return "\n\n".join(lines)


def _human_message(
    source: Source,
    messages: Sequence[ConversationTurn],
    instructions: str,
) -> str:
    parts = [
        "# SOURCE",
        f"Title: {source.title or ''}",
        source.full_text or "",
        "",
        "# CONVERSATION",
        "The owner's views in this conversation matter more than the source "
        "alone. The article must reflect what was said here.",
        _conversation_text(messages),
    ]
    extra = instructions.strip()
    if extra:
        parts.extend(["", "# EXTRA INSTRUCTIONS", extra])
    return "\n".join(parts)


def _with_table(table: str, record_id: str) -> str:
    prefix = f"{table}:"
    return record_id if record_id.startswith(prefix) else f"{prefix}{record_id}"


async def conversation_for_article(
    source_id: str,
    *,
    session_id: Optional[str] = None,
    messages: Sequence[ConversationTurn] = (),
) -> list[ConversationTurn]:
    """The chat to write from.

    A session id is read from source chat when the job runs. Without one, the
    messages passed with the request are used. Either way an empty chat is
    allowed: the article is then written from the source alone.
    """
    if session_id and session_id.strip():
        return await _turns_from_session(source_id, session_id.strip())
    turns: list[ConversationTurn] = []
    for turn in messages:
        text = turn.content.strip()
        if text and turn.role in {"human", "ai"}:
            turns.append(ConversationTurn(role=turn.role, content=text))
    return turns


async def _turns_from_session(
    source_id: str, session_id: str
) -> list[ConversationTurn]:
    # Imported here so queuing a job does not open the chat checkpoint.
    from open_notebook.graphs.source_chat import source_chat_graph

    full_source_id = _with_table("source", source_id)
    full_session_id = _with_table("chat_session", session_id)
    relation = await repo_query(
        "SELECT * FROM refers_to WHERE in = $session_id AND out = $source_id",
        {
            "session_id": ensure_record_id(full_session_id),
            "source_id": ensure_record_id(full_source_id),
        },
    )
    if not relation:
        raise NotFoundError("Session not found for this source")

    thread_state = await asyncio.to_thread(
        source_chat_graph.get_state,
        config=RunnableConfig(configurable={"thread_id": full_session_id}),
    )
    raw_messages: list = []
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


def _reject_truncated(response: object) -> None:
    metadata = getattr(response, "response_metadata", None) or {}
    if not isinstance(metadata, dict):
        return
    for key in ("finish_reason", "stop_reason", "done_reason"):
        reason = metadata.get(key)
        if isinstance(reason, str) and reason.lower() in {"length", "max_tokens"}:
            raise IncompleteGenerationError(
                "The model hit its output limit before the article was finished. "
                "Nothing was saved."
            )


def article_today(now: Optional[datetime] = None) -> str:
    """Shanghai calendar date for the prompt. The saved article is not edited.

    A naive ``now`` is read as Asia/Shanghai. An aware one is converted.
    ``None`` is the clock. The line is context: the model writes ``date:``
    itself when the Article Draft prompt asks for it.
    """
    if now is None:
        moment = datetime.now(SHANGHAI)
    elif now.tzinfo is None:
        moment = now.replace(tzinfo=SHANGHAI)
    else:
        moment = now.astimezone(SHANGHAI)
    day = moment.date().isoformat()
    return f"今天日期（Asia/Shanghai）：{day} {_WEEKDAYS[moment.weekday()]}"


async def _system_prompt(
    transformation: Transformation, now: Optional[datetime] = None
) -> str:
    """Default transformation instructions, then the Article Draft prompt.

    The transformation prompt is user-controlled text. It is passed into a
    fixed template as a variable, never compiled as the template itself.
    ``today`` is the Shanghai date, also a variable, and is not written
    into the insight.
    """
    instructions = (transformation.prompt or "").strip()
    if not instructions:
        raise ConfigurationError(
            f"Transformation {transformation.title!r} has no writing prompt."
        )
    default_prompts = await DefaultPrompts.get_instance(force_reload=True)
    if default_prompts.transformation_instructions:
        instructions = (
            f"{default_prompts.transformation_instructions}\n\n{instructions}"
        )
    return Prompter(prompt_template="article/system").render(
        data={"instructions": instructions, "today": article_today(now)}
    )


async def persist_article_insight(
    source_id: str, insight_type: str, content: str
) -> str:
    """Create the insight row and queue ``embed_insight``, like ``create_insight``.

    ``Source.add_insight`` only queues that command and returns a job id.
    The article response needs the insight id, so the same write runs here.
    The stored text keeps its front matter. Insight embedding is unchanged:
    the queued job embeds the stored content.
    """
    if not source_id or not insight_type.strip() or not content.strip():
        raise InvalidInputError("Insight type and content must be provided")

    # Register the command in this process before submit_command looks it up.
    import commands.embedding_commands  # noqa: F401

    result: list = []
    for attempt in range(1, _SAVE_ATTEMPTS + 1):
        try:
            result = await repo_query(
                """
                CREATE source_insight CONTENT {
                    "source": $source_id,
                    "insight_type": $insight_type,
                    "content": $content
                };
                """,
                {
                    "source_id": ensure_record_id(source_id),
                    "insight_type": insight_type,
                    "content": content,
                },
            )
            break
        except Exception as exc:
            if "can be retried" in str(exc).lower() and attempt < _SAVE_ATTEMPTS:
                continue
            logger.exception(f"Failed to save article insight for source {source_id}")
            raise DatabaseOperationError("Failed to save the article insight") from exc

    if not result or not result[0].get("id"):
        raise DatabaseOperationError("Failed to save the article insight")

    insight_id = str(result[0]["id"])
    try:
        submit_command(
            "open_notebook",
            "embed_insight",
            {"insight_id": insight_id},
        )
    except Exception:
        # The row exists. Embedding can be rebuilt; don't hide the insight id.
        logger.exception(f"Failed to queue embed_insight for {insight_id}")
    logger.info(
        f"Saved article insight {insight_id} for source {source_id} "
        f"(type={insight_type})"
    )
    return insight_id


async def generate_source_article(
    source: Source,
    *,
    messages: Sequence[ConversationTurn] = (),
    instructions: str = "",
    transformation: Optional[Transformation] = None,
    now: Optional[datetime] = None,
) -> ArticleResult:
    """Draft the article and store the model output as an insight of ``source``.

    The text is saved as the model wrote it, after thinking content is removed.
    The Article Draft prompt decides the shape, including any front matter.
    """
    if not source.full_text or not source.full_text.strip():
        raise InvalidInputError("Source has no text content")
    if not source.id:
        raise InvalidInputError("Source has no id")

    try:
        rules = transformation or await resolve_article_transformation()
        system_prompt = await _system_prompt(rules, now)
        human = _human_message(source, messages, instructions)
        model = await provision_langchain_model(
            system_prompt + human,
            rules.model_id,
            "transformation",
            max_tokens=8192,
        )
        response = await model.ainvoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=human),
            ]
        )
        _reject_truncated(response)
        content = clean_thinking_content(extract_text_content(response.content)).strip()
        if not content:
            raise IncompleteGenerationError(
                "The model returned an empty article. Nothing was saved."
            )

        insight_id = await persist_article_insight(str(source.id), rules.title, content)
        return ArticleResult(
            title=read_front_matter_title(content) or "",
            insight_id=insight_id,
            insight_type=rules.title,
            content=content,
        )
    except OpenNotebookError:
        raise
    except Exception as exc:
        error_class, user_message = classify_error(exc)
        raise error_class(user_message) from exc
