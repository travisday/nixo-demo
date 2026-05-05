from unittest.mock import AsyncMock, patch
import pytest

from models import MatchResult, NewGroupResult, RelevanceResult
from ai import pipeline


EMBEDDING = [0.1] * 1536
NEW_GROUP = NewGroupResult(group_key="csv-export", title="CSV export request", category="feature_request")


def _patches(
    *,
    relevance: bool = True,
    recency: list | None = None,
    semantic: list | None = None,
    match_key: str | None = None,
    new_group: NewGroupResult = NEW_GROUP,
    recent_messages: list[str] | None = None,
):
    return {
        "ai.pipeline.classifier.check_relevance": AsyncMock(return_value=RelevanceResult(relevant=relevance)),
        "ai.pipeline.embedder.embed": AsyncMock(return_value=EMBEDDING),
        "ai.pipeline.db.get_recent_tickets_in_channel": AsyncMock(return_value=recency or []),
        "ai.pipeline.db.vector_search": AsyncMock(return_value=semantic or []),
        "ai.pipeline.db.get_recent_messages_for_group": AsyncMock(return_value=recent_messages or []),
        "ai.pipeline.classifier.judge_match": AsyncMock(return_value=MatchResult(group_key=match_key)),
        "ai.pipeline.classifier.classify_new_group": AsyncMock(return_value=new_group),
    }


def _apply(stack, mocks):
    for path, mock in mocks.items():
        stack.enter_context(patch(path, new=mock))
    return mocks


async def test_irrelevant_message_dropped():
    """'Thanks!' or 'See you tomorrow' → relevance LLM returns False, pipeline drops it."""
    from contextlib import ExitStack
    with ExitStack() as stack:
        m = _apply(stack, _patches(relevance=False))
        result = await pipeline.process_message("Thanks!", slack_channel="C1", ts="t1")
    assert result.dropped_reason == "not_relevant"
    assert result.group_key is None
    m["ai.pipeline.embedder.embed"].assert_not_called()
    m["ai.pipeline.classifier.classify_new_group"].assert_not_called()


async def test_first_relevant_message_creates_new_ticket():
    """'The login button doesn't work on mobile.' arrives with no candidates → new ticket."""
    from contextlib import ExitStack
    with ExitStack() as stack:
        m = _apply(stack, _patches(recency=[], semantic=[]))
        result = await pipeline.process_message(
            "The login button doesn't work on mobile.", slack_channel="C1", ts="t1"
        )
    assert result.new_group == NEW_GROUP
    assert result.group_key == NEW_GROUP.group_key
    m["ai.pipeline.classifier.judge_match"].assert_not_called()
    m["ai.pipeline.classifier.classify_new_group"].assert_called_once()


async def test_recent_followup_groups_when_llm_judges_same_topic():
    """'I don't see a button for it right now' arrives <5min after CSV ticket → judged same."""
    from contextlib import ExitStack
    recency = [{
        "group_key": "csv-export",
        "title": "CSV export request",
        "category": "feature_request",
        "updated_at": "2026-05-05T12:00:00+00:00",
    }]
    with ExitStack() as stack:
        m = _apply(stack, _patches(
            recency=recency,
            recent_messages=["Can you add export to CSV?"],
            match_key="csv-export",
        ))
        result = await pipeline.process_message(
            "I don't see a button for it right now",
            slack_channel="C1",
            ts="t2",
        )
    assert result.group_key == "csv-export"
    assert result.new_group is None
    m["ai.pipeline.classifier.classify_new_group"].assert_not_called()
    judge_call = m["ai.pipeline.classifier.judge_match"].await_args
    candidates_passed = judge_call.args[1]
    assert len(candidates_passed) == 1
    assert candidates_passed[0]["same_channel"] is True


async def test_recent_unrelated_message_creates_new_ticket():
    """'The login button doesn't work on mobile' <5min after CSV ticket in same channel:
    candidate is offered to LLM, LLM returns null because topic differs → new ticket."""
    from contextlib import ExitStack
    recency = [{
        "group_key": "csv-export",
        "title": "CSV export request",
        "category": "feature_request",
        "updated_at": "2026-05-05T12:00:00+00:00",
    }]
    login_group = NewGroupResult(group_key="login-mobile", title="Login broken on mobile", category="bug")
    with ExitStack() as stack:
        m = _apply(stack, _patches(
            recency=recency,
            recent_messages=["Can you add export to CSV?"],
            match_key=None,
            new_group=login_group,
        ))
        result = await pipeline.process_message(
            "The login button doesn't work on mobile.",
            slack_channel="C1",
            ts="t2",
        )
    assert result.new_group == login_group
    assert result.group_key == "login-mobile"
    m["ai.pipeline.classifier.judge_match"].assert_called_once()
    m["ai.pipeline.classifier.classify_new_group"].assert_called_once()


async def test_semantic_only_candidate_can_match():
    """No recency candidates, but vector search surfaces a strong match → judge_match merges."""
    from contextlib import ExitStack
    semantic = [{
        "group_key": "csv-export",
        "title": "CSV export request",
        "updated_at": "2026-04-20T12:00:00+00:00",
        "text": "Can you add export to CSV?",
        "created_at": "2026-04-20T12:00:00+00:00",
        "score": 0.78,
    }]
    with ExitStack() as stack:
        m = _apply(stack, _patches(
            recency=[],
            semantic=semantic,
            match_key="csv-export",
        ))
        result = await pipeline.process_message(
            "still no CSV download option",
            slack_channel="C2",
            ts="t9",
        )
    assert result.group_key == "csv-export"
    assert result.new_group is None
    candidates = m["ai.pipeline.classifier.judge_match"].await_args.args[1]
    assert candidates[0]["same_channel"] is False


async def test_semantic_below_ambiguous_low_filtered_out():
    """Vector hits below the ambiguous-low threshold should not be offered to the LLM."""
    from contextlib import ExitStack
    semantic = [{
        "group_key": "weakly-related",
        "title": "Something else",
        "updated_at": "2026-04-20T12:00:00+00:00",
        "text": "x",
        "created_at": "2026-04-20T12:00:00+00:00",
        "score": 0.30,
    }]
    with ExitStack() as stack:
        m = _apply(stack, _patches(recency=[], semantic=semantic))
        await pipeline.process_message("brand new issue", slack_channel="C1", ts="t1")
    m["ai.pipeline.classifier.judge_match"].assert_not_called()
    m["ai.pipeline.classifier.classify_new_group"].assert_called_once()
