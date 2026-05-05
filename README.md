# FDE Slackbot

A localhost tool that watches a Slack workspace, classifies customer messages relevant to a Forward-Deployed Engineer (FDE), groups related messages across threads/channels, and surfaces them in a live React dashboard.

End-to-end: **Slack message → backend → dashboard in under 10 seconds**, no polling.

See [`docs/prd.md`](docs/prd.md) for the full design — architecture, grouping pipeline, schema, and trade-offs.

---

## Stack

- **Backend:** Python 3.11+, FastAPI, slack-bolt (Events API), aiosqlite, sqlite-vec, OpenAI (embeddings + classification)
- **Frontend:** React 19, React Router 7, Tailwind, shadcn/ui (Vite dev server)
- **Storage:** SQLite + sqlite-vec (single file, no extra services)
- **Realtime:** Slack → Events API HTTP POST → asyncio.Queue → SSE → `EventSource` in browser

---

## Prerequisites

- Python 3.11+ (the repo is set up with `uv` but `pip` works fine)
- Node 20+ and npm
- A Slack workspace where you can install a custom app (no marketplace listing needed)
- An OpenAI API key

---

## Slack app setup

Create a Slack app at <https://api.slack.com/apps> → **From scratch** → pick your workspace.

### 1. OAuth scopes (Bot Token)

**Features → OAuth & Permissions → Bot Token Scopes**, add:

- `channels:history` — read messages in public channels
- `groups:history` — read messages in private channels
- `channels:read` — resolve channel names
- `users:read` — resolve user display names
- `im:history` *(optional, for DM support)*

### 2. Event subscriptions

**Features → Event Subscriptions → Enable**. Set the **Request URL** to `https://<your-host>/slack/events` (use `ngrok http 8000` for local dev). Slack will verify the URL — bolt handles the challenge automatically.

Under **Subscribe to bot events**, add:

- `message.channels`
- `message.groups`

### 3. Install the app

**Settings → Install App → Install to workspace**. Copy the **Bot User OAuth Token** (`xoxb-…`) into `SLACK_BOT_TOKEN`.

### 5. Invite the bot to the customer channel(s)

In Slack: `/invite @your-bot-name` in any channel where you want it listening.

### 6. Find your FDE user ID

Click your own profile in Slack → **More** → **Copy member ID**. It looks like `U0XXXXXXX`. Set `SLACK_FDE_USER_ID` to this — your own messages will be ignored so the bot only classifies customer chatter.

---

## Configure environment

```bash
cp backend/.env.example backend/.env
# then edit backend/.env and fill in the secrets:
#   SLACK_FDE_USER_ID, SLACK_SIGNING_SECRET, SLACK_BOT_TOKEN, OPENAI_API_KEY
```

All other variables have sensible defaults; tune the similarity thresholds if grouping feels too aggressive or too fragmented.

---

## Run it

### Backend

```bash
cd backend
uv sync
uv run uvicorn main:app --reload --port 8000
```

Quick health check:
```bash
curl http://localhost:8000/healthcheck
# {"status":"ok"}
```

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the URL Vite prints (default <http://localhost:5173>). The dashboard will fetch existing tickets, then subscribe to `/stream` for live updates.

If your backend isn't on `localhost:8000`, set `VITE_API_URL=http://your-host:port` before `npm run dev`.

---

## Seeding demo data

To pre-populate the dashboard with example tickets (useful before Slack is wired up):

```bash
cd backend
uv run python seed_demo.py
```

This inserts 4 demo tickets (bug, feature request, support question, general question) with sample messages and embeddings into the local SQLite DB. If the DB already has tickets the script exits without making changes.

---

## Triggering the demo

From a non-FDE account in any channel where the bot is a member:

| Message | Expected |
|---|---|
| "The login button doesn't work on mobile." | New ticket appears, category **bug** |
| "Can you add export to CSV?" | New ticket, category **feature_request** |
| "I don't see a button for it right now" *(in the same thread, or shortly after)* | Merged into the CSV ticket |
| "Thanks!" / "see you tomorrow" | Filtered out, nothing shown |

Messages should appear in the dashboard within a few seconds.

---

## Tests

```bash
cd backend
uv run pytest -q
```

38 tests cover the bus, AI pipeline (relevance filter, recency + semantic candidate gathering, LLM judge, new-ticket creation), DB upsert/dedup/vector search/recency queries, and Slack message filtering.

---

## API endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/tickets` | All tickets with their messages (initial load) |
| `GET` | `/stream` | SSE stream — pushes `{ ticket, is_new_ticket }` per processed message |
| `GET` | `/healthcheck` | Returns `{"status":"ok"}` |
| `POST` | `/slack/events` | Slack Events API webhook receiver |

---

## Project layout

```
backend/
  main.py                    FastAPI app, lifespan (DB init), /slack/events + SSE endpoint
  bus.py                     in-memory pub/sub (asyncio.Queue per subscriber)
  models.py                  Pydantic schemas (API + LLM structured outputs)
  ai/
    pipeline.py              filter → match → create orchestrator (see docs/pipeline.md)
    classifier.py            OpenAI calls: relevance, judge_match, classify_new_group
    embedder.py              text-embedding-3-small wrapper
  db/db.py                   SQLite + sqlite-vec schema, queries, upserts
  integrations/
    slack_handler.py         slack-bolt event listener, filters, pipeline orchestration
  tests/                     pytest suite

frontend/
  app/
    routes/dashboard.tsx     left ticket list + right message thread
    hooks/useTickets.ts      SSE subscription, dedup-on-merge, sort by recency
    components/              TicketList, TicketCard, MessageThread, CategoryBadge
    lib/api.ts, lib/types.ts REST helpers + shared types

docs/prd.md                  product design doc
docs/pipeline.md             AI pipeline spec (flow, prompts, config, scenarios)
```
