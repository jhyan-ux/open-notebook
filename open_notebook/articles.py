"""Write a website article from one source and its chat, and save it as an insight.

Source chat does not call tools. The graph is one synchronous model call, and
the chat models reached through Esperanto do not all support ``bind_tools``.
``POST /api/sources/{source_id}/article`` runs this module instead. The source
chat page has a button that calls it.

The transformation named by ``ARTICLE_TRANSFORMATION`` (default ``Article Draft``)
supplies the writing instructions. ``publish``, ``pinned``, ``graph`` and
``date`` are filled here. The model supplies the title, slug, tags, summary
and body. Tags are rewritten to lowercase English before they are counted.
"""

import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

from ai_prompter import Prompter
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers.pydantic import PydanticOutputParser
from loguru import logger
from pydantic import BaseModel, Field, ValidationError, field_validator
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
from open_notebook.utils.front_matter import split_leading_front_matter
from open_notebook.utils.text_utils import extract_text_content

ARTICLE_TRANSFORMATION_ENV = "ARTICLE_TRANSFORMATION"
DEFAULT_ARTICLE_TRANSFORMATION = "Article Draft"
SHANGHAI = ZoneInfo("Asia/Shanghai")

MIN_TAGS = 3
MAX_TAGS = 6
# The comma-separated value after ``tag: ``, not the YAML key.
MAX_TAG_LINE = 80
# A raw tag that contains a list separator is dropped whole. The joined line
# is what the site splits on, so a comma inside one tag would become two.
_TAG_SEPARATORS = set(",，、;；")
_TAG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SLUG_RE = _TAG_RE

TAG_RETRY_NOTE = (
    "The previous tags were not usable. Return 3 to 6 English tags. "
    "Each tag is lowercase ASCII words joined by hyphens, using only "
    "a-z, 0-9 and hyphens, for example ai, hardware, product-thinking. "
    "Do not put a comma inside a tag. Non-English characters are removed, "
    "and fewer than 3 tags left means nothing is saved."
)
TAG_ERROR = (
    "The article needs 3 to 6 English tags (lowercase words joined by "
    "hyphens, at most 80 characters once joined with commas). The model "
    "did not return enough usable tags, so the article was not saved."
)

_SAVE_ATTEMPTS = 3


class ArticleDraft(BaseModel):
    """Fields the model is allowed to choose. The front matter around them is built in code."""

    title: str = Field(description="Article title, usually Chinese")
    slug: str = Field(
        description="English kebab-case slug: lowercase a-z, digits and hyphens"
    )
    tags: list[str] = Field(
        description=(
            "3 to 6 English tags. Lowercase ASCII words joined by hyphens, "
            "for example ai, hardware, product-thinking. No commas inside a tag."
        )
    )
    summary: str = Field(description="One sentence saying what the article is about")
    body: str = Field(
        description="Markdown body. No level-1 heading. No YAML front matter."
    )

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_from_a_string(cls, value: object) -> object:
        # A model that returns one comma-separated string instead of a list
        # still gets a chance to land in the 3..6 range after normalization.
        if isinstance(value, str):
            return re.split(r"[,，、;；]", value)
        return value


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


def shanghai_today(now: Optional[datetime] = None) -> str:
    """Calendar date in Asia/Shanghai as ``YYYY-MM-DD``."""
    if now is None:
        moment = datetime.now(SHANGHAI)
    elif now.tzinfo is None:
        moment = now.replace(tzinfo=SHANGHAI)
    else:
        moment = now.astimezone(SHANGHAI)
    return moment.date().isoformat()


def _ascii_words(value: str) -> str:
    """Lowercase ASCII words joined by hyphens. Non-ASCII is a word break."""
    folded = unicodedata.normalize("NFKD", value).lower()
    pieces = [
        char if ("a" <= char <= "z" or "0" <= char <= "9") else "-" for char in folded
    ]
    return re.sub(r"-{2,}", "-", "".join(pieces)).strip("-")


def normalize_tag(raw: str) -> str:
    """Turn one model tag into lowercase ASCII words joined by hyphens.

    A tag that contains a comma or ``，、;；`` is dropped: those characters
    split the front matter line. Anything else that is not ``a-z`` or ``0-9``
    (spaces, punctuation, and non-ASCII) becomes a hyphen between words.
    An empty result means the tag is dropped.
    """
    text = raw.strip()
    if not text or any(char in _TAG_SEPARATORS for char in text):
        return ""
    slug = _ascii_words(text)
    if not slug or not _TAG_RE.fullmatch(slug):
        return ""
    return slug


def join_tags(tags: Sequence[str]) -> str:
    return ", ".join(tags)


def normalize_tags(raw: Sequence[str]) -> list[str]:
    """Dedupe, sanitize, then enforce the count and the 80-character line.

    More than six tags keeps the first six. A joined line longer than 80
    characters drops tags from the end, and stops at three. Fewer than three
    is left for the caller to retry.
    """
    seen: set[str] = set()
    tags: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        tag = normalize_tag(item)
        if not tag or tag in seen:
            continue
        seen.add(tag)
        tags.append(tag)
    if len(tags) > MAX_TAGS:
        tags = tags[:MAX_TAGS]
    while len(tags) > MIN_TAGS and len(join_tags(tags)) > MAX_TAG_LINE:
        tags.pop()
    return tags


def tags_are_valid(tags: Sequence[str]) -> bool:
    if not MIN_TAGS <= len(tags) <= MAX_TAGS:
        return False
    if len(join_tags(tags)) > MAX_TAG_LINE:
        return False
    return all(_TAG_RE.fullmatch(tag) for tag in tags)


def sanitize_slug(slug: str, title: str = "") -> str:
    """Lowercase ASCII slug. Falls back to the title, then to ``article``."""
    for candidate in (slug, title):
        cleaned = _ascii_words(candidate)
        if cleaned and _SLUG_RE.fullmatch(cleaned):
            return cleaned
    return "article"


def yaml_scalar(value: str) -> str:
    """A YAML value that round-trips as this string. Plain when it is safe."""
    if (
        value
        and value == value.strip()
        and value.lower() not in {"true", "false", "null", "yes", "no", "~"}
        and not re.search(r"[:#&*!|>'\"%@`{}\[\]\n\r\t,]", value)
    ):
        return value
    escaped: list[str] = []
    for char in value:
        if char == "\\":
            escaped.append("\\\\")
        elif char == '"':
            escaped.append('\\"')
        elif char == "\n":
            escaped.append("\\n")
        elif char == "\r":
            escaped.append("\\r")
        elif char == "\t":
            escaped.append("\\t")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def clean_body(body: str) -> str:
    """Drop a leading front matter block and one leading H1. The assembler writes those."""
    text = body.strip()
    split = split_leading_front_matter(text)
    if split.found:
        text = split.text.strip()
    lines = text.splitlines()
    if lines and (lines[0].startswith("# ") or lines[0] == "#"):
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
        text = "\n".join(lines).strip()
    return text


def assemble_article(
    *,
    title: str,
    slug: str,
    tags: Sequence[str],
    summary: str,
    body: str,
    today: str,
) -> str:
    """Front matter in a fixed order. Booleans and the date are not the model's."""
    lines = [
        "---",
        f"title: {yaml_scalar(title)}",
        "publish: false",
        f"slug: {slug}",
        f"date: {today}",
        f"tag: {join_tags(tags)}",
        f"summary: {yaml_scalar(summary)}",
        "pinned: false",
        "graph: false",
        "---",
        body.rstrip() + "\n",
    ]
    return "\n".join(lines)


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
    reminder: str,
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
    if reminder:
        parts.extend(["", "# RETRY", reminder])
    return "\n".join(parts)


def _parse_draft(content: object) -> ArticleDraft:
    text = clean_thinking_content(extract_text_content(content)).strip()
    if not text:
        raise IncompleteGenerationError(
            "The model returned an empty article. Nothing was saved."
        )
    fenced = re.search(
        r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL | re.IGNORECASE
    )
    candidate = fenced.group(1) if fenced else text
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end <= start:
        raise IncompleteGenerationError(
            "The model did not return the article fields. Nothing was saved."
        )
    try:
        return ArticleDraft.model_validate_json(candidate[start : end + 1])
    except ValidationError as exc:
        raise IncompleteGenerationError(
            "The model did not return the article fields. Nothing was saved."
        ) from exc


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


async def _writing_instructions(transformation: Transformation) -> str:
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
    return instructions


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
    """Draft the article and store it as an insight of ``source``."""
    if not source.full_text or not source.full_text.strip():
        raise InvalidInputError("Source has no text content")
    if not source.id:
        raise InvalidInputError("Source has no id")

    try:
        rules = transformation or await resolve_article_transformation()
        writing = await _writing_instructions(rules)
        parser: PydanticOutputParser[ArticleDraft] = PydanticOutputParser(
            pydantic_object=ArticleDraft
        )
        system_prompt = Prompter(
            prompt_template="article/system",
            parser=parser,  # type: ignore[arg-type]
        ).render(data={"instructions": writing})

        human = _human_message(source, messages, instructions, "")
        model = await provision_langchain_model(
            system_prompt + human,
            rules.model_id,
            "transformation",
            max_tokens=8192,
            structured={"type": "json"},
        )

        async def one_draft(reminder: str) -> tuple[ArticleDraft, list[str]]:
            payload = [
                SystemMessage(content=system_prompt),
                HumanMessage(
                    content=_human_message(source, messages, instructions, reminder)
                ),
            ]
            response = await model.ainvoke(payload)
            _reject_truncated(response)
            draft = _parse_draft(response.content)
            return draft, normalize_tags(draft.tags)

        draft, tags = await one_draft("")
        if not tags_are_valid(tags):
            draft, tags = await one_draft(TAG_RETRY_NOTE)
            if not tags_are_valid(tags):
                raise IncompleteGenerationError(TAG_ERROR)

        title = draft.title.strip()
        summary = draft.summary.strip()
        body = clean_body(draft.body)
        if not title or not summary or not body:
            raise IncompleteGenerationError(
                "The model returned an article with an empty title, summary "
                "or body. Nothing was saved."
            )

        content = assemble_article(
            title=title,
            slug=sanitize_slug(draft.slug, title),
            tags=tags,
            summary=summary,
            body=body,
            today=shanghai_today(now),
        )
        insight_id = await persist_article_insight(str(source.id), rules.title, content)
        return ArticleResult(
            title=title,
            insight_id=insight_id,
            insight_type=rules.title,
            content=content,
        )
    except OpenNotebookError:
        raise
    except Exception as exc:
        error_class, user_message = classify_error(exc)
        raise error_class(user_message) from exc
