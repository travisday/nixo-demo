# AI Pipeline

How a Slack message becomes a ticket. Implementation lives in `backend/ai/`.

## Goal

Surface every customer message that has actionable signal, attach it to the right existing ticket when one exists, and create a new ticket only when nothing fits. The pipeline is **filter → match → create**, run under a single `asyncio.Lock` so concurrent messages can't race into duplicate tickets.

## Flow

```
message
  │
  ▼
[1] Relevance filter         ── LLM: does this carry actionable signal? ──► drop if no
  │
  ▼  (acquire asyncio.Lock)
[2] Embed                     ── text-embedding-3-small, 1536-dim
  │
  ▼
[3] Gather candidates         ── union of:
  │                              • tickets touched in SAME channel within RECENCY_WINDOW_SECONDS
  │                              • top-K vector-similar tickets in the last SIMILARITY_WINDOW_DAYS
  │                                (similarity ≥ SIMILARITY_AMBIGUOUS_LOW)
  │                              dedup by group_key; annotate each with same_channel,
  │                              seconds_since_update, similarity, recent_messages
  ▼
[4] Match (LLM judge)         ── one call: new message + all candidates
  │                              → returns {group_key | null}
  │
  ├── group_key returned ──► attach to that ticket
  │
  ▼
[5] Create new ticket         ── LLM: group_key + title + category
```

## Stages

### 1. Relevance filter — `classifier.check_relevance`

A single LLM call decides whether the message brings value (a problem, question, request, decision, or new information). If not, the pipeline returns `dropped_reason="not_relevant"` and the caller persists nothing.

The prompt describes the heuristic in general terms — "carries new information an engineer would need to read" vs. "pure social chatter, acknowledgements, or follow-ups that add no new information" — without listing example phrases. The model judges from the message itself.

This runs *before* embedding and matching so noise can never get attached to an existing ticket via similarity.

### 2. Embed — `embedder.embed`

`text-embedding-3-small` returns a 1536-dim vector. Stored alongside every persisted message in the `message_embeddings` virtual table (sqlite-vec).

### 3. Gather candidates — `pipeline._gather_candidates`

Two parallel queries against SQLite:

- `db.get_recent_tickets_in_channel(channel, RECENCY_WINDOW_SECONDS)` — tickets with at least one message in the same channel within the recency window (default 5 min).
- `db.vector_search(embedding, k=3, window_days=SIMILARITY_WINDOW_DAYS)` — top-K cosine-similar tickets in the last 30 days.

The two sets are merged and deduped by `group_key`. Each candidate is annotated with:

| field | meaning |
|---|---|
| `same_channel` | true if the ticket was surfaced by the recency query |
| `seconds_since_update` | how long ago this ticket was last touched |
| `similarity` | cosine similarity to the new message (0.0 if recency-only and not in vector top-K) |
| `recent_messages` | last 3 messages on the ticket (titles drift; recent text is the truth) |

Vector hits with similarity below `SIMILARITY_AMBIGUOUS_LOW` (0.55) are filtered out before reaching the LLM — they are noise.

### 4. Match (LLM judge) — `classifier.judge_match`

One LLM call takes the new message and all candidates, returns `{group_key | null}`. The system prompt tells the model:

1. A candidate sent very recently in the **same channel** is a strong signal of grouping **if topics align** — short follow-ups (vague pronouns, clarifications) often refer to the immediately preceding ticket.
2. Even within a short time window, **reject** when topic clearly differs. Two unrelated issues raised back-to-back in the same channel are still two tickets.
3. A candidate with **high semantic similarity** is a signal of the same underlying issue even when sent long ago or in a different channel.
4. If multiple candidates plausibly fit, pick the best — typically the most recent same-channel candidate when topics align, otherwise the most semantically similar.
5. If no candidate is a good fit, return null. Don't force a match.

No example phrases are in the prompt. Combining recency and semantic into one judgment also guards against the failure mode where a message is force-merged into a time-close ticket that's actually less relevant than a semantically closer ticket elsewhere.

If the model returns a `group_key` not in the candidate set, it's treated as no match (logged as a warning).

### 5. Create new ticket — `classifier.classify_new_group`

Final LLM call when no candidate matched. Returns `{category, group_key, title}` constrained via OpenAI structured outputs against the `NewGroupResult` Pydantic schema.

## Concurrency

The lock wraps **embed + gather + match + create** so two near-simultaneous messages on the same new topic can't both fall through to step 5 and create duplicate tickets. Relevance runs outside the lock — it doesn't read or write shared state.

## Configuration

| env var | default | meaning |
|---|---|---|
| `LLM_MODEL` | `gpt-4o-mini` | Model for relevance, judge, classify |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model |
| `RECENCY_WINDOW_SECONDS` | `300` | Same-channel recency window |
| `SIMILARITY_WINDOW_DAYS` | `30` | Vector search lookback |
| `SIMILARITY_AMBIGUOUS_LOW` | `0.55` | Below this similarity, candidate is dropped before the LLM judge |

## Files

| file | role |
|---|---|
| `backend/ai/pipeline.py` | `process_message` orchestrator + `_gather_candidates` |
| `backend/ai/classifier.py` | `check_relevance`, `judge_match`, `classify_new_group` |
| `backend/ai/embedder.py` | `embed` |
| `backend/db/db.py` | `get_recent_tickets_in_channel`, `vector_search`, `get_recent_messages_for_group` |
| `backend/integrations/slack_handler.py` | calls `pipeline.process_message`, persists the result |
| `backend/models.py` | `RelevanceResult`, `MatchResult`, `NewGroupResult`, `PipelineResult` |

## Verification scenarios

These are the behavioral tests in `backend/tests/test_pipeline.py`:

1. **"Thanks!" / "See you tomorrow"** → relevance filter drops it; nothing persists.
2. **"The login button doesn't work on mobile."** (no candidates) → new ticket.
3. **"Can you add export to CSV?"** then **"I don't see a button for it right now"** in the same channel within 5 min → judge matches the second to the first.
4. **"Can you add export to CSV?"** then **"The login button doesn't work on mobile."** in the same channel within 5 min → judge returns null (different topic) → second creates a new ticket.

Run: `cd backend && pytest tests/test_pipeline.py -v`
