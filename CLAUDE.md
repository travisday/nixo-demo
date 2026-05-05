# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Backend
```bash
cd backend
uv sync                                          # install dependencies
uv run uvicorn main:app --reload --port 8000     # dev server
uv run pytest -q                                 # all tests
uv run pytest tests/test_pipeline.py -q          # single test file
uv run pytest -k "test_name" -q                  # single test by name
```

### Frontend
```bash
cd frontend
npm install
npm run dev          # dev server at http://localhost:5173
npm run build
npm run typecheck    # react-router typegen + tsc
```

Override the API URL: `VITE_API_URL=http://other-host:8000 npm run dev`

## Architecture

A localhost tool for a single FDE (Field Design Engineer). Slack messages from customers flow through an AI classification pipeline and surface in a real-time React dashboard.

```
Slack Events API (POST /slack/events)
  └─ slack-bolt: HMAC signature verification
       └─ AI Pipeline (asyncio.Lock)
            ├─ Relevance filter  [LLM — outside lock]
            ├─ Embed             [text-embedding-3-small]
            ├─ Gather candidates [recency + semantic search]
            ├─ Match judge       [LLM — pick ticket or null]
            └─ Create new ticket [LLM — category + title + group_key]
                 └─ SQLite + sqlite-vec
                      └─ asyncio.Queue → SSE /stream
                           └─ React dashboard (useTickets hook)
```

### Key design decisions

- **SSE over WebSockets** — server-to-client only; native FastAPI support; `EventSource` auto-reconnects.
- **sqlite-vec** — cosine similarity inside SQLite; zero extra services.
- **asyncio.Lock scope** — only embed → create is protected. Relevance filter runs before the lock because it has no shared state. This prevents duplicate ticket creation under concurrent load without stalling independent messages.

### Database schema

- `tickets`: `group_key` (PK), `title`, `category`, `created_at`, `updated_at`
- `messages`: `id` UUID, `group_key` FK, `slack_ts`, `slack_channel`, `channel_name`, `slack_user_id`, `user_name`, `text`, `created_at`. Unique on `(slack_ts, slack_channel)`.
- `message_embeddings`: sqlite-vec virtual table — `message_id`, `embedding FLOAT[1536]`.

### API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/tickets` | All tickets with messages (initial load) |
| GET | `/stream` | SSE; yields `{"ticket": {...}, "is_new_ticket": bool}` |
| POST | `/slack/events` | Slack Events API webhook |
| GET | `/healthcheck` | `{"status": "ok"}` |

### Frontend state

`useTickets.ts` fetches `/tickets` on mount and subscribes to `/stream` via `EventSource`. On each SSE event it upserts the ticket and deduplicates messages on `(slack_ts, slack_channel)`. On SSE reconnect it re-fetches `/tickets` to restore full state. Tickets are always sorted by `updated_at` descending.

## Environment variables

Copy `backend/.env.example`. Required:

| Variable | Description |
|----------|-------------|
| `SLACK_BOT_TOKEN` | `xoxb-…` OAuth token |
| `SLACK_SIGNING_SECRET` | For HMAC request verification |
| `SLACK_FDE_USER_ID` | Messages from this user are ignored |
| `OPENAI_API_KEY` | Used for embeddings and LLM calls |

Notable optional: `LLM_MODEL` (default `gpt-4o-mini`), `RECENCY_WINDOW_SECONDS` (default `300`), `SIMILARITY_WINDOW_DAYS` (default `30`), `SIMILARITY_TOP_K` (default `5`).
