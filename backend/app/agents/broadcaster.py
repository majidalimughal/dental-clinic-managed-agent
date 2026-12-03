"""In-process notifier that wakes SSE subscribers when new events are stored.

The database is the source of truth: subscribers always read events from
``research_events``. This class only shortens the wait. If a wake-up is
missed, subscribers fall back to polling on a timeout.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict


class EventBroadcaster:
    def __init__(self) -> None:
        self._conditions: dict[int, asyncio.Condition] = defaultdict(asyncio.Condition)

    async def notify(self, project_id: int) -> None:
        cond = self._conditions[project_id]
        async with cond:
            cond.notify_all()

    async def wait(self, project_id: int, wait_seconds: float) -> bool:
        cond = self._conditions[project_id]
        async with cond:
            try:
                await asyncio.wait_for(cond.wait(), timeout=wait_seconds)
                return True
            except TimeoutError:
                return False


broadcaster = EventBroadcaster()
