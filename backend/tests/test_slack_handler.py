import os
from unittest.mock import AsyncMock, patch, MagicMock
import pytest
from models import NewGroupResult, PipelineResult

from integrations.slack_handler import handle_message

EMBEDDING = [0.1] * 1536
NEW_GROUP = NewGroupResult(group_key="test-group", title="Test Group", category="bug")

NEW_TICKET_RESULT = PipelineResult(group_key="test-group", new_group=NEW_GROUP, embedding=EMBEDDING)
EXISTING_TICKET_RESULT = PipelineResult(group_key="test-group", new_group=None, embedding=EMBEDDING)
DROPPED_RESULT = PipelineResult(group_key=None, new_group=None, embedding=None, dropped_reason="not_relevant")


def _event(text="bug report", user="U123", bot_id=None, thread_ts=None):
    e = {"ts": "1000.0", "channel": "C1", "text": text, "user": user, "thread_ts": thread_ts}
    if bot_id:
        e["bot_id"] = bot_id
    return e


def _client():
    return MagicMock()


async def test_bot_message_skipped():
    mock_pipeline = AsyncMock()
    with patch("integrations.slack_handler.pipeline.process_message", new=mock_pipeline):
        await handle_message(_event(bot_id="B123"), _client())
    mock_pipeline.assert_not_called()


async def test_fde_user_message_skipped(monkeypatch):
    monkeypatch.setenv("SLACK_FDE_USER_ID", "UFDE")
    mock_pipeline = AsyncMock()
    with patch("integrations.slack_handler.pipeline.process_message", new=mock_pipeline):
        await handle_message(_event(user="UFDE"), _client())
    mock_pipeline.assert_not_called()


async def test_empty_text_skipped():
    mock_exists = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=mock_exists):
        await handle_message(_event(text=""), _client())
    mock_exists.assert_not_called()


async def test_whitespace_only_text_skipped():
    mock_exists = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=mock_exists):
        await handle_message(_event(text="   "), _client())
    mock_exists.assert_not_called()


async def test_duplicate_message_skipped():
    mock_pipeline = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(return_value=True)), \
         patch("integrations.slack_handler.pipeline.process_message", new=mock_pipeline):
        await handle_message(_event(), _client())
    mock_pipeline.assert_not_called()


async def test_dropped_by_pipeline_does_not_persist():
    mock_upsert_msg = AsyncMock()
    mock_broadcast = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(return_value=False)), \
         patch("integrations.slack_handler.pipeline.process_message", new=AsyncMock(return_value=DROPPED_RESULT)), \
         patch("integrations.slack_handler.db.upsert_message", new=mock_upsert_msg), \
         patch("integrations.slack_handler.bus.broadcast", new=mock_broadcast):
        await handle_message(_event(), _client())
    mock_upsert_msg.assert_not_called()
    mock_broadcast.assert_not_called()


async def test_new_ticket_full_pipeline():
    mock_upsert_ticket = AsyncMock()
    mock_broadcast = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(return_value=False)), \
         patch("integrations.slack_handler.pipeline.process_message", new=AsyncMock(return_value=NEW_TICKET_RESULT)), \
         patch("integrations.slack_handler.db.upsert_ticket", new=mock_upsert_ticket), \
         patch("integrations.slack_handler.db.upsert_message", new=AsyncMock(return_value="msg-id")), \
         patch("integrations.slack_handler.db.get_all_tickets_with_messages", new=AsyncMock(return_value=[{"group_key": "test-group", "messages": []}])), \
         patch("integrations.slack_handler.bus.broadcast", new=mock_broadcast), \
         patch("integrations.slack_handler._resolve_channel_name", new=AsyncMock(return_value="general")), \
         patch("integrations.slack_handler._resolve_user_name", new=AsyncMock(return_value="Alice")):
        await handle_message(_event(), _client())
    mock_upsert_ticket.assert_called_once()
    mock_broadcast.assert_called_once()
    payload = mock_broadcast.call_args[0][0]
    assert payload["is_new_ticket"] is True


async def test_existing_ticket_touches_only():
    mock_touch = AsyncMock()
    mock_upsert_ticket = AsyncMock()
    mock_broadcast = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(return_value=False)), \
         patch("integrations.slack_handler.pipeline.process_message", new=AsyncMock(return_value=EXISTING_TICKET_RESULT)), \
         patch("integrations.slack_handler.db.touch_ticket", new=mock_touch), \
         patch("integrations.slack_handler.db.upsert_ticket", new=mock_upsert_ticket), \
         patch("integrations.slack_handler.db.upsert_message", new=AsyncMock(return_value="msg-id")), \
         patch("integrations.slack_handler.db.get_all_tickets_with_messages", new=AsyncMock(return_value=[{"group_key": "test-group", "messages": []}])), \
         patch("integrations.slack_handler.bus.broadcast", new=mock_broadcast), \
         patch("integrations.slack_handler._resolve_channel_name", new=AsyncMock(return_value="general")), \
         patch("integrations.slack_handler._resolve_user_name", new=AsyncMock(return_value="Alice")):
        await handle_message(_event(), _client())
    mock_touch.assert_called_once_with("test-group")
    mock_upsert_ticket.assert_not_called()
    payload = mock_broadcast.call_args[0][0]
    assert payload["is_new_ticket"] is False


async def test_exception_does_not_propagate():
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(side_effect=RuntimeError("boom"))):
        await handle_message(_event(), _client())  # should not raise


async def test_no_broadcast_when_ticket_not_found():
    mock_broadcast = AsyncMock()
    with patch("integrations.slack_handler.db.message_exists", new=AsyncMock(return_value=False)), \
         patch("integrations.slack_handler.pipeline.process_message", new=AsyncMock(return_value=NEW_TICKET_RESULT)), \
         patch("integrations.slack_handler.db.upsert_ticket", new=AsyncMock()), \
         patch("integrations.slack_handler.db.upsert_message", new=AsyncMock(return_value="msg-id")), \
         patch("integrations.slack_handler.db.get_all_tickets_with_messages", new=AsyncMock(return_value=[{"group_key": "other-group", "messages": []}])), \
         patch("integrations.slack_handler.bus.broadcast", new=mock_broadcast), \
         patch("integrations.slack_handler._resolve_channel_name", new=AsyncMock(return_value="general")), \
         patch("integrations.slack_handler._resolve_user_name", new=AsyncMock(return_value="Alice")):
        await handle_message(_event(), _client())
    mock_broadcast.assert_not_called()
