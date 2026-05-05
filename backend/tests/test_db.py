import asyncio
import pytest
import db as db_module


async def _insert_ticket_and_message(group_key: str, slack_ts: str, channel: str, embedding: list[float]):
    await db_module.upsert_ticket(group_key, f"Title for {group_key}", "bug")
    await db_module.upsert_message(
        group_key=group_key,
        slack_ts=slack_ts,
        slack_channel=channel,
        channel_name="test-channel",
        slack_user_id="U123",
        user_name="tester",
        text=f"Message in {group_key}",
        embedding=embedding,
    )


async def test_upsert_message_inserts_new_row(in_memory_db, sample_embedding):
    await db_module.upsert_ticket("grp1", "Title", "bug")
    await db_module.upsert_message("grp1", "ts1", "C1", None, None, None, "hello", sample_embedding)
    assert await db_module.message_exists("ts1", "C1")


async def test_upsert_message_returns_id(in_memory_db, sample_embedding):
    await db_module.upsert_ticket("grp1", "Title", "bug")
    msg_id = await db_module.upsert_message("grp1", "ts1", "C1", None, None, None, "hello", sample_embedding)
    assert isinstance(msg_id, str) and len(msg_id) > 0


async def test_upsert_message_is_idempotent(in_memory_db, sample_embedding):
    await db_module.upsert_ticket("grp1", "Title", "bug")
    await db_module.upsert_message("grp1", "ts1", "C1", None, None, None, "hello", sample_embedding)
    await db_module.upsert_message("grp1", "ts1", "C1", None, None, None, "hello", sample_embedding)
    assert await db_module.message_exists("ts1", "C1")


async def test_upsert_ticket_creates_ticket(in_memory_db):
    await db_module.upsert_ticket("grp1", "My Title", "feature_request")
    tickets = await db_module.get_all_tickets_with_messages()
    assert len(tickets) == 1
    assert tickets[0]["group_key"] == "grp1"
    assert tickets[0]["title"] == "My Title"


async def test_get_all_tickets_with_messages_empty(in_memory_db):
    tickets = await db_module.get_all_tickets_with_messages()
    assert tickets == []


async def test_get_all_tickets_with_messages_includes_messages(in_memory_db, sample_embedding):
    await _insert_ticket_and_message("grp1", "ts1", "C1", sample_embedding)
    tickets = await db_module.get_all_tickets_with_messages()
    assert len(tickets) == 1
    assert len(tickets[0]["messages"]) == 1
    assert tickets[0]["messages"][0]["slack_ts"] == "ts1"


async def test_get_all_tickets_orders_by_updated_at_desc(in_memory_db, sample_embedding):
    await _insert_ticket_and_message("grp1", "ts1", "C1", sample_embedding)
    await _insert_ticket_and_message("grp2", "ts2", "C1", sample_embedding)
    await asyncio.sleep(0.01)
    await db_module.touch_ticket("grp1")
    tickets = await db_module.get_all_tickets_with_messages()
    assert tickets[0]["group_key"] == "grp1"


async def test_message_exists_false_for_missing(in_memory_db):
    assert not await db_module.message_exists("nonexistent", "C1")


async def test_message_exists_true_after_insert(in_memory_db, sample_embedding):
    await db_module.upsert_ticket("grp1", "Title", "bug")
    await db_module.upsert_message("grp1", "ts1", "C1", None, None, None, "hi", sample_embedding)
    assert await db_module.message_exists("ts1", "C1")


async def test_get_recent_tickets_in_channel_empty(in_memory_db):
    result = await db_module.get_recent_tickets_in_channel("C1", since_seconds=300)
    assert result == []


async def test_get_recent_tickets_in_channel_returns_recent(in_memory_db, sample_embedding):
    await _insert_ticket_and_message("grp1", "ts1", "C1", sample_embedding)
    result = await db_module.get_recent_tickets_in_channel("C1", since_seconds=300)
    assert len(result) == 1
    assert result[0]["group_key"] == "grp1"
    assert "updated_at" in result[0]


async def test_get_recent_tickets_in_channel_filters_other_channels(in_memory_db, sample_embedding):
    await _insert_ticket_and_message("grp1", "ts1", "C1", sample_embedding)
    await _insert_ticket_and_message("grp2", "ts2", "C2", sample_embedding)
    result = await db_module.get_recent_tickets_in_channel("C1", since_seconds=300)
    assert len(result) == 1
    assert result[0]["group_key"] == "grp1"


async def test_get_recent_messages_for_group_limit(in_memory_db, sample_embedding):
    await db_module.upsert_ticket("grp1", "Title", "bug")
    for i in range(5):
        await db_module.upsert_message("grp1", f"ts{i}", "C1", None, None, None, f"msg{i}", sample_embedding)
    msgs = await db_module.get_recent_messages_for_group("grp1", limit=3)
    assert len(msgs) == 3


async def test_vector_search_returns_scored_results(in_memory_db, sample_embedding):
    await _insert_ticket_and_message("grp1", "ts1", "C1", sample_embedding)
    results = await db_module.vector_search(sample_embedding, k=1, window_days=30)
    assert len(results) == 1
    assert results[0]["score"] > 0.99


async def test_vector_search_empty_when_no_data(in_memory_db, sample_embedding):
    results = await db_module.vector_search(sample_embedding, k=3, window_days=30)
    assert results == []
