"""Populate the DB with demo tickets + messages if it is empty."""
import os
import sqlite3
import struct
import uuid
from datetime import datetime, timezone

import sqlite_vec
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
_openai = OpenAI()
_EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")


def _embed(text: str) -> bytes:
    resp = _openai.embeddings.create(input=text, model=_EMBEDDING_MODEL)
    floats = resp.data[0].embedding
    return struct.pack(f"{len(floats)}f", *floats)

DEMO_TICKETS = [
    (
        "demo-bug-001",
        "Login button broken on Safari",
        "bug",
        [
            ("U001", "alice", "Login page button does nothing on Safari 17 — I click and nothing happens."),
        ],
    ),
    (
        "demo-feat-001",
        "Add dark mode to dashboard",
        "feature_request",
        [
            ("U002", "bob", "Would love a dark mode option, my eyes are killing me on night shifts."),
            ("U003", "carol", "+1 to this, especially the graphs are really bright."),
        ],
    ),
    (
        "demo-support-001",
        "How do I export my data?",
        "support_question",
        [
            ("U004", "dave", "Is there a way to export all tickets to CSV? I need to share a report."),
        ],
    ),
    (
        "demo-question-001",
        "Difference between free and pro plans?",
        "general_question",
        [
            ("U005", "eve", "What exactly is included in pro vs free? The docs aren't super clear."),
        ],
    ),
]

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


def main():
    db_path = os.environ.get("DATABASE_PATH", "./db.sqlite")
    con = sqlite3.connect(db_path)
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.executescript(SCHEMA_SQL)

    existing = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    if existing:
        print(f"DB already has {existing} ticket(s), skipping seed.")
        con.close()
        return

    now = datetime.now(timezone.utc)
    fake_channel = "C0DEMO001"
    fake_channel_name = "support"
    msg_index = 0

    for group_key, title, category, msgs in DEMO_TICKETS:
        ts = now.isoformat()
        con.execute(
            "INSERT OR IGNORE INTO tickets (group_key, title, category, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (group_key, title, category, ts, ts),
        )
        for user_id, user_name, text in msgs:
            slack_ts = f"{int(now.timestamp()) + msg_index}.{msg_index:06d}"
            msg_id = str(uuid.uuid4())
            con.execute(
                """INSERT OR IGNORE INTO messages
                   (id, group_key, slack_ts, slack_channel, channel_name, slack_user_id, user_name, text, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (msg_id, group_key, slack_ts, fake_channel, fake_channel_name, user_id, user_name, text, ts),
            )
            print(f"  Embedding: {text[:60]!r}")
            embedding_blob = _embed(text)
            con.execute(
                "INSERT OR IGNORE INTO message_embeddings (message_id, embedding) VALUES (?, ?)",
                (msg_id, embedding_blob),
            )
            msg_index += 1

    con.commit()
    con.close()
    print(f"Seeded {len(DEMO_TICKETS)} demo tickets.")


if __name__ == "__main__":
    main()
