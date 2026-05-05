import asyncio
import logging
import os
from datetime import datetime, timezone

from ai import classifier, embedder
import db
from models import PipelineResult

logger = logging.getLogger(__name__)

_lock = asyncio.Lock()


def _recency_window_seconds() -> int:
    return int(os.environ.get("RECENCY_WINDOW_SECONDS", 300))


def _similarity_window_days() -> int:
    return int(os.environ.get("SIMILARITY_WINDOW_DAYS", 30))


def _similarity_top_k() -> int:
    return int(os.environ.get("SIMILARITY_TOP_K", 5))


async def _gather_candidates(
    embedding: list[float],
    slack_channel: str,
) -> list[dict]:
    """
    Returns up to ~5 candidate tickets, each annotated with recency + similarity
    signals, deduped by group_key. The LLM judge consumes this list.
    """
    recency_seconds = _recency_window_seconds()
    window_days = _similarity_window_days()

    recency_rows = await db.get_recent_tickets_in_channel(slack_channel, recency_seconds)
    semantic_rows = await db.vector_search(embedding, k=_similarity_top_k(), window_days=window_days)
    logger.debug(
        "semantic search results",
        extra={
            "results": [
                {"group_key": r["group_key"], "score": round(r["score"], 3)}
                for r in semantic_rows
            ],
        },
    )

    semantic_by_key = {r["group_key"]: r for r in semantic_rows}
    recency_keys = {r["group_key"] for r in recency_rows}

    now = datetime.now(timezone.utc)
    merged: dict[str, dict] = {}

    for r in recency_rows:
        sem = semantic_by_key.get(r["group_key"])
        merged[r["group_key"]] = {
            "group_key": r["group_key"],
            "title": r["title"],
            "updated_at": r["updated_at"],
            "similarity": sem["score"] if sem else 0.0,
            "same_channel": True,
        }

    for r in semantic_rows:
        if r["group_key"] in merged:
            continue
        merged[r["group_key"]] = {
            "group_key": r["group_key"],
            "title": r["title"],
            "updated_at": r["updated_at"],
            "similarity": r["score"],
            "same_channel": r["group_key"] in recency_keys,
        }

    candidates = list(merged.values())
    for c in candidates:
        updated = datetime.fromisoformat(c["updated_at"])
        c["seconds_since_update"] = int((now - updated).total_seconds())
        c["recent_messages"] = await db.get_recent_messages_for_group(c["group_key"])

    candidates.sort(key=lambda c: (not c["same_channel"], c["seconds_since_update"], -c["similarity"]))
    return candidates


async def process_message(
    text: str,
    slack_channel: str,
    ts: str,
    thread_ts: str | None = None,
) -> PipelineResult:
    """
    Filter → match → create.

    1. Drop the message if the relevance LLM judges it has no actionable signal.
    2. Embed.
    3. Gather candidates (recency in same channel + top-K semantic).
    4. Ask the LLM to pick a candidate or return null.
    5. If null, create a new ticket via LLM.

    Returns a PipelineResult. When dropped_reason is set, the caller should not
    persist anything.
    """
    logger.debug("pipeline entry", extra={"ts": ts, "channel": slack_channel, "thread_ts": thread_ts})

    relevance = await classifier.check_relevance(text)
    logger.info("relevance", extra={"ts": ts, "channel": slack_channel, "relevant": relevance.relevant, "text_preview": text[:80]})
    if not relevance.relevant:
        return PipelineResult(group_key=None, new_group=None, embedding=None, dropped_reason="not_relevant")

    async with _lock:
        embedding = await embedder.embed(text)
        candidates = await _gather_candidates(embedding, slack_channel)
        logger.debug(
            "candidates gathered",
            extra={
                "ts": ts,
                "count": len(candidates),
                "keys": [c["group_key"] for c in candidates],
                "scores": {c["group_key"]: round(c["similarity"], 3) for c in candidates},
            },
        )

        if candidates:
            match = await classifier.judge_match(text, candidates)
            if match.group_key:
                logger.info(
                    "match",
                    extra={"ts": ts, "channel": slack_channel, "group_key": match.group_key},
                )
                return PipelineResult(group_key=match.group_key, new_group=None, embedding=embedding)

        new_group = await classifier.classify_new_group(text)
        logger.info(
            "new ticket",
            extra={"ts": ts, "channel": slack_channel, "group_key": new_group.group_key, "category": new_group.category},
        )
        return PipelineResult(group_key=new_group.group_key, new_group=new_group, embedding=embedding)
