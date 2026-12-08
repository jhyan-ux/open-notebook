"""Read embeddings already stored in SurrealDB, one chunk at a time.

``GET /api/brain/embeddings`` returns the vectors Open Notebook has saved.
It does not call an embedding model and it does not average chunks. Note
text, source text, and chunk text are not part of that response.

``GET /api/brain/chunks/{chunk_id}`` returns the text of one chunk.
``GET /api/brain/chunk/{chunk_id}`` is the same read, limited to a
``note`` or ``source_embedding`` id. The graph page uses it so a chunk
node can show its stored text without putting that text on the graph.

Membership follows ``Notebook.get_notes`` and ``Notebook.get_sources``:
notes are linked by the ``artifact`` edge (``in`` is the note, ``out`` is
the notebook) and sources by the ``reference`` edge. A document in several
of the selected notebooks is returned once per notebook.

A note's single embedding is one chunk whose ``chunk_id`` is the note
record id (``note:abc``), not ``note:abc#0``. A source chunk's
``chunk_id`` is the ``source_embedding`` record id. ``order`` is the
stored ``source_embedding.order``. A row without ``order`` is placed after
the numbered rows, sorted by ``chunk_id``, and given ``max(order) + 1``,
then +2, and so on. When no row has ``order``, those positions are
``0..n-1`` in ``chunk_id`` order.

Character offsets are not stored. For a source they are the code-point
indexes of each chunk's stored text inside ``full_text``, taking the first
match at or after the previous chunk's end, in the order above. A chunk
that cannot be found has ``char_start`` and ``char_end`` null. For a note
they are the body's place inside ``content``: ``char_start`` is where the
body begins after a leading YAML front matter block (``0`` when there is
no such block) and ``char_end`` is the end of that body. Without a string
``content`` both are null. ``GET /api/brain/chunks/{note id}`` returns the
body only. ``len`` counts Unicode code points. The note's ``content_hash``
is still the hash of the full stored content.
"""

import asyncio
import base64
import hashlib
import math
import re
import textwrap
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, NoReturn, Optional

from fastapi import APIRouter, HTTPException, Query
from loguru import logger
from pydantic import BaseModel, Field

from open_notebook.ai.models import DefaultModels, Model
from open_notebook.database.repository import ensure_record_id, repo_query
from open_notebook.exceptions import (
    DatabaseOperationError,
    InvalidInputError,
    NotFoundError,
    OpenNotebookError,
)
from open_notebook.utils.front_matter import split_leading_front_matter

router = APIRouter(prefix="/brain")

# The graph page asks for one chunk by the id stored on the embedding row.
_CHUNK_ID = re.compile(r"^(note|source_embedding):[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")

_DEFAULT_LIMIT = 50
_MAX_LIMIT = 200

_NOTEBOOKS = "SELECT id, name FROM notebook"

# Same edge direction as Notebook.get_notes / get_sources. Only the fields
# needed to list and page documents are read here. Vectors and bodies are
# loaded for the current page.
_NOTES = textwrap.dedent(
    """
    SELECT in.id AS id, in.title AS title, in.updated AS updated,
        out AS notebook_id
    FROM artifact
    WHERE out IN $notebook_ids
    """
).strip()

_SOURCES = textwrap.dedent(
    """
    SELECT in.id AS id, in.title AS title, in.updated AS updated,
        out AS notebook_id
    FROM reference
    WHERE out IN $notebook_ids
    """
).strip()

_NOTE_PAGE = "SELECT id, content, embedding FROM note WHERE id IN $note_ids"

_SOURCE_PAGE = "SELECT id, full_text, title FROM source WHERE id IN $source_ids"

# ``content`` is read only to locate the chunk. It is not returned by the
# list endpoint.
_EMBEDDINGS = textwrap.dedent(
    """
    SELECT id, source, order, content, embedding
    FROM source_embedding
    WHERE source IN $source_ids
    """
).strip()

_ONE_NOTE = "SELECT id, content, embedding FROM note WHERE id = $chunk_id"

_ONE_CHUNK = textwrap.dedent(
    """
    SELECT id, source, order, content, embedding
    FROM source_embedding
    WHERE id = $chunk_id
    """
).strip()

_ONE_SOURCE = "SELECT id, full_text FROM source WHERE id = $source_id"

_SIBLINGS = textwrap.dedent(
    """
    SELECT id, source, order, content, embedding
    FROM source_embedding
    WHERE source = $source_id
    """
).strip()


class BrainEmbeddingChunk(BaseModel):
    chunk_id: str
    order: int
    char_start: Optional[int] = None
    char_end: Optional[int] = None
    vector: list[float]


class BrainEmbeddingItem(BaseModel):
    id: str
    kind: Literal["note", "source"]
    title: Optional[str] = None
    notebook_id: str
    notebook_name: str
    updated: Optional[str] = None
    content_hash: str
    chunks: list[BrainEmbeddingChunk]


class BrainEmbeddingsResponse(BaseModel):
    model: Optional[str] = Field(
        None, description="Name of the default embedding model, if one is set."
    )
    dim: int = Field(
        0,
        description="Length of the vectors on this page, or 0 when this page has none.",
    )
    items: list[BrainEmbeddingItem]
    missing_notebooks: list[str] = Field(
        default_factory=list,
        description="Requested notebook names that matched no notebook.",
    )
    next_cursor: Optional[str] = Field(
        None, description="Pass as cursor to read the next page. Null on the last page."
    )


class BrainChunkText(BaseModel):
    chunk_id: str
    parent_id: str
    order: int
    char_start: Optional[int] = None
    char_end: Optional[int] = None
    text: Optional[str] = None


@dataclass
class _Membership:
    id: str
    kind: Literal["note", "source"]
    title: Optional[str]
    notebook_id: str
    notebook_name: str
    updated: Optional[str]
    updated_at: Optional[datetime]


@dataclass
class _StoredChunk:
    chunk_id: str
    order: Optional[int]
    text: Optional[str]
    vector: list[float]


def parse_notebook_names(raw: Optional[str]) -> Optional[list[str]]:
    """Notebook names to export, or None when the caller asked for all of them.

    A missing or blank value means every notebook. Names are trimmed, empty
    pieces are dropped, and repeats are ignored. Matching is exact and
    case-sensitive against the stored name.
    """
    if raw is None:
        return None
    names: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        name = part.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names or None


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(result: Any) -> list[dict[str, Any]]:
    if result is None:
        return []
    if isinstance(result, dict):
        return [result]
    if not isinstance(result, list):
        return []
    return [row for row in result if isinstance(row, dict)]


def _id_str(value: Any) -> str:
    if isinstance(value, dict):
        return _id_str(value.get("id"))
    if value is None:
        return ""
    return str(value).strip()


def _optional_text(value: Any) -> Optional[str]:
    if isinstance(value, str):
        return value
    if value is None:
        return None
    return str(value)


def _as_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _timestamp(value: Any) -> Optional[str]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _as_vector(value: Any) -> Optional[list[float]]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return None
    if len(value) == 0:
        return None
    vector: list[float] = []
    for component in value:
        if isinstance(component, bool) or not isinstance(component, (int, float)):
            return None
        number = float(component)
        if not math.isfinite(number):
            return None
        vector.append(number)
    return vector


def _stored_order(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _modal_length(vectors: list[list[float]]) -> int:
    counts: dict[int, int] = {}
    order: list[int] = []
    for vector in vectors:
        length = len(vector)
        if length not in counts:
            order.append(length)
            counts[length] = 0
        counts[length] += 1
    return max(order, key=lambda length: (counts[length], -order.index(length)))


def _encode_cursor(offset: int) -> str:
    raw = f"o:{offset}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode()).decode()
        prefix, number = raw.split(":", 1)
        if prefix != "o":
            raise ValueError
        offset = int(number)
        if offset < 0:
            raise ValueError
    except Exception:
        raise InvalidInputError("Invalid cursor") from None
    return offset


def _parse_since(raw: Optional[str]) -> Optional[datetime]:
    if raw is None or not raw.strip():
        return None
    parsed = _as_datetime(raw)
    if parsed is None:
        raise InvalidInputError("since must be an ISO-8601 timestamp")
    return parsed


def _page_start(cursor: Optional[str], offset: Optional[int]) -> int:
    if cursor is not None and offset is not None:
        raise InvalidInputError("Pass cursor or offset, not both")
    if cursor is not None:
        return _decode_cursor(cursor)
    return 0 if offset is None else offset


def _spans(
    full_text: Optional[str], texts: list[Optional[str]]
) -> list[tuple[Optional[int], Optional[int]]]:
    """Code-point spans of each chunk text inside ``full_text``.

    Each search starts at the previous chunk's end. A miss does not advance
    the cursor, and that chunk's offsets are null.
    """
    if not isinstance(full_text, str):
        return [(None, None) for _text in texts]
    search_from = 0
    located: list[tuple[Optional[int], Optional[int]]] = []
    for text in texts:
        if not text:
            located.append((None, None))
            continue
        found = full_text.find(text, search_from)
        if found < 0:
            located.append((None, None))
            continue
        end = found + len(text)
        located.append((found, end))
        search_from = end
    return located


def _sequence(chunks: list[_StoredChunk]) -> list[_StoredChunk]:
    numbered = [chunk for chunk in chunks if chunk.order is not None]
    bare = [chunk for chunk in chunks if chunk.order is None]
    numbered.sort(
        key=lambda chunk: (
            chunk.order if chunk.order is not None else 0,
            chunk.chunk_id,
        )
    )
    bare.sort(key=lambda chunk: chunk.chunk_id)
    start = (
        max(chunk.order for chunk in numbered if chunk.order is not None) + 1
        if numbered
        else 0
    )
    for index, chunk in enumerate(bare):
        chunk.order = start + index
    return numbered + bare


def _stored_chunks(rows: list[dict[str, Any]]) -> list[_StoredChunk]:
    stored: list[_StoredChunk] = []
    for row in rows:
        vector = _as_vector(row.get("embedding"))
        chunk_id = _id_str(row.get("id"))
        if vector is None or not chunk_id:
            continue
        text = row.get("content")
        stored.append(
            _StoredChunk(
                chunk_id=chunk_id,
                order=_stored_order(row.get("order")),
                text=text if isinstance(text, str) else None,
                vector=vector,
            )
        )
    return _sequence(stored)


def _public_chunks(
    stored: list[_StoredChunk], full_text: Optional[str]
) -> list[BrainEmbeddingChunk]:
    spans = _spans(full_text, [chunk.text for chunk in stored])
    public: list[BrainEmbeddingChunk] = []
    for chunk, (start, end) in zip(stored, spans):
        public.append(
            BrainEmbeddingChunk(
                chunk_id=chunk.chunk_id,
                order=chunk.order if chunk.order is not None else 0,
                char_start=start,
                char_end=end,
                vector=chunk.vector,
            )
        )
    return public


def _note_passage(
    content: Any,
) -> tuple[Optional[str], Optional[int], Optional[int]]:
    """Body text and its code-point span inside the stored note content.

    A leading YAML front matter block is not part of the body. The span is
    ``content[start:end]``. Without a string ``content``, all three are null.
    """
    if isinstance(content, str):
        split = split_leading_front_matter(content)
        return split.text, split.start, split.end
    return None, None, None


def _note_span(content: Any) -> tuple[Optional[int], Optional[int]]:
    if not isinstance(content, str):
        return None, None
    split = split_leading_front_matter(content)
    return split.start, split.end


def _note_hash(content: Any) -> str:
    if isinstance(content, str):
        return _sha256(content)
    return _sha256("")


def _source_hash(full_text: Any, title: Optional[str]) -> str:
    if isinstance(full_text, str) and full_text.strip():
        return _sha256(full_text)
    if isinstance(title, str):
        return _sha256(title)
    return _sha256("")


def _vector_dim(items: list[BrainEmbeddingItem]) -> int:
    vectors = [chunk.vector for item in items for chunk in item.chunks]
    if not vectors:
        return 0
    return _modal_length(vectors)


def _sort_key(item: _Membership) -> tuple[str, str, str, str, str]:
    return (
        item.notebook_name.casefold(),
        item.kind,
        (item.title or "").casefold(),
        item.id,
        item.notebook_id,
    )


async def _query(
    statement: str, params: Optional[dict[str, Any]] = None
) -> list[dict[str, Any]]:
    try:
        result = await repo_query(statement, params)
    except OpenNotebookError:
        raise
    except Exception as exc:
        logger.error(f"Stored embedding query failed ({type(exc).__name__})")
        raise DatabaseOperationError("Failed to read stored embeddings") from exc
    return _rows(result)


async def _empty_rows() -> list[dict[str, Any]]:
    return []


async def _default_embedding_model_name() -> Optional[str]:
    defaults = await DefaultModels.get_instance()
    raw = defaults.default_embedding_model
    if raw is None:
        return None
    model_id = str(raw).strip()
    if not model_id:
        return None
    info = await Model.get_display_info_for_ids([model_id])
    record = info.get(model_id)
    if record is None and len(info) == 1:
        record = next(iter(info.values()))
    if not record:
        return None
    name = record.get("name", "")
    if not isinstance(name, str):
        return None
    name = name.strip()
    return name or None


def _select_notebooks(
    rows: list[dict[str, Any]], requested: Optional[list[str]]
) -> tuple[list[dict[str, str]], list[str]]:
    catalog: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    found_names: set[str] = set()
    for row in rows:
        notebook_id = _id_str(row.get("id"))
        if not notebook_id or notebook_id in seen_ids:
            continue
        name = row.get("name")
        if not isinstance(name, str):
            name = ""
        seen_ids.add(notebook_id)
        catalog.append({"id": notebook_id, "name": name})
        if name:
            found_names.add(name)
    if requested is None:
        return catalog, []
    wanted = set(requested)
    selected = [item for item in catalog if item["name"] in wanted]
    missing = [name for name in requested if name not in found_names]
    return selected, missing


def _memberships(
    rows: list[dict[str, Any]],
    names: dict[str, str],
    *,
    kind: Literal["note", "source"],
    document_key: str,
) -> list[_Membership]:
    found: list[_Membership] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        document = row.get(document_key)
        if not isinstance(document, dict):
            document = row
        document_id = _id_str(document.get("id"))
        notebook_id = _id_str(row.get("notebook_id"))
        if not notebook_id:
            notebook = row.get("notebook")
            if isinstance(notebook, dict):
                notebook_id = _id_str(notebook.get("id"))
            else:
                notebook_id = _id_str(notebook)
        if not document_id or notebook_id not in names:
            continue
        key = (document_id, notebook_id)
        if key in seen:
            continue
        seen.add(key)
        updated = document.get("updated")
        found.append(
            _Membership(
                id=document_id,
                kind=kind,
                title=_optional_text(document.get("title")),
                notebook_id=notebook_id,
                notebook_name=names[notebook_id],
                updated=_timestamp(updated),
                updated_at=_as_datetime(updated),
            )
        )
    return found


def _index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows:
        record_id = _id_str(row.get("id"))
        if record_id and record_id not in indexed:
            indexed[record_id] = row
    return indexed


def _group_chunks(rows: list[dict[str, Any]]) -> dict[str, list[_StoredChunk]]:
    grouped_rows: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        source_id = _id_str(row.get("source"))
        if source_id:
            grouped_rows.setdefault(source_id, []).append(row)
    return {
        source_id: _stored_chunks(source_rows)
        for source_id, source_rows in grouped_rows.items()
    }


def _note_item(membership: _Membership, document: dict[str, Any]) -> BrainEmbeddingItem:
    content = document.get("content")
    vector = _as_vector(document.get("embedding"))
    chunks: list[BrainEmbeddingChunk] = []
    if vector is not None:
        start, end = _note_span(content)
        chunks.append(
            BrainEmbeddingChunk(
                chunk_id=membership.id,
                order=0,
                char_start=start,
                char_end=end,
                vector=vector,
            )
        )
    return BrainEmbeddingItem(
        id=membership.id,
        kind="note",
        title=membership.title,
        notebook_id=membership.notebook_id,
        notebook_name=membership.notebook_name,
        updated=membership.updated,
        content_hash=_note_hash(content),
        chunks=chunks,
    )


def _source_item(
    membership: _Membership,
    document: dict[str, Any],
    stored: list[_StoredChunk],
) -> BrainEmbeddingItem:
    full_text = document.get("full_text")
    return BrainEmbeddingItem(
        id=membership.id,
        kind="source",
        title=membership.title,
        notebook_id=membership.notebook_id,
        notebook_name=membership.notebook_name,
        updated=membership.updated,
        content_hash=_source_hash(full_text, membership.title),
        chunks=_public_chunks(
            stored, full_text if isinstance(full_text, str) else None
        ),
    )


def _record_id(value: str, table: str) -> Any:
    text = value.strip()
    if not text.startswith(f"{table}:") or text == f"{table}:":
        raise NotFoundError("Chunk not found")
    try:
        return ensure_record_id(text)
    except Exception:
        raise NotFoundError("Chunk not found") from None


async def _note_chunk(chunk_id: str) -> BrainChunkText:
    rows = await _query(_ONE_NOTE, {"chunk_id": _record_id(chunk_id, "note")})
    if not rows or _as_vector(rows[0].get("embedding")) is None:
        raise NotFoundError("Chunk not found")
    text, start, end = _note_passage(rows[0].get("content"))
    return BrainChunkText(
        chunk_id=_id_str(rows[0].get("id")) or chunk_id,
        parent_id=_id_str(rows[0].get("id")) or chunk_id,
        order=0,
        char_start=start,
        char_end=end,
        text=text,
    )


async def _source_chunk(chunk_id: str) -> BrainChunkText:
    rows = await _query(
        _ONE_CHUNK, {"chunk_id": _record_id(chunk_id, "source_embedding")}
    )
    if not rows:
        raise NotFoundError("Chunk not found")
    row = rows[0]
    resolved_id = _id_str(row.get("id")) or chunk_id.strip()
    source_id = _id_str(row.get("source"))
    text = row.get("content") if isinstance(row.get("content"), str) else None
    if _as_vector(row.get("embedding")) is None or not source_id:
        order = _stored_order(row.get("order"))
        return BrainChunkText(
            chunk_id=resolved_id,
            parent_id=source_id,
            order=0 if order is None else order,
            char_start=None,
            char_end=None,
            text=text,
        )
    sibling_rows, source_rows = await asyncio.gather(
        _query(_SIBLINGS, {"source_id": ensure_record_id(source_id)}),
        _query(_ONE_SOURCE, {"source_id": ensure_record_id(source_id)}),
    )
    full_text = source_rows[0].get("full_text") if source_rows else None
    stored = _stored_chunks(sibling_rows)
    spans = _spans(
        full_text if isinstance(full_text, str) else None,
        [chunk.text for chunk in stored],
    )
    for chunk, (start, end) in zip(stored, spans):
        if chunk.chunk_id == resolved_id:
            return BrainChunkText(
                chunk_id=chunk.chunk_id,
                parent_id=source_id,
                order=chunk.order if chunk.order is not None else 0,
                char_start=start,
                char_end=end,
                text=chunk.text,
            )
    raise NotFoundError("Chunk not found")


async def list_stored_embeddings(
    notebooks: Optional[str],
    *,
    limit: int = _DEFAULT_LIMIT,
    offset: Optional[int] = None,
    cursor: Optional[str] = None,
    since: Optional[str] = None,
) -> BrainEmbeddingsResponse:
    start = _page_start(cursor, offset)
    since_at = _parse_since(since)
    requested = parse_notebook_names(notebooks)
    notebook_rows, model_name = await asyncio.gather(
        _query(_NOTEBOOKS),
        _default_embedding_model_name(),
    )
    selected, missing = _select_notebooks(notebook_rows, requested)
    if not selected:
        return BrainEmbeddingsResponse(
            model=model_name,
            dim=0,
            items=[],
            missing_notebooks=missing,
            next_cursor=None,
        )

    names = {item["id"]: item["name"] for item in selected}
    notebook_ids = [ensure_record_id(item["id"]) for item in selected]
    note_rows, source_rows = await asyncio.gather(
        _query(_NOTES, {"notebook_ids": notebook_ids}),
        _query(_SOURCES, {"notebook_ids": notebook_ids}),
    )
    memberships = _memberships(
        note_rows, names, kind="note", document_key="note"
    ) + _memberships(source_rows, names, kind="source", document_key="source")
    if since_at is not None:
        memberships = [
            item
            for item in memberships
            if item.updated_at is not None and item.updated_at >= since_at
        ]
    memberships.sort(key=_sort_key)
    page = memberships[start : start + limit]
    next_cursor = (
        _encode_cursor(start + limit) if start + limit < len(memberships) else None
    )
    note_ids = list(dict.fromkeys(item.id for item in page if item.kind == "note"))
    source_ids = list(dict.fromkeys(item.id for item in page if item.kind == "source"))
    note_task = (
        _query(
            _NOTE_PAGE,
            {"note_ids": [ensure_record_id(note_id) for note_id in note_ids]},
        )
        if note_ids
        else _empty_rows()
    )
    source_task = (
        _query(
            _SOURCE_PAGE,
            {"source_ids": [ensure_record_id(source_id) for source_id in source_ids]},
        )
        if source_ids
        else _empty_rows()
    )
    embedding_task = (
        _query(
            _EMBEDDINGS,
            {"source_ids": [ensure_record_id(source_id) for source_id in source_ids]},
        )
        if source_ids
        else _empty_rows()
    )
    note_body, source_body, embedding_rows = await asyncio.gather(
        note_task, source_task, embedding_task
    )
    notes = _index(note_body)
    sources = _index(source_body)
    chunks = _group_chunks(embedding_rows)
    items: list[BrainEmbeddingItem] = []
    for membership in page:
        if membership.kind == "note":
            items.append(_note_item(membership, notes.get(membership.id, {})))
        else:
            items.append(
                _source_item(
                    membership,
                    sources.get(membership.id, {}),
                    chunks.get(membership.id, []),
                )
            )
    return BrainEmbeddingsResponse(
        model=model_name,
        dim=_vector_dim(items),
        items=items,
        missing_notebooks=missing,
        next_cursor=next_cursor,
    )


async def read_chunk(chunk_id: str) -> BrainChunkText:
    text = chunk_id.strip()
    if text.startswith("note:"):
        return await _note_chunk(text)
    if text.startswith("source_embedding:"):
        return await _source_chunk(text)
    raise NotFoundError("Chunk not found")


def _fail(exc: Exception) -> NoReturn:
    logger.error(f"Error reading stored embeddings ({type(exc).__name__})")
    raise HTTPException(
        status_code=500, detail="Error reading stored embeddings"
    ) from exc


@router.get("/embeddings", response_model=BrainEmbeddingsResponse)
async def get_stored_embeddings(
    notebooks: Optional[str] = Query(
        None,
        description=(
            "Comma-separated notebook names. Omit for every notebook. "
            "Names that match nothing are returned in missing_notebooks."
        ),
    ),
    limit: int = Query(
        _DEFAULT_LIMIT,
        ge=1,
        le=_MAX_LIMIT,
        description="How many documents to return. A document in two notebooks counts twice.",
    ),
    offset: Optional[int] = Query(
        None,
        ge=0,
        description="Zero-based document index. Do not send this together with cursor.",
    ),
    cursor: Optional[str] = Query(
        None,
        description="Opaque next_cursor from the previous page.",
    ),
    since: Optional[str] = Query(
        None,
        description="Include documents whose updated time is at or after this ISO-8601 timestamp.",
    ),
) -> BrainEmbeddingsResponse:
    """Return stored chunk vectors for one page of documents, without their text."""
    try:
        return await list_stored_embeddings(
            notebooks, limit=limit, offset=offset, cursor=cursor, since=since
        )
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        _fail(exc)


@router.get("/chunks/{chunk_id:path}", response_model=BrainChunkText)
async def get_chunk_text(chunk_id: str) -> BrainChunkText:
    """Return the stored text of one note or source chunk."""
    try:
        return await read_chunk(chunk_id)
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        _fail(exc)


@router.get("/chunk/{chunk_id}", response_model=BrainChunkText)
async def get_graph_chunk_text(chunk_id: str) -> BrainChunkText:
    """Return one chunk's stored text. The id must be a note or source embedding."""
    if _CHUNK_ID.fullmatch(chunk_id) is None:
        raise NotFoundError("Chunk not found")
    try:
        return await read_chunk(chunk_id)
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        _fail(exc)
