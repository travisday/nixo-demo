import logging
import struct
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

import aiosqlite
import sqlite_vec

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tickets (
    group_key   TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    category    TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id            TEXT PRIMARY KEY,
    group_key     TEXT NOT NULL REFERENCES tickets(group_key),
    slack_ts      TEXT NOT NULL,
    slack_channel TEXT NOT NULL,
    channel_name  TEXT,
    slack_user_id TEXT,
    user_name     TEXT,
    text          TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    UNIQUE(slack_ts, slack_channel)
);

CREATE VIRTUAL TABLE IF NOT EXISTS message_embeddings USING vec0(
    message_id TEXT PRIMARY KEY,
    embedding  FLOAT[1536]
);
"""

_db: Optional[aiosqlite.Connection] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_blob(embedding: list[float]) -> bytes:
    return struct.pack(f"{len(embedding)}f", *embedding)


async def init_db(path: str) -> aiosqlite.Connection:
    global _db
    logger.info("Initializing database", extra={"path": path})
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    # Load sqlite-vec in aiosqlite's background thread (where the connection was created)
    # to satisfy sqlite3's same-thread check.
    def _load_vec(conn):
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)

    await db._execute(_load_vec, db._connection)
    await db.executescript(SCHEMA_SQL)
    await db.commit()
    _db = db
    logger.info("Database ready", extra={"path": path})
    return db


async def close_db() -> None:
    global _db
    if _db:
        logger.info("Closing database")
        await _db.close()
        _db = None


def _get() -> aiosqlite.Connection:
    assert _db is not None, "DB not initialized — call init_db first"
    return _db


async def message_exists(slack_ts: str, slack_channel: str) -> bool:
    async with _get().execute(
        "SELECT 1 FROM messages WHERE slack_ts=? AND slack_channel=?",
        (slack_ts, slack_channel),
    ) as cur:
        return await cur.fetchone() is not None


async def get_recent_tickets_in_channel(
    slack_channel: str, since_seconds: int
) -> list[dict]:
    """Tickets that have at least one message in `slack_channel` whose
    created_at falls within the last `since_seconds`. Returns the ticket row
    plus the most recent message timestamp in that channel as `updated_at`."""
    cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=since_seconds)
    ).isoformat()
    query = """
        SELECT t.group_key, t.title, t.category, MAX(m.created_at) AS updated_at
        FROM tickets t
        JOIN messages m ON m.group_key = t.group_key
        WHERE m.slack_channel = ? AND m.created_at >= ?
        GROUP BY t.group_key
        ORDER BY updated_at DESC
    """
    async with _get().execute(query, (slack_channel, cutoff)) as cur:
        return [dict(r) for r in await cur.fetchall()]


async def upsert_ticket(group_key: str, title: str, category: str) -> None:
    now = _now()
    await _get().execute(
        """INSERT INTO tickets (group_key, title, category, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(group_key) DO UPDATE SET updated_at = excluded.updated_at""",
        (group_key, title, category, now, now),
    )
    await _get().commit()


async def touch_ticket(group_key: str) -> None:
    await _get().execute(
        "UPDATE tickets SET updated_at=? WHERE group_key=?",
        (_now(), group_key),
    )
    await _get().commit()


async def upsert_message(
    group_key: str,
    slack_ts: str,
    slack_channel: str,
    channel_name: Optional[str],
    slack_user_id: Optional[str],
    user_name: Optional[str],
    text: str,
    embedding: list[float],
) -> str:
    logger.debug("Upserting message", extra={"group_key": group_key, "slack_ts": slack_ts, "slack_channel": slack_channel})
    db = _get()
    msg_id = str(uuid.uuid4())
    now = _now()
    await db.execute(
        """INSERT OR IGNORE INTO messages
           (id, group_key, slack_ts, slack_channel, channel_name,
            slack_user_id, user_name, text, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (msg_id, group_key, slack_ts, slack_channel, channel_name,
         slack_user_id, user_name, text, now),
    )
    # Retrieve the actual id (INSERT OR IGNORE means we may not have inserted)
    async with db.execute(
        "SELECT id FROM messages WHERE slack_ts=? AND slack_channel=?",
        (slack_ts, slack_channel),
    ) as cur:
        row = await cur.fetchone()
        actual_id = row["id"] if row else msg_id

    # vec0 virtual tables don't honor INSERT OR IGNORE, so guard with an existence check
    async with db.execute(
        "SELECT 1 FROM message_embeddings WHERE message_id = ?", (actual_id,)
    ) as cur:
        if not await cur.fetchone():
            await db.execute(
                "INSERT INTO message_embeddings (message_id, embedding) VALUES (?, ?)",
                (actual_id, _to_blob(embedding)),
            )
    await db.commit()
    return actual_id


async def vector_search(
    embedding: list[float], k: int = 3, window_days: int = 30
) -> list[dict]:
    logger.debug("Vector search", extra={"k": k, "window_days": window_days})
    cutoff = (datetime.now(timezone.utc) - timedelta(days=window_days)).isoformat()
    query = """
        SELECT
            m.group_key,
            t.title,
            t.updated_at,
            m.text,
            m.created_at,
            vec_distance_cosine(me.embedding, ?) AS distance
        FROM message_embeddings me
        JOIN messages m ON m.id = me.message_id
        JOIN tickets t ON t.group_key = m.group_key
        WHERE m.created_at >= ?
        ORDER BY distance ASC
        LIMIT ?
    """
    rows = []
    async with _get().execute(query, (_to_blob(embedding), cutoff, k)) as cur:
        async for row in cur:
            rows.append({
                "group_key": row["group_key"],
                "title": row["title"],
                "updated_at": row["updated_at"],
                "text": row["text"],
                "created_at": row["created_at"],
                "score": 1.0 - float(row["distance"]),
            })
    logger.debug("Vector search complete", extra={"result_count": len(rows)})
    return rows


async def get_recent_messages_for_group(group_key: str, limit: int = 3) -> list[str]:
    async with _get().execute(
        "SELECT text FROM messages WHERE group_key=? ORDER BY created_at DESC LIMIT ?",
        (group_key, limit),
    ) as cur:
        rows = await cur.fetchall()
    return [r["text"] for r in rows]


async def get_all_tickets_with_messages() -> list[dict]:
    logger.debug("Fetching all tickets with messages")
    db = _get()
    async with db.execute("SELECT * FROM tickets ORDER BY updated_at DESC") as cur:
        tickets = [dict(r) for r in await cur.fetchall()]

    for ticket in tickets:
        async with db.execute(
            "SELECT * FROM messages WHERE group_key=? ORDER BY created_at ASC",
            (ticket["group_key"],),
        ) as cur:
            ticket["messages"] = [dict(r) for r in await cur.fetchall()]

    logger.debug("Tickets fetched", extra={"ticket_count": len(tickets)})
    return tickets
