# API Reference

Everything the UI does goes through the REST API, so anything you can do in the app you can also script.

**The live OpenAPI schema is the reference.** The running API serves it, generated from the code, so it is always current:

- Swagger UI: `http://localhost:5055/docs` (try requests in the browser)
- ReDoc: `http://localhost:5055/redoc`
- Raw schema: `http://localhost:5055/openapi.json` (for client generators)

This page covers what the schema doesn't tell you: the prefix, auth, async jobs, streaming and errors. It deliberately doesn't list every endpoint.

## Base URL and prefix

All application endpoints are under **`/api`** (every router is mounted with `prefix="/api"` in `api/main.py`). The API listens on port 5055.

- Direct: `http://localhost:5055/api/notebooks`
- Through the frontend: the Next.js server proxies `/api/*` to the API, so `http://localhost:3000/api/notebooks` (or port 8502 in the Docker image) works too.

Outside `/api`: `GET /health` returns `{"status": "healthy"}`, and `GET /` returns a short status message.

## Authentication

If `OPEN_NOTEBOOK_PASSWORD` (or `OPEN_NOTEBOOK_PASSWORD_FILE`) is set, every request needs:

```
Authorization: Bearer <password>
```

```bash
curl http://localhost:5055/api/notebooks -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD"
```

- If no password is set, auth is disabled and all requests pass.
- These paths never need auth: `/`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/api/auth/status`, `/api/config`. `OPTIONS` (CORS preflight) requests also pass.
- A missing, malformed or wrong header returns `401`.
- Non-ASCII passwords are supported; send them UTF-8 encoded.

This is a single shared password (`api/auth.py`), not user accounts. See [security.md](security.md).

## Resource map

Use `/docs` for request and response shapes. This map shows where things are:

| Area | Paths |
|---|---|
| Notebooks | `/api/notebooks`, `/api/notebooks/{id}/sources/{source_id}` (link/unlink), `/api/recently-viewed` |
| Sources | `/api/sources` (multipart create with optional file upload), `/api/sources/json`, `/api/sources/{id}/status`, `/api/sources/{id}/retry`, `/api/sources/{id}/insights`, `/api/sources/{id}/download` |
| Notes, insights | `/api/notes`, `/api/insights/{id}`, `/api/insights/{id}/save-as-note` |
| Chat | `/api/chat/sessions`, `/api/chat/execute`, `/api/chat/execute/stream`, `/api/chat/context`; source chat under `/api/sources/{id}/chat/sessions` |
| Search and Ask | `/api/search`, `/api/search/ask` (streaming), `/api/search/ask/simple` |
| Transformations | `/api/transformations`, `/api/transformations/execute`, `/api/transformations/default-prompt` |
| Models and providers | `/api/models`, `/api/models/defaults`, `/api/models/sync`, `/api/models/auto-assign`, `/api/providers` |
| Credentials | `/api/credentials`, `/api/credentials/{id}/test`, `/api/credentials/{id}/discover`, `/api/credentials/{id}/register-models`, `/api/credentials/migrate-*` |
| Podcasts | `/api/podcasts/generate`, `/api/podcasts/episodes`, `/api/episode-profiles`, `/api/speaker-profiles` |
| Background jobs | `/api/commands/jobs`, `/api/commands/jobs/{job_id}` |
| Embeddings | `/api/embed`, `/api/embeddings/rebuild`, `/api/brain/embeddings`, `/api/brain/chunks/{chunk_id}` (stored chunk vectors; see below) |
| Settings and config | `/api/settings`, `/api/config`, `/api/capabilities`, `/api/languages`, `/api/auth/status` |

## Stored embeddings

`GET /api/brain/embeddings` returns the chunk vectors already stored in the database, so another service can reuse them instead of computing them again. It does not call an embedding model and it does not average a source's chunks. Auth is the same password Bearer token as every other `/api` route. There is no separate secret.

`notebooks` is an optional comma-separated list of notebook **names**. Omit it, or send it blank, to include every notebook. Each name is trimmed, then matched exactly (case-sensitive) to the stored name. A name that matches nothing is listed in `missing_notebooks` and does not fail the request. A repeated name is listed once. An empty notebook is not missing. `missing_notebooks` describes the whole request, not the current page.

A note or source that belongs to several of the selected notebooks is returned **once per notebook**. The id, hash, and chunks stay the same; `notebook_id` and `notebook_name` change. Items are ordered by notebook name, then kind (`note`, then `source`), then title, then id.

`limit` is how many of those rows to return (default 50, maximum 200). A document in two notebooks counts as two. `offset` is a zero-based index into that ordered list. `cursor` is the opaque `next_cursor` from the previous page. Send `cursor` or `offset`, not both. `next_cursor` is `null` on the last page. `since` keeps documents whose `updated` time is at or after that ISO-8601 timestamp (a value without a timezone is UTC). A document with no `updated` time is left out when `since` is set. `dim` is the vector length on this page, or `0` when this page has no vectors.

```json
{
  "model": "nomic-embed-text",
  "dim": 1024,
  "items": [
    {
      "id": "source:abc",
      "kind": "source",
      "title": "Paper",
      "notebook_id": "notebook:research",
      "notebook_name": "Research",
      "updated": "2026-12-08T04:00:00+00:00",
      "content_hash": "sha256 hex of the text",
      "chunks": [
        {
          "chunk_id": "source_embedding:c1",
          "order": 0,
          "char_start": 0,
          "char_end": 1200,
          "vector": [0.01, -0.02]
        }
      ]
    }
  ],
  "missing_notebooks": [],
  "next_cursor": null
}
```

The `vector` arrays above are shortened. A real vector is `dim` floats.

- A note with `note.embedding` has one chunk. `chunk_id` is the note id (`note:abc`) and `order` is `0`. `char_start` is where the body begins after a leading YAML front matter block (`0` when there is no such block) and `char_end` is the end of that body, counted in Unicode code points inside the stored content. `GET /api/brain/chunks/{note id}` returns the body only. The note's `content_hash` is still the hash of the full stored content, front matter included. Without an embedding, `chunks` is `[]`.
- A source chunk's `chunk_id` is the `source_embedding` record id and `order` is the stored `source_embedding.order`. The stored vector is returned unchanged. A source with no chunk vectors has `chunks: []`.
- `char_start` and `char_end` are not stored on `source_embedding`. They are filled in when each chunk's stored text is an exact substring of the source `full_text`, searching forward from the previous chunk's end. If that text cannot be found, both are `null`.
- `content_hash` is the hex SHA-256 of the note's content (UTF-8). For a source it is the hash of `full_text` when that text is non-empty after trimming, otherwise the hash of the title. The embeddings response does not include note text, source text, or chunk text.
- Only notes linked by an `artifact` edge and sources linked by a `reference` edge are included.

`GET /api/brain/chunks/{chunk_id}` returns one passage: `{chunk_id, parent_id, order, char_start, char_end, text}`. For a note, `parent_id` is the note id and `text` is the body after a leading YAML front matter block. For a source chunk, `parent_id` is the source id and `text` is the stored chunk. A missing id is `404`. The offsets match the list endpoint.

Notes saved before that rule still have a vector of the whole content, front matter included. Rebuild note embeddings with the existing endpoint (same password as every other `/api` route). The worker must be running; the returned command id means the jobs were queued.

```bash
curl -X POST http://localhost:5055/api/embeddings/rebuild \
  -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"mode":"all","include_sources":false,"include_notes":true,"include_insights":false}'
```

The command to run that from inside the container is in [FORK.md](../../FORK.md).

Chunk vectors are loaded only for the documents on the current page.

## Async operations

Source processing, embedding and podcast generation run on the background worker (see [architecture.md](architecture.md#background-jobs)). The endpoint that starts them returns right away with a record and/or a job id:

- Creating a source with `async_processing=true` (the UI does this) saves it, submits a `process_source` job and returns at once; poll `GET /api/sources/{id}/status` until it is `completed` or `failed`. Without it (the default), the request waits until processing finishes.
- `POST /api/podcasts/generate` returns a job id; poll `GET /api/podcasts/jobs/{job_id}` or list `GET /api/podcasts/episodes`.
- Any job: `GET /api/commands/jobs/{job_id}`.

If the worker isn't running, jobs stay queued.

## Notebook chat

A notebook chat turn takes two calls. The `context` that `/api/chat/execute` expects is the **output** of `/api/chat/context`, not the `context_config` sent to it. The web UI makes the same two calls (`frontend/src/lib/hooks/use-notebook-chat.ts`).

1. `POST /api/chat/context` with a `context_config` that maps each source and note id to `"insights"`, `"full content"` or `"not in"` (notes accept `"full content"` or `"not in"`; a note set to `"insights"` is left out). It returns `{"context": {"sources": [...], "notes": [...]}, "token_count": ..., "char_count": ...}`, where each item carries its id, title and the content selected for it.
2. `POST /api/chat/execute` with that returned `context` object as `context`.

```bash
CONTEXT=$(curl -s http://localhost:5055/api/chat/context \
  -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"notebook_id": "notebook:...", "context_config": {"sources": {"source:...": "full content"}, "notes": {}}}' \
  | jq '.context')

curl http://localhost:5055/api/chat/execute \
  -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD" \
  -H "Content-Type: application/json" \
  -d "$(jq -n --argjson context "$CONTEXT" '{session_id: "chat_session:...", message: "Summarize this source", context: $context}')"
```

Sending the `context_config` itself to `/api/chat/execute` is accepted, but the model then sees only ids and status strings such as `"full content"`, not the source text. Create the session first with `POST /api/chat/sessions`.

To stream the answer instead of waiting for it, post the same body to `POST /api/chat/execute/stream` and read the events described under [Streaming](#streaming). It runs the same graph and checkpoints the same way: a completed turn leaves the same history as a buffered one. A turn that ends early differs: a stopped or timed-out turn keeps its partial answer, and keeps the question even if nothing had been produced yet; a failed turn keeps whatever streamed before the error and otherwise rolls the question back, like a failed buffered turn.

## Streaming

`POST /api/search/ask`, `POST /api/chat/execute/stream` and the source-chat message endpoint return Server-Sent Events (`text/event-stream`). Each event is a `data: {json}` line with a `type` field. For Ask, the types are `strategy`, `answer`, `final_answer`, `complete` and `error`. For a streamed notebook-chat turn they are `user_message`, `token`, `complete` and `error`:

- `user_message` echoes the question once it has been checkpointed. A client can treat it as the acknowledgement: a turn stopped before this event was never stored, and the question belongs back in the composer.
- `token` carries a piece of the answer. `thinking` markup is filtered out of these events.
- `complete` carries the cleaned, final answer, after it has been checkpointed.
- `error` ends the turn with a message. A partial answer streamed before it is kept when the settlement is written; if that write fails the error says so. Endpoint-authored errors also carry a `code` (`timeout`, `timeout_partial_kept`, `timeout_partial_lost`, `empty_reply`), and the extra sentence a `suffix_code` (`partial_lost`), for clients that translate their own text.

Cancelling the request (closing the connection) stops generation on the server and keeps the partial answer; a turn stopped before the first token keeps the question instead, unanswered. A turn is also capped at 15 minutes.

```bash
curl -N http://localhost:5055/api/search/ask \
  -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the main findings?", "strategy_model": "model:...", "answer_model": "model:...", "final_answer_model": "model:..."}'
```

Check `/docs` for the exact request fields.

## Errors

Errors return JSON with a `detail` message. Domain errors map to status codes in `api/main.py`:

| Status | Meaning (exception) |
|---|---|
| 400 | Invalid input (`InvalidInputError`) |
| 401 | Missing or wrong password, or a provider rejected the API key (`AuthenticationError`) |
| 404 | Record not found (`NotFoundError`) |
| 413 | Request body over `OPEN_NOTEBOOK_MAX_UPLOAD_SIZE_MB` (default 100) |
| 415 | Unsupported file type (`UnsupportedTypeException`) |
| 422 | Request validation failed, or a model or provider isn't configured (`ConfigurationError`) |
| 429 | Provider rate limit (`RateLimitError`) |
| 502 | Provider unreachable or failed (`NetworkError`, `ExternalServiceError`) |
| 500 | Anything else, including database failures (`DatabaseOperationError`; see [ADR-013](decisions/ADR-013-objectmodel-get-error-contract.md)) |

## Credential encryption migration

After upgrading to 1.15 or later, existing stored API keys can be rewritten into the new encryption format with one call (there is no UI button):

```bash
curl -X POST http://localhost:5055/api/credentials/migrate-encryption \
  -H "Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD"
```

It is idempotent and only rewrites a key it can decrypt. **Back up the database first:** versions before 1.15 can't read the new format. Details: [credentials.md](credentials.md#migration-paths) and [ADR-009](decisions/ADR-009-pbkdf2-credential-encryption.md).
