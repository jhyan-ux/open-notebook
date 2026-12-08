"""Read embeddings already stored in SurrealDB.

``GET /api/brain/embeddings`` lets an external service reuse note and source
vectors instead of recomputing them. It does not call an embedding model.

Membership follows ``Notebook.get_notes`` and ``Notebook.get_sources``:
notes are linked to notebooks by the ``artifact`` edge (``in`` is the note,
``out`` is the notebook) and sources by the ``reference`` edge. The edges are
read once for the whole selection, not once per document. A document that
sits in several of the selected notebooks is returned once per notebook.

Note content and source text are hashed and then dropped. They are not part
of the response.
"""

import asyncio
import hashlib
import math
import textwrap
from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from loguru import logger
from pydantic import BaseModel, Field

from open_notebook.ai.models import DefaultModels, Model
from open_notebook.database.repository import ensure_record_id, repo_query
from open_notebook.exceptions import DatabaseOperationError, OpenNotebookError

router = APIRouter(prefix="/brain")

_NOTEBOOKS = "SELECT id, name FROM notebook"

# Same edge direction as Notebook.get_notes / get_sources, batched over the
# selected notebooks. FETCH pulls the linked record; the notebook id stays
# on ``out`` so the name can be taken from the notebook list.
_NOTES = textwrap.dedent(
    """
    SELECT in AS note, out AS notebook_id
    FROM artifact
    WHERE out IN $notebook_ids
    FETCH note
    """
).strip()

_SOURCES = textwrap.dedent(
    """
    SELECT in AS source, out AS notebook_id
    FROM reference
    WHERE out IN $notebook_ids
    FETCH source
    """
).strip()

# Chunk text is intentionally not selected.
_EMBEDDINGS = textwrap.dedent(
    """
    SELECT source, embedding
    FROM source_embedding
    WHERE source IN $source_ids
    """
).strip()


class BrainEmbeddingItem(BaseModel):
    id: str
    kind: Literal["note", "source"]
    title: Optional[str] = None
    notebook_id: str
    notebook_name: str
    updated: Optional[str] = None
    content_hash: str
    chunk_count: int
    vector: Optional[list[float]] = None


class BrainEmbeddingsResponse(BaseModel):
    model: Optional[str] = Field(
        None, description="Name of the default embedding model, if one is set."
    )
    dim: int = Field(
        0, description="Length of the returned vectors, or 0 when none are stored."
    )
    items: list[BrainEmbeddingItem]
    missing_notebooks: list[str] = Field(
        default_factory=list,
        description="Requested notebook names that matched no notebook.",
    )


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


def _mean(vectors: list[list[float]]) -> tuple[Optional[list[float]], int]:
    """Element-wise arithmetic mean.

    Chunks whose length differs from the most common length for this source
    are left out of the mean and out of the count. Ties keep the length that
    appeared first. This is not the normalized mean used when generating a
    single embedding.
    """
    usable = [vector for vector in vectors if vector]
    if not usable:
        return None, 0
    dim = _modal_length(usable)
    if dim == 0:
        return None, 0
    chosen = [vector for vector in usable if len(vector) == dim]
    count = len(chosen)
    averaged = [
        math.fsum(vector[index] for vector in chosen) / count for index in range(dim)
    ]
    return averaged, count


def _vector_dim(items: list[BrainEmbeddingItem]) -> int:
    vectors = [item.vector for item in items if item.vector]
    if not vectors:
        return 0
    return _modal_length(vectors)


def _sort_key(item: BrainEmbeddingItem) -> tuple[str, str, str, str]:
    return (
        item.notebook_name.casefold(),
        item.kind,
        (item.title or "").casefold(),
        item.id,
    )


def _membership(row: dict[str, Any], document_key: str) -> tuple[dict[str, Any], str]:
    document = row.get(document_key)
    if not isinstance(document, dict):
        document = row
    notebook_id = _id_str(row.get("notebook_id"))
    if not notebook_id:
        notebook = row.get("notebook")
        if isinstance(notebook, dict):
            notebook_id = _id_str(notebook.get("id"))
        else:
            notebook_id = _id_str(notebook)
    return document, notebook_id


def _source_hash(document: dict[str, Any]) -> str:
    full_text = document.get("full_text")
    if isinstance(full_text, str) and full_text.strip():
        return _sha256(full_text)
    title = document.get("title")
    if isinstance(title, str):
        return _sha256(title)
    return _sha256("")


def _note_hash(document: dict[str, Any]) -> str:
    content = document.get("content")
    if isinstance(content, str):
        return _sha256(content)
    return _sha256("")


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


def _note_items(
    rows: list[dict[str, Any]], names: dict[str, str]
) -> list[BrainEmbeddingItem]:
    items: list[BrainEmbeddingItem] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        document, notebook_id = _membership(row, "note")
        note_id = _id_str(document.get("id"))
        if not note_id or notebook_id not in names:
            continue
        key = (note_id, notebook_id)
        if key in seen:
            continue
        seen.add(key)
        # ``content`` is hashed here and is not copied onto the item.
        vector = _as_vector(document.get("embedding"))
        items.append(
            BrainEmbeddingItem(
                id=note_id,
                kind="note",
                title=_optional_text(document.get("title")),
                notebook_id=notebook_id,
                notebook_name=names[notebook_id],
                updated=_timestamp(document.get("updated")),
                content_hash=_note_hash(document),
                chunk_count=1 if vector is not None else 0,
                vector=vector,
            )
        )
    return items


def _source_memberships(
    rows: list[dict[str, Any]], names: dict[str, str]
) -> tuple[list[dict[str, Any]], list[str]]:
    memberships: list[dict[str, Any]] = []
    source_ids: list[str] = []
    seen_pairs: set[tuple[str, str]] = set()
    seen_sources: set[str] = set()
    for row in rows:
        document, notebook_id = _membership(row, "source")
        source_id = _id_str(document.get("id"))
        if not source_id or notebook_id not in names:
            continue
        pair = (source_id, notebook_id)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        if source_id not in seen_sources:
            seen_sources.add(source_id)
            source_ids.append(source_id)
        memberships.append(
            {
                "id": source_id,
                "title": _optional_text(document.get("title")),
                "notebook_id": notebook_id,
                "notebook_name": names[notebook_id],
                "updated": _timestamp(document.get("updated")),
                "content_hash": _source_hash(document),
            }
        )
    return memberships, source_ids


async def _embeddings_by_source(
    source_ids: list[str],
) -> dict[str, list[list[float]]]:
    grouped: dict[str, list[list[float]]] = {source_id: [] for source_id in source_ids}
    if not source_ids:
        return grouped
    rows = await _query(
        _EMBEDDINGS,
        {"source_ids": [ensure_record_id(source_id) for source_id in source_ids]},
    )
    for row in rows:
        source_id = _id_str(row.get("source"))
        bucket = grouped.get(source_id)
        if bucket is None:
            continue
        vector = _as_vector(row.get("embedding"))
        if vector is not None:
            bucket.append(vector)
    return grouped


def _source_items(
    memberships: list[dict[str, Any]], vectors: dict[str, list[list[float]]]
) -> list[BrainEmbeddingItem]:
    items: list[BrainEmbeddingItem] = []
    for membership in memberships:
        vector, chunk_count = _mean(vectors.get(membership["id"], []))
        items.append(
            BrainEmbeddingItem(
                id=membership["id"],
                kind="source",
                title=membership["title"],
                notebook_id=membership["notebook_id"],
                notebook_name=membership["notebook_name"],
                updated=membership["updated"],
                content_hash=membership["content_hash"],
                chunk_count=chunk_count,
                vector=vector,
            )
        )
    return items


async def list_stored_embeddings(
    notebooks: Optional[str],
) -> BrainEmbeddingsResponse:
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
        )

    names = {item["id"]: item["name"] for item in selected}
    notebook_ids = [ensure_record_id(item["id"]) for item in selected]
    note_rows, source_rows = await asyncio.gather(
        _query(_NOTES, {"notebook_ids": notebook_ids}),
        _query(_SOURCES, {"notebook_ids": notebook_ids}),
    )
    memberships, source_ids = _source_memberships(source_rows, names)
    vectors = await _embeddings_by_source(source_ids)
    items = _note_items(note_rows, names) + _source_items(memberships, vectors)
    items.sort(key=_sort_key)
    return BrainEmbeddingsResponse(
        model=model_name,
        dim=_vector_dim(items),
        items=items,
        missing_notebooks=missing,
    )


@router.get("/embeddings", response_model=BrainEmbeddingsResponse)
async def get_stored_embeddings(
    notebooks: Optional[str] = Query(
        None,
        description=(
            "Comma-separated notebook names. Omit for every notebook. "
            "Names that match nothing are returned in missing_notebooks."
        ),
    ),
) -> BrainEmbeddingsResponse:
    """Return stored note and source embeddings without their text.

    A document in several of the selected notebooks appears once per notebook.
    """
    try:
        return await list_stored_embeddings(notebooks)
    except HTTPException:
        raise
    except OpenNotebookError:
        raise
    except Exception as exc:
        logger.error(f"Error reading stored embeddings ({type(exc).__name__})")
        raise HTTPException(
            status_code=500, detail="Error reading stored embeddings"
        ) from exc
