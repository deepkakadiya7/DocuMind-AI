"""In-process pub/sub for real-time updates, streamed to browsers as Server-Sent Events.

Background jobs run in worker threads, so `publish` hands events to the asyncio loop
with call_soon_threadsafe. For multi-instance deployments swap this for Redis pub/sub.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict

_loop: asyncio.AbstractEventLoop | None = None
_subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)


def bind_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def subscribe(user_id: int) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    _subscribers[user_id].add(queue)
    return queue


def unsubscribe(user_id: int, queue: asyncio.Queue) -> None:
    _subscribers[user_id].discard(queue)
    if not _subscribers[user_id]:
        _subscribers.pop(user_id, None)


def _deliver(user_id: int, message: str) -> None:
    for queue in list(_subscribers.get(user_id, ())):
        if queue.full():  # slow client: drop the oldest event rather than block
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        queue.put_nowait(message)


def publish(user_id: int, event: str, data: dict) -> None:
    """Safe to call from any thread."""
    if _loop is None or user_id not in _subscribers:
        return
    message = f"event: {event}\ndata: {json.dumps({**data, 'ts': time.time()}, default=str)}\n\n"
    try:
        _loop.call_soon_threadsafe(_deliver, user_id, message)
    except RuntimeError:  # loop closed during shutdown
        pass


def subscriber_count() -> int:
    return sum(len(s) for s in _subscribers.values())
