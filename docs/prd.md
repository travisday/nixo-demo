# FDE Slackbot — Product Requirements Document

## Overview

A lightweight local tool that monitors a Slack workspace for customer messages relevant to a Forward-Deployed Engineer (FDE), classifies and groups them intelligently, and surfaces them in a real-time dashboard. The entire system runs on localhost.

---

## Goals

- Surface relevant customer messages (bugs, support questions, feature requests, general product questions) in near-real-time
- Filter out noise (casual messages like "thanks", "see you tomorrow")
- Group messages that relate to the same underlying issue, even across channels or threads
- Give the FDE full context on each message (channel, user, timestamp, thread)
- No polling — event-driven only

---

## Non-Goals

- Ticket management (no status, assignment, or resolution flows)
- Multi-FDE support
- Public Slack marketplace distribution
- Authentication / multi-user access to the dashboard

---

## Architecture

```
Slack Workspace
  └── Events API HTTP POST → /slack/events
        └── slack-bolt AsyncApp (signature-verified)
              └── FastAPI request handler
                    ├── Filter: drop FDE user ID, drop bot messages, dedup on (slack_ts, channel)
                    ├── AI pipeline (see docs/pipeline.md):
                    │     filter (relevance) → match (recency + semantic, one LLM judge) → create
                    ├── SQLite upsert (stores embedding vector alongside message row)
                    └── asyncio.Queue → SSE stream
                                          └── React dashboard
                                                ├── Grouped ticket list (left panel)
                                                └── Message thread w/ context (right panel)
```

### Key Design Decisions

- **Events API over Socket Mode** — stateless HTTP webhooks; no persistent WebSocket to manage, no reconnect bugs, no startup race conditions
- **SSE over WebSockets (frontend)** — data only flows server → client; SSE is simpler, natively supported in FastAPI 0.135+, and handles reconnection automatically
- **sqlite-vec for vector storage** — single file, zero extra services, cosine similarity search via a loadable SQLite extension; installed as a pip package (`sqlite-vec`)
- **text-embedding-3-small for embeddings** — cheap (~$0.00002/1K tokens), fast (~20ms), 1536-dimensional output; sufficient for semantic grouping at this scale
- **filter → match → create pipeline** — relevance LLM drops noise, then a single judge LLM call picks the best existing ticket (combining same-channel recency and semantic similarity) or returns null to create a new ticket; full spec in `docs/pipeline.md`
- **SQLite over Supabase** — zero setup, sufficient for local demo scale, async-friendly via aiosqlite

---

## Data Flow (Step by Step)

1. Customer sends a message in a Slack channel
2. Slack POSTs the event to `POST /slack/events`; `slack-bolt` verifies the request signature
3. `slack-bolt` receives the `message` event and calls the handler
4. Handler drops the message if `event.bot_id` is set or `event.user` matches `SLACK_FDE_USER_ID`
5. Handler checks if `(slack_ts, slack_channel)` already exists in DB → skip if duplicate
6. Handler invokes the AI pipeline (`backend/ai/pipeline.py`); see `docs/pipeline.md` for the full spec. The pipeline either returns a `dropped_reason` (handler stops) or returns `(group_key, new_group?, embedding)`.
7. Upsert/update the `tickets` row, then upsert into `messages` with the embedding
8. Push `{ "ticket": <full ticket with messages>, "is_new_ticket": bool }` to the in-memory `asyncio.Queue`
9. SSE endpoint yields the queue item to all connected frontend clients
10. React frontend receives the event, updates state, re-renders the relevant group

---

## Classification & Grouping

The implementation lives in `backend/ai/` and is documented end-to-end in **[`docs/pipeline.md`](./pipeline.md)** — flow diagram, prompts, configuration, and verification scenarios.

In short: a relevance LLM drops noise, then a single judge LLM call picks the best existing ticket (combining same-channel recency and semantic similarity in one prompt) or returns null to trigger new-ticket creation. The judge prompt describes the heuristic in general terms; no example phrases are baked in.

### Relevance

Relevant: bug reports, support questions, feature requests, general product questions, anything that brings new information or a decision.
Not relevant: pure social chatter, acknowledgements, follow-ups that add no new information.

Relevance is decided up front so noise can never pollute an existing ticket via similarity.

### Deduplication

A unique constraint on `(slack_ts, slack_channel)` prevents duplicate messages even if Slack re-delivers an event. The pipeline-level `asyncio.Lock` prevents duplicate *tickets* when two distinct messages on the same new issue arrive concurrently.

---

## Features

### Backend

- Receive Slack `message` events via Events API (`POST /slack/events`)
- Filter FDE messages and bot messages before classification
- Embed each message via `text-embedding-3-small` (1536-dim vector)
- AI pipeline: relevance filter → recency + semantic candidate gathering → single LLM judge → new-ticket creation (see `docs/pipeline.md`)
- Vector hits below `SIMILARITY_AMBIGUOUS_LOW` are dropped before the LLM judge sees them
- Persist messages and ticket groups in SQLite; store embedding vector alongside each message row
- Deduplicate on `(slack_ts, slack_channel)`
- Push new classified messages to SSE stream via asyncio queue
- REST endpoint to fetch all current tickets and their messages on load

### Frontend

- Subscribe to SSE stream on mount; receive live updates without polling
- Left panel: list of ticket groups sorted by most recent activity, showing group title, category badge, and message count
- Right panel: message thread for selected group, showing full message text, customer username, channel name, and timestamp
- Category badges: Bug / Feature Request / Support / General
- No duplicate groups rendered — matched by `group_key`
- Handles SSE reconnection automatically via native `EventSource` API

---

## Database Schema (SQLite)

```sql
CREATE TABLE tickets (
  group_key   TEXT PRIMARY KEY,
  title       TEXT NOT NULL,         -- LLM-generated one-line summary
  category    TEXT NOT NULL,         -- bug | feature_request | support_question | general_question
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

CREATE TABLE messages (
  id            TEXT PRIMARY KEY,    -- UUID
  group_key     TEXT NOT NULL REFERENCES tickets(group_key),
  slack_ts      TEXT NOT NULL,
  slack_channel TEXT NOT NULL,
  channel_name  TEXT,
  slack_user_id TEXT,
  user_name     TEXT,
  text          TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  UNIQUE(slack_ts, slack_channel)    -- deduplication constraint
);

-- sqlite-vec virtual table for cosine similarity search over message embeddings
-- vec0 is a virtual table provided by the sqlite-vec extension (loaded at startup)
CREATE VIRTUAL TABLE message_embeddings USING vec0(
  message_id TEXT PRIMARY KEY,       -- references messages.id
  embedding  FLOAT[1536]             -- text-embedding-3-small output dimension
);
```

The `message_embeddings` virtual table is managed by the sqlite-vec extension. On insert, the embedding is stored alongside a reference to the message row. Similarity queries use `vec_distance_cosine` and filter `messages.created_at` to the last 30 days to keep search space bounded.

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/tickets` | Returns all ticket groups with their messages (initial load) |
| GET | `/stream` | SSE stream — pushes new classified messages to frontend |
| GET | `/healthcheck` | Returns `{"status": "ok"}` |
| POST | `/slack/events` | Slack Events API webhook receiver |

---

## Environment Variables

```env
SLACK_BOT_TOKEN=xoxb-...              # Bot OAuth token
SLACK_SIGNING_SECRET=...              # Used by slack-bolt to verify Events API request signatures
SLACK_FDE_USER_ID=U...                # Slack user ID of the FDE — messages from this user are ignored
OPENAI_API_KEY=sk-...                 # OpenAI API key for embeddings and LLM calls
EMBEDDING_MODEL=text-embedding-3-small
LLM_MODEL=gpt-4o-mini                 # Model used for relevance, disambiguation, classification
DATABASE_PATH=./db.sqlite             # Path to SQLite file
SIMILARITY_AMBIGUOUS_LOW=0.55         # Vector-search hits below this score are dropped before the LLM judge
SIMILARITY_WINDOW_DAYS=30             # How far back to search for candidate message embeddings
RECENCY_WINDOW_SECONDS=300            # Same-channel recency window for candidate gathering
```

---

## Packages

### Backend (Python)

| Package | Version | Purpose |
|---------|---------|---------|
| `slack-bolt` | `>=1.28` | Slack event handling, Events API, signature verification |
| `slack-sdk` | bundled with bolt | AsyncWebClient |
| `aiohttp` | latest | Required by AsyncApp internals |
| `fastapi` | `>=0.135` | API server with native SSE (`EventSourceResponse`) |
| `uvicorn` | latest | ASGI server |
| `openai` | latest | LLM classification + disambiguation calls; `text-embedding-3-small` embeddings |
| `aiosqlite` | latest | Async SQLite driver |
| `sqlite-vec` | latest | SQLite extension for cosine similarity vector search (loaded via `sqlite3.connect` + `enable_load_extension`) |

### Frontend (Node / React)

| Package | Version | Purpose |
|---------|---------|---------|
| `react` | `>=18` | UI framework |
| `react-router` | `v7` | Routing |
| `shadcn/ui` | latest | Component library (cards, badges, scroll areas) |
| `tailwindcss` | `>=3` | Utility styling |

---

## Slack App Configuration

### Required OAuth Scopes (Bot Token)

- `channels:history` — read messages in public channels
- `groups:history` — read messages in private channels
- `im:history` — read direct messages (optional, for DM support)
- `channels:read` — get channel names
- `users:read` — get user display names

### Required Event Subscriptions

- `message.channels` — messages in public channels
- `message.groups` — messages in private channels

### Events API

Enable Event Subscriptions and set the Request URL to `https://<your-host>/slack/events`. Slack will send a `url_verification` challenge on save — bolt handles it automatically.

---

## File Structure

```
/
├── backend/
│   ├── main.py                       # FastAPI app, lifespan (DB init), /slack/events + SSE/REST endpoints
│   ├── integrations/slack_handler.py # slack-bolt event listener, filter logic, calls pipeline
│   ├── ai/
│   │   ├── pipeline.py               # process_message orchestrator + candidate gathering
│   │   ├── classifier.py             # relevance, judge_match, classify_new_group LLM calls
│   │   └── embedder.py               # text-embedding-3-small calls; returns float[1536]
│   ├── db/db.py                      # SQLite schema init, queries, upserts; sqlite-vec loading
│   └── models.py                     # Pydantic schemas for API responses and LLM output
├── frontend/
│   ├── src/
│   │   ├── routes/
│   │   │   └── dashboard.tsx
│   │   └── components/
│   │       ├── TicketList.tsx
│   │       ├── TicketCard.tsx
│   │       └── MessageThread.tsx
│   └── package.json
├── .env
└── README.md
```

---

## Performance Considerations

- **Events API** delivers events typically within 1–2 seconds of the message being sent
- **Embedding call** (~20ms) is the first async step; it runs before any DB or LLM work
- **Vector similarity search** (sqlite-vec, in-process) adds negligible latency; bounded by 30-day message window
- **LLM calls per message:** one for relevance, one for the match judge when candidates exist, one to classify a new ticket; bounded and predictable
- **asyncio.Queue** decouples the Slack handler from the SSE stream; the handler returns immediately and all inference happens async
- End-to-end target: message sent in Slack → visible in dashboard in **< 10 seconds**
- Similarity search window capped at 30 days to keep the sqlite-vec query set bounded

---

## Security Considerations

- Slack event authenticity is verified automatically by `slack-bolt` using `SLACK_SIGNING_SECRET`
- All unauthenticated POST requests to `/slack/events` are rejected by bolt's signature check
- No auth on the dashboard (single local user assumption per spec)
- API keys stored in `.env`, never committed to source control

---

## Out of Scope (for this build)

- Ticket status / resolution / assignment
- Multiple FDE users
- Separate vector database service (sqlite-vec runs in-process; no Pinecone/Qdrant/pgvector)
- Persistent SSE client recovery (on reconnect, `/tickets` REST call restores current state)
- Rate limiting or queue overflow handling