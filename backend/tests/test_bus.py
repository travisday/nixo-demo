import asyncio
import pytest
import bus


@pytest.fixture(autouse=True)
def bus_cleanup():
    bus._subscribers.clear()
    yield
    bus._subscribers.clear()


def test_subscribe_returns_queue():
    q = bus.subscribe()
    assert isinstance(q, asyncio.Queue)
    assert q in bus._subscribers


def test_unsubscribe_removes_queue():
    q = bus.subscribe()
    bus.unsubscribe(q)
    assert q not in bus._subscribers


def test_unsubscribe_nonexistent_is_noop():
    q = asyncio.Queue()
    bus.unsubscribe(q)  # should not raise


async def test_broadcast_delivers_to_single_subscriber():
    q = bus.subscribe()
    await bus.broadcast({"x": 1})
    assert q.get_nowait() == {"x": 1}


async def test_broadcast_delivers_to_multiple_subscribers():
    q1 = bus.subscribe()
    q2 = bus.subscribe()
    await bus.broadcast({"y": 2})
    assert q1.get_nowait() == {"y": 2}
    assert q2.get_nowait() == {"y": 2}


async def test_broadcast_with_no_subscribers_is_noop():
    await bus.broadcast({"z": 3})  # should not raise


async def test_broadcast_preserves_event_order():
    q = bus.subscribe()
    for i in range(3):
        await bus.broadcast({"i": i})
    for i in range(3):
        assert q.get_nowait() == {"i": i}
