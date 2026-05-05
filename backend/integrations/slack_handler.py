import logging
import os
import re
from typing import Optional

from slack_bolt.async_app import AsyncApp

import bus
from ai import pipeline
import db

logger = logging.getLogger(__name__)

slack_app = AsyncApp(
    token=os.environ["SLACK_BOT_TOKEN"],
    signing_secret=os.environ["SLACK_SIGNING_SECRET"],
)

_channel_cache: dict[str, str] = {}
_user_cache: dict[str, str] = {}


async def _resolve_channel_name(client, channel_id: str) -> Optional[str]:
    if channel_id in _channel_cache:
        return _channel_cache[channel_id]
    try:
        resp = await client.conversations_info(channel=channel_id)
        name = resp["channel"].get("name") or channel_id
        _channel_cache[channel_id] = name
        logger.debug("Resolved channel name", extra={"channel_id": channel_id, "channel_name": name})
        return name
    except Exception:
        return None


async def _resolve_user_name(client, user_id: str) -> Optional[str]:
    if user_id in _user_cache:
        return _user_cache[user_id]
    try:
        resp = await client.users_info(user=user_id)
        profile = resp["user"]["profile"]
        name = profile.get("display_name") or profile.get("real_name") or user_id
        _user_cache[user_id] = name
        logger.debug("Resolved user name", extra={"user_id": user_id, "user_name": name})
        return name
    except Exception:
        return None


@slack_app.event("message")
async def handle_message(event, client, **_):
    try:
        slack_ts: str = event.get("ts", "")
        slack_channel: str = event.get("channel", "")
        user: Optional[str] = event.get("user")
        thread_ts: Optional[str] = event.get("thread_ts")

        logger.info(
            "Message received",
            extra={"slack_ts": slack_ts, "channel": slack_channel, "user": user, "thread_ts": thread_ts},
        )

        if event.get("bot_id") or user == os.environ.get("SLACK_FDE_USER_ID"):
            logger.info(
                "Skipped bot/FDE message",
                extra={"slack_ts": slack_ts, "channel": slack_channel, "user": user},
            )
            return

        text: str = (event.get("text") or "").strip()

        if not text:
            logger.info("Skipped empty text", extra={"slack_ts": slack_ts, "channel": slack_channel})
            return

        if await db.message_exists(slack_ts, slack_channel):
            logger.info(
                "Duplicate message skipped",
                extra={"slack_ts": slack_ts, "channel": slack_channel},
            )
            return

        result = await pipeline.process_message(
            text=text,
            slack_channel=slack_channel,
            ts=slack_ts,
            thread_ts=thread_ts,
        )

        if result.dropped_reason:
            logger.info(
                "Message dropped by pipeline",
                extra={"slack_ts": slack_ts, "channel": slack_channel, "reason": result.dropped_reason},
            )
            return

        group_key = result.group_key
        new_group = result.new_group
        embedding = result.embedding

        channel_name = await _resolve_channel_name(client, slack_channel)
        user_name = await _resolve_user_name(client, user) if user else None

        logger.info(
            "Pipeline result",
            extra={"slack_ts": slack_ts, "channel": slack_channel, "group_key": group_key, "is_new_ticket": new_group is not None},
        )

        if new_group:
            await db.upsert_ticket(group_key, new_group.title, new_group.category)
        else:
            await db.touch_ticket(group_key)

        await db.upsert_message(
            group_key=group_key,
            slack_ts=slack_ts,
            slack_channel=slack_channel,
            channel_name=channel_name,
            slack_user_id=user,
            user_name=user_name,
            text=text,
            embedding=embedding,
        )

        tickets = await db.get_all_tickets_with_messages()
        ticket_data = next((t for t in tickets if t["group_key"] == group_key), None)
        if ticket_data:
            await bus.broadcast({"ticket": ticket_data, "is_new_ticket": new_group is not None})

        logger.info(
            "Message processed",
            extra={"slack_ts": slack_ts, "channel": slack_channel, "group_key": group_key, "is_new_ticket": new_group is not None},
        )

    except Exception:
        logger.exception(
            "Error processing message",
            extra={"slack_ts": event.get("ts"), "channel": event.get("channel")},
        )


@slack_app.event({"type": "message", "subtype": re.compile(".*")})
async def handle_subtyped_message(event, **_):
    logger.info("Subtyped message ignored", extra={"subtype": event.get("subtype"), "slack_ts": event.get("ts"), "channel": event.get("channel")})
