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

The model call streams by default (``ARTICLE_LLM_STREAM``, default true) and
sends a reasoning effort (``ARTICLE_REASONING_EFFORT``, default ``medium``;
empty sends nothing). A value on the job overrides the env var. The call is
bounded by ``ARTICLE_LLM_TIMEOUT_SECONDS`` (default 600).
"""

import asyncio
import os
from dataclasses import dataclass
from datetime import datetime
from http.client import RemoteDisconnected
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

import httpx
from ai_prompter import Prompter
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from loguru import logger
from surreal_commands import submit_command

from open_notebook.ai.provision import provision_langchain_model
from open_notebook.config import get_transformation_max_tokens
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
ARTICLE_LLM_STREAM_ENV = "ARTICLE_LLM_STREAM"
ARTICLE_REASONING_EFFORT_ENV = "ARTICLE_REASONING_EFFORT"
ARTICLE_LLM_TIMEOUT_ENV = "ARTICLE_LLM_TIMEOUT_SECONDS"
# Unset uses medium. An empty value sends no reasoning parameter.
DEFAULT_ARTICLE_REASONING_EFFORT = "medium"
DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS = 600.0
ARTICLE_REASONING_EFFORTS = ("low", "medium", "high", "xhigh")
SHANGHAI = ZoneInfo("Asia/Shanghai")
# Monday is 0, matching ``datetime.weekday``.
_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")

_SAVE_ATTEMPTS = 3

# A dropped connection or a timeout must fail the job. Retrying the whole
# article can take minutes and, if the first attempt already saved, would
# write a second insight. ``asyncio.TimeoutError`` is ``TimeoutError``.
_TRANSPORT_ERROR_TYPES: list[type[BaseException]] = [
    TimeoutError,
    httpx.ReadTimeout,
    httpx.RemoteProtocolError,
    RemoteDisconnected,
]
try:
    import httpcore
except ImportError:  # pragma: no cover - httpx always brings httpcore
    pass
else:
    _TRANSPORT_ERROR_TYPES.extend([httpcore.ReadTimeout, httpcore.RemoteProtocolError])
try:
    import openai
except ImportError:  # pragma: no cover - langchain-openai depends on openai
    pass
else:
    _TRANSPORT_ERROR_TYPES.extend([openai.APITimeoutError, openai.APIConnectionError])

ARTICLE_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = tuple(
    _TRANSPORT_ERROR_TYPES
)


def article_llm_stream(environ: Optional[dict] = None) -> bool:
    """Stream the article call unless ``ARTICLE_LLM_STREAM`` is turned off."""
    raw = (environ if environ is not None else os.environ).get(ARTICLE_LLM_STREAM_ENV)
    if raw is None or not str(raw).strip():
        return True
    value = str(raw).strip().lower()
    if value in {"0", "false", "no", "off"}:
        return False
    if value in {"1", "true", "yes", "on"}:
        return True
    logger.warning(
        f"Ignoring {ARTICLE_LLM_STREAM_ENV}={raw!r}; streaming the article call"
    )
    return True


def article_reasoning_effort_from_env(environ: Optional[dict] = None) -> Optional[str]:
    """Effort from the environment.

    Unset is ``medium``. A blank value sends nothing. Anything else outside
    the allowed set is ignored so a typo does not fail the job.
    """
    env = environ if environ is not None else os.environ
    if ARTICLE_REASONING_EFFORT_ENV not in env:
        return DEFAULT_ARTICLE_REASONING_EFFORT
    raw = env.get(ARTICLE_REASONING_EFFORT_ENV, "")
    if not str(raw).strip():
        return None
    value = str(raw).strip().lower()
    if value not in ARTICLE_REASONING_EFFORTS:
        logger.warning(
            f"Ignoring {ARTICLE_REASONING_EFFORT_ENV}={raw!r}; "
            f"expected one of {', '.join(ARTICLE_REASONING_EFFORTS)}"
        )
        return None
    return value


def resolve_article_reasoning_effort(
    requested: Optional[str] = None,
    environ: Optional[dict] = None,
) -> Optional[str]:
    """The effort for this call. A request value overrides the env default."""
    if requested is None:
        return article_reasoning_effort_from_env(environ)
    value = requested.strip().lower()
    if not value:
        return article_reasoning_effort_from_env(environ)
    if value not in ARTICLE_REASONING_EFFORTS:
        allowed = ", ".join(ARTICLE_REASONING_EFFORTS)
        raise InvalidInputError(f"reasoning_effort must be one of: {allowed}.")
    return value


def article_llm_timeout_seconds(environ: Optional[dict] = None) -> float:
    """Seconds the model call may run. Invalid values fall back to 600."""
    raw = (environ if environ is not None else os.environ).get(
        ARTICLE_LLM_TIMEOUT_ENV, ""
    )
    if not str(raw).strip():
        return DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS
    try:
        value = float(str(raw).strip())
    except ValueError:
        logger.warning(
            f"Ignoring {ARTICLE_LLM_TIMEOUT_ENV}={raw!r}; using "
            f"{DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS:g}s"
        )
        return DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS
    if value <= 0:
        logger.warning(
            f"Ignoring {ARTICLE_LLM_TIMEOUT_ENV}={raw!r}; using "
            f"{DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS:g}s"
        )
        return DEFAULT_ARTICLE_LLM_TIMEOUT_SECONDS
    return value


def _exception_text(exc: BaseException) -> str:
    parts: list[str] = []
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen and len(parts) < 8:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        nxt = current.__cause__ or current.__context__
        current = nxt if isinstance(nxt, BaseException) else None
    return " ".join(parts)


def _transport_failure(exc: BaseException) -> Optional[BaseException]:
    """The dropped-connection or timeout error in this chain, if any."""
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ARTICLE_TRANSPORT_ERRORS):
            return current
        nxt = current.__cause__ or current.__context__
        current = nxt if isinstance(nxt, BaseException) else None
    return None


def _rejected_reasoning_param(exc: BaseException) -> bool:
    """True when the provider refused the reasoning-effort parameter."""
    if _transport_failure(exc) is not None:
        return False
    text = _exception_text(exc).lower()
    if "extra_body" in text and "unexpected" in text:
        return True
    if "reasoning_effort" not in text and "reasoning effort" not in text:
        return False
    markers = (
        "unsupported",
        "not support",
        "unknown",
        "unrecognized",
        "unexpected",
        "invalid",
        "400",
    )
    return any(marker in text for marker in markers)


def _is_chat_openai(model: object) -> bool:
    try:
        from langchain_openai import ChatOpenAI
    except ImportError:  # pragma: no cover
        return False
    return isinstance(model, ChatOpenAI)


def _bind_article_model(model: object, effort: Optional[str], timeout: float):
    """Bind per-request params the provider can actually accept.

    Esperanto 2.28's OpenAI-compatible client, which is what the xAI profile
    uses, takes provider fields only as ``extra_body`` on ``chat_complete`` /
    ``achat_complete`` and merges that dict into the top-level JSON.
    ``LanguageModel.to_langchain()`` does not forward ``extra_body``. It
    returns LangChain's ``ChatOpenAI``. Binding ``extra_body`` on that model
    reaches the same bytes: the OpenAI SDK merges ``extra_body`` into the
    chat-completions body, so ``reasoning_effort`` is a top-level field.

    On that same model, ``timeout`` is the per-request client timeout, so
    this call is not cut off by the shared ``ESPERANTO_LLM_TIMEOUT`` (180s)
    while it is still inside ``ARTICLE_LLM_TIMEOUT_SECONDS``.
    """
    kwargs: dict = {}
    if _is_chat_openai(model):
        kwargs["timeout"] = timeout
    if effort:
        existing = getattr(model, "extra_body", None) or {}
        if not isinstance(existing, dict):
            try:
                existing = dict(existing)
            except (TypeError, ValueError):
                existing = {}
        kwargs["extra_body"] = {**existing, "reasoning_effort": effort}
    if not kwargs:
        return model
    bind = getattr(model, "bind", None)
    if bind is None:
        logger.warning(
            "Article model has no bind(); calling it without reasoning_effort"
        )
        return model
    try:
        return bind(**kwargs)
    except Exception as exc:
        logger.warning(
            f"Could not bind article model parameters ({exc}); "
            "calling the model without them"
        )
        return model


async def _stream_message(model: object, messages: list) -> AIMessage:
    combined = None
    async for chunk in model.astream(messages):  # type: ignore[attr-defined]
        combined = chunk if combined is None else combined + chunk
    if combined is None:
        return AIMessage(content="")
    return combined


async def _complete_once(
    model: object,
    messages: list,
    *,
    stream: bool,
    effort: Optional[str],
    timeout: float,
):
    runnable = _bind_article_model(model, effort, timeout)
    if stream:
        return await _stream_message(runnable, messages)
    return await runnable.ainvoke(messages)  # type: ignore[attr-defined]


async def _complete_article(
    model: object,
    messages: list,
    *,
    stream: bool,
    effort: Optional[str],
):
    """Stream or call the model. A rejected reasoning effort is tried once more.

    The whole attempt, including that retry, stops at
    ``ARTICLE_LLM_TIMEOUT_SECONDS`` so a hung request fails the job.
    """
    timeout = article_llm_timeout_seconds()

    async def attempt():
        try:
            return await _complete_once(
                model, messages, stream=stream, effort=effort, timeout=timeout
            )
        except Exception as exc:
            if not effort or not _rejected_reasoning_param(exc):
                raise
            logger.warning(
                "Provider rejected reasoning_effort "
                f"({type(exc).__name__}); retrying the article call without it"
            )
            return await _complete_once(
                model, messages, stream=stream, effort=None, timeout=timeout
            )

    try:
        return await asyncio.wait_for(attempt(), timeout)
    except TimeoutError as exc:
        raise TimeoutError(
            f"The model did not finish the article within {timeout:g} seconds."
        ) from exc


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


async def insight_saved_for_command(
    source_id: str, command_id: str
) -> Optional[ArticleResult]:
    """The insight this job already wrote, if a retry is looking again."""
    if not command_id.strip():
        return None
    rows = await repo_query(
        """
        SELECT id, content, insight_type FROM source_insight
        WHERE source = $source_id AND command_id = $command_id
        LIMIT 1
        """,
        {
            "source_id": ensure_record_id(source_id),
            "command_id": command_id,
        },
    )
    if not rows:
        return None
    row = rows[0]
    content = row.get("content") or ""
    if not isinstance(content, str) or not content.strip():
        return None
    return ArticleResult(
        title=read_front_matter_title(content) or "",
        insight_id=str(row.get("id") or ""),
        insight_type=str(row.get("insight_type") or ""),
        content=content,
    )


async def persist_article_insight(
    source_id: str,
    insight_type: str,
    content: str,
    *,
    command_id: Optional[str] = None,
) -> str:
    """Create the insight row and queue ``embed_insight``, like ``create_insight``.

    ``Source.add_insight`` only queues that command and returns a job id.
    The article response needs the insight id, so the same write runs here.
    The stored text keeps its front matter. Insight embedding is unchanged:
    the queued job embeds the stored content. ``command_id`` ties the row to
    the job so a retry does not save a second copy.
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
                    "content": $content,
                    "command_id": $command_id
                };
                """,
                {
                    "source_id": ensure_record_id(source_id),
                    "insight_type": insight_type,
                    "content": content,
                    "command_id": command_id,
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
    command_id: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
) -> ArticleResult:
    """Draft the article and store the model output as an insight of ``source``.

    The text is saved as the model wrote it, after thinking content is removed.
    The Article Draft prompt decides the shape, including any front matter.
    ``reasoning_effort``, when set, overrides ``ARTICLE_REASONING_EFFORT``.
    """
    if not source.full_text or not source.full_text.strip():
        raise InvalidInputError("Source has no text content")
    if not source.id:
        raise InvalidInputError("Source has no id")

    try:
        if command_id:
            saved = await insight_saved_for_command(str(source.id), command_id)
            if saved is not None:
                logger.info(
                    f"Article for command {command_id} was already saved "
                    f"as {saved.insight_id}"
                )
                return saved

        # A bad value fails before the model is called.
        effort = resolve_article_reasoning_effort(reasoning_effort)
        rules = transformation or await resolve_article_transformation()
        system_prompt = await _system_prompt(rules, now)
        human = _human_message(source, messages, instructions)
        model = await provision_langchain_model(
            system_prompt + human,
            rules.model_id,
            "transformation",
            max_tokens=get_transformation_max_tokens(),
        )
        response = await _complete_article(
            model,
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=human),
            ],
            stream=article_llm_stream(),
            effort=effort,
        )
        _reject_truncated(response)
        content = clean_thinking_content(extract_text_content(response.content)).strip()
        if not content:
            raise IncompleteGenerationError(
                "The model returned an empty article. Nothing was saved."
            )

        insight_id = await persist_article_insight(
            str(source.id), rules.title, content, command_id=command_id
        )
        return ArticleResult(
            title=read_front_matter_title(content) or "",
            insight_id=insight_id,
            insight_type=rules.title,
            content=content,
        )
    except OpenNotebookError:
        raise
    except Exception as exc:
        transport = _transport_failure(exc)
        if transport is not None:
            if transport is exc:
                raise
            raise transport from exc
        error_class, user_message = classify_error(exc)
        raise error_class(user_message) from exc
