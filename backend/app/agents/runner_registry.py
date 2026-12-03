"""Tracks the background runner task for each project (at most one per project)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from app.agents.broadcaster import broadcaster
from app.agents.client import get_anthropic_client
from app.agents.session_runner import ResearchRunner
from app.core.config import Settings, get_settings
from app.models import ProjectStatus

logger = logging.getLogger(__name__)


class RunnerRegistry:
    def __init__(self) -> None:
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self.runner_factory: Callable[[int, Settings], ResearchRunner] = self._default_factory

    @staticmethod
    def _default_factory(project_id: int, settings: Settings) -> ResearchRunner:
        return ResearchRunner(
            project_id,
            client=get_anthropic_client(settings),
            settings=settings,
            broadcaster=broadcaster,
        )

    def is_active(self, project_id: int) -> bool:
        task = self._tasks.get(project_id)
        return task is not None and not task.done()

    def _spawn(self, project_id: int, coro_fn: Callable[[ResearchRunner], Coroutine[Any, Any, None]]) -> bool:
        if self.is_active(project_id):
            return False
        runner = self.runner_factory(project_id, get_settings())

        async def _guarded() -> None:
            try:
                await coro_fn(runner)
            except asyncio.CancelledError:
                logger.info("Runner for project %s cancelled (session keeps running remotely)", project_id)
                raise
            except Exception:
                logger.exception("Runner for project %s crashed", project_id)
                await runner._finalize(  # noqa: SLF001 - last-resort state update
                    ProjectStatus.FAILED,
                    None,
                    error="Internal error while processing agent events. Check the backend logs, then use Resume.",
                )

        task = asyncio.create_task(_guarded(), name=f"research-runner-{project_id}")
        self._tasks[project_id] = task
        task.add_done_callback(lambda t, pid=project_id: self._tasks.pop(pid, None) if self._tasks.get(pid) is t else None)
        return True

    def start_new(self, project_id: int) -> bool:
        return self._spawn(project_id, lambda r: r.start_new_session())

    def attach(self, project_id: int, continue_message: str | None = None) -> bool:
        return self._spawn(project_id, lambda r: r.attach(continue_message))

    async def wait(self, project_id: int, wait_seconds: float | None = None) -> None:
        task = self._tasks.get(project_id)
        if task is not None:
            await asyncio.wait_for(asyncio.shield(task), timeout=wait_seconds)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()


registry = RunnerRegistry()
