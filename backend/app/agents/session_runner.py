"""Drives one Managed Agents research session for one project.

Responsibilities (following the Managed Agents client patterns):

* **Stream first.** Open ``sessions.events.stream`` before sending the
  kickoff ``user.message``, so no early event is missed.
* **Custom tools.** Answer every ``agent.custom_tool_use`` by validating the
  input with Pydantic, applying it to PostgreSQL, and replying with
  ``user.custom_tool_result``. Invalid input is answered with ``is_error``
  and the validation messages, so the agent can correct itself.
* **Permission asks.** Nobody watches the run live, so any call that pauses
  for approval (``evaluated_permission == "ask"``) is denied.
* **Lossless reconnect.** On every (re)connect, open the stream, read the
  full history with ``events.list``, dedupe by event ID, and settle any custom
  tool call left unanswered. Otherwise the session would deadlock in
  ``requires_action``.
* **Correct exit gate.** Stop only on ``session.status_terminated``, or on
  ``session.status_idle`` whose stop reason is not ``requires_action``.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any

from anthropic import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncAnthropic,
)
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents import definitions as defs
from app.agents.broadcaster import EventBroadcaster
from app.agents.event_mapper import map_event
from app.agents.prompts import build_research_brief
from app.core.config import Settings
from app.core.logging import redact
from app.db.session import session_scope
from app.models import AgentSession, ProjectStatus, ResearchProject, SessionStatus
from app.repositories import clinics as clinic_repo
from app.repositories import events as event_repo
from app.repositories import projects as project_repo
from app.schemas.agent_tools import (
    CheckExistingClinicInput,
    FinishResearchInput,
    ReportProgressInput,
    SaveClinicResearchInput,
)
from app.services import research_ingest

logger = logging.getLogger(__name__)

TERMINAL_IDLE_REASONS = {"end_turn", "retries_exhausted", "budget_reached", "refusal"}


def safe_error(exc: BaseException) -> str:
    """A short, redacted description of an exception, safe to store or show."""
    if isinstance(exc, APIStatusError):
        msg = f"Anthropic API error {exc.status_code}"
        try:
            body = exc.body if isinstance(exc.body, dict) else {}
            detail = (body.get("error") or {}).get("message") if body else None
        except Exception:  # pragma: no cover
            detail = None
        if detail:
            msg += f": {detail}"
        return redact(msg)[:500]
    if isinstance(exc, (APIConnectionError, APITimeoutError)):
        return "Could not reach the Anthropic API (connection error or timeout)."
    return redact(f"{type(exc).__name__}: {exc}")[:500]


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, (APIConnectionError, APITimeoutError)):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or exc.status_code >= 500
    # Stream/transport errors surfaced by the HTTP layer.
    return isinstance(exc, (ConnectionError, TimeoutError, OSError))


def _format_validation_error(exc: ValidationError) -> str:
    lines = ["The submission was rejected. Fix these problems and call the tool again:"]
    for err in exc.errors(include_input=False, include_url=False)[:25]:
        loc = ".".join(str(p) for p in err.get("loc", ())) or "(root)"
        lines.append(f"- {loc}: {err.get('msg', 'invalid value')}")
    return redact("\n".join(lines))


class ResearchRunner:
    def __init__(
        self,
        project_id: int,
        *,
        client: AsyncAnthropic,
        settings: Settings,
        broadcaster: EventBroadcaster,
        reconnect_base_delay: float = 1.0,
    ) -> None:
        self.project_id = project_id
        self.client = client
        self.settings = settings
        self.broadcaster = broadcaster
        self.reconnect_base_delay = reconnect_base_delay

        self.managed_session_id: str | None = None
        self.agent_session_pk: int | None = None
        self.seen: set[str] = set()
        self.finished_reported = False
        self.fatal_error: str | None = None
        self.last_error: str | None = None
        self._pending_message: str | None = None
        self._finalized = False

    # ------------------------------------------------------------------ entry points

    async def start_new_session(self) -> None:
        """Create a session and run it from the beginning."""
        try:
            async with session_scope() as db:
                project = await project_repo.get_project(db, self.project_id)
                if project is None:
                    return
                brief = build_research_brief(project, self.settings)
                title = f"DentalReach #{project.id}: {project.name}"[:200]
            session = await self.client.beta.sessions.create(
                agent=defs.build_session_agent_ref(self.settings),
                environment_id=self.settings.anthropic_environment_id or "",
                title=title,
                metadata={"app": "dentalreach-ai", "project_id": str(self.project_id)},
                budget=defs.build_budget(self.settings),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Session creation failed for project %s: %s", self.project_id, safe_error(exc))
            await self._finalize(
                ProjectStatus.FAILED, None, error=f"Could not create the Managed Agent session. {safe_error(exc)}"
            )
            return

        async with session_scope() as db:
            agent_session = AgentSession(
                research_project_id=self.project_id,
                managed_agent_session_id=session.id,
                status=SessionStatus.RUNNING,
            )
            db.add(agent_session)
            await db.flush()
            project = await project_repo.get_project(db, self.project_id, for_update=True)
            assert project is not None
            project.agent_session_id = session.id
            project.status = ProjectStatus.RUNNING
            project.error_message = None
            project.current_task = "Starting the research agent"
            await event_repo.add_event(
                db,
                project_id=self.project_id,
                agent_session_id=agent_session.id,
                event_type="app.session_created",
                summary="Managed Agent session created",
                payload={
                    "session_id": session.id,
                    "console_url": defs.console_session_url(self.settings, session.id),
                },
            )
            self.agent_session_pk = agent_session.id
        self.managed_session_id = session.id
        await self.broadcaster.notify(self.project_id)
        logger.info("Project %s: session %s created", self.project_id, session.id)

        self._pending_message = brief
        await self._run(replay_first=False)

    async def attach(self, continue_message: str | None = None) -> None:
        """Re-attach to the project's latest session (after restart, or on resume)."""
        async with session_scope() as db:
            agent_session = await project_repo.latest_session(db, self.project_id)
            if agent_session is None:
                await self._finalize(ProjectStatus.FAILED, None, error="No agent session to resume.")
                return
            self.agent_session_pk = agent_session.id
            self.managed_session_id = agent_session.managed_agent_session_id
            self.seen = await event_repo.seen_anthropic_event_ids(db, agent_session.id)
            agent_session.status = SessionStatus.RUNNING
            project = await project_repo.get_project(db, self.project_id, for_update=True)
            if project is not None and project.status != ProjectStatus.STOPPING:
                project.status = ProjectStatus.RUNNING
                project.error_message = None
        await self.broadcaster.notify(self.project_id)
        self._pending_message = continue_message
        await self._run(replay_first=True)

    # ------------------------------------------------------------------ main loop

    async def _run(self, *, replay_first: bool) -> None:
        failures = 0
        replay = replay_first
        while not self._finalized:
            try:
                terminal = await self._connect_once(replay=replay)
                if terminal:
                    return
                failures += 1  # stream closed without reaching a terminal state
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not _is_retryable(exc):
                    logger.warning("Project %s: non-retryable error: %s", self.project_id, safe_error(exc))
                    await self._finalize(ProjectStatus.FAILED, SessionStatus.FAILED, error=safe_error(exc))
                    return
                failures += 1
                logger.info("Project %s: stream error (%s), reconnecting", self.project_id, safe_error(exc))
            if failures > self.settings.stream_max_reconnects:
                await self._finalize(
                    ProjectStatus.FAILED,
                    SessionStatus.FAILED,
                    error="Lost the connection to the agent session repeatedly. Use Resume to reattach.",
                )
                return
            await self._record_app_event("app.reconnecting", f"Reconnecting to the agent session (attempt {failures})")
            await asyncio.sleep(min(30.0, self.reconnect_base_delay * (2 ** (failures - 1))))
            replay = True

    async def _connect_once(self, *, replay: bool) -> bool:
        sid = self._sid()
        stream = await self.client.beta.sessions.events.stream(sid)
        async with stream:
            if replay:
                terminal = await self._replay_history()
                if terminal and self._pending_message is None:
                    return True
            if self._pending_message is not None:
                await self.client.beta.sessions.events.send(
                    sid,
                    events=[{"type": "user.message", "content": [{"type": "text", "text": self._pending_message}]}],
                )
                self._pending_message = None
            async for event in stream:
                if await self._handle_live(event):
                    return True
        return False

    async def _replay_history(self) -> bool:
        """Catch up on events missed while disconnected. Returns True if the session is already done."""
        pending_custom: dict[str, Any] = {}
        pending_ask: dict[str, Any] = {}
        last_status: Any = None
        async for event in self.client.beta.sessions.events.list(self._sid(), order="asc"):
            etype = getattr(event, "type", "")
            eid = getattr(event, "id", None)
            if etype == "agent.custom_tool_use":
                pending_custom[eid] = event
                if getattr(event, "name", "") == defs.TOOL_FINISH:
                    self.finished_reported = True
            elif etype == "user.custom_tool_result":
                pending_custom.pop(getattr(event, "custom_tool_use_id", None), None)
            elif etype in ("agent.tool_use", "agent.mcp_tool_use") and getattr(event, "evaluated_permission", None) == "ask":
                pending_ask[eid] = event
            elif etype == "user.tool_confirmation":
                pending_ask.pop(getattr(event, "tool_use_id", None), None)
            elif etype in ("session.status_idle", "session.status_running", "session.status_terminated"):
                last_status = event
            elif etype == "session.error":
                self._note_error(event)
            if eid and eid not in self.seen:
                self.seen.add(eid)
                await self._record(event)

        for event in pending_custom.values():
            await self._handle_custom_tool(event)
        for event in pending_ask.values():
            await self._deny(event)
        if pending_custom or pending_ask:
            return False

        if last_status is None:
            return False
        ltype = getattr(last_status, "type", "")
        if ltype == "session.status_terminated":
            await self._on_terminated()
            return True
        if ltype == "session.status_idle":
            reason = getattr(getattr(last_status, "stop_reason", None), "type", None)
            if reason in TERMINAL_IDLE_REASONS:
                if self._pending_message is not None:
                    return False  # a continue message will restart work
                await self._on_idle(reason)
                return True
        return False

    async def _handle_live(self, event: Any) -> bool:
        eid = getattr(event, "id", None) or None
        if eid is not None:
            if eid in self.seen:
                return False  # already handled via history replay
            self.seen.add(eid)
        await self._record(event)

        etype = getattr(event, "type", "")
        if etype == "agent.custom_tool_use":
            await self._handle_custom_tool(event)
        elif etype in ("agent.tool_use", "agent.mcp_tool_use"):
            if getattr(event, "evaluated_permission", None) == "ask":
                await self._deny(event)
        elif etype == "session.error":
            self._note_error(event)
        elif etype == "session.status_idle":
            reason = getattr(getattr(event, "stop_reason", None), "type", None)
            if reason == "requires_action" or reason not in TERMINAL_IDLE_REASONS:
                return False
            await self._on_idle(reason)
            return True
        elif etype == "session.status_terminated":
            await self._on_terminated()
            return True
        return False

    # ------------------------------------------------------------------ tool handling

    async def _handle_custom_tool(self, event: Any) -> None:
        name = getattr(event, "name", "")
        raw_input = getattr(event, "input", None) or {}
        model: type[BaseModel] | None = defs.CUSTOM_TOOL_MODELS.get(name)
        if model is None:
            text, is_error = f"Unknown tool '{name}'.", True
        else:
            try:
                data = model.model_validate(raw_input)
            except ValidationError as exc:
                text, is_error = _format_validation_error(exc), True
                await self._record_app_event(
                    "app.validation_failed", f"Rejected invalid {name} payload (agent asked to fix it)",
                    {"tool": name, "errors": len(exc.errors())},
                )
            else:
                try:
                    text, is_error = await self._execute(name, data), False
                except SQLAlchemyError as exc:
                    logger.error("Project %s: database error in %s: %s", self.project_id, name, safe_error(exc))
                    text = "Temporary database error while saving. Please retry this tool call once."
                    is_error = True
                    await self._record_app_event("app.db_error", f"Database error while handling {name}")
        await self.client.beta.sessions.events.send(
            self._sid(),
            events=[
                {
                    "type": "user.custom_tool_result",
                    "custom_tool_use_id": event.id,
                    "content": [{"type": "text", "text": text}],
                    "is_error": is_error,
                }
            ],
        )

    async def _execute(self, name: str, data: BaseModel) -> str:
        if isinstance(data, CheckExistingClinicInput):
            async with session_scope() as db:
                existing = await research_ingest.check_existing(db, data)
                if existing is None:
                    return json.dumps({"exists": False, "message": "Not stored yet. You may research it."})
                return json.dumps(
                    {
                        "exists": True,
                        "clinic_id": existing.id,
                        "business_name": existing.business_name,
                        "message": "Already stored. Skip it and pick another clinic.",
                    }
                )

        if isinstance(data, ReportProgressInput):
            async with session_scope() as db:
                project = await project_repo.get_project(db, self.project_id, for_update=True)
                if project is not None:
                    task = data.message + (f" — {data.clinic_name}" if data.clinic_name else "")
                    project.current_task = task[:500]
            await self.broadcaster.notify(self.project_id)
            return "Progress recorded."

        if isinstance(data, SaveClinicResearchInput):
            async with session_scope() as db:
                result = await research_ingest.save_clinic_research(db, data, project_id=self.project_id)
                saved = await clinic_repo.count_for_project(db, self.project_id)
                project = await project_repo.get_project(db, self.project_id)
                target = project.target_count if project else 0
                await event_repo.add_event(
                    db,
                    project_id=self.project_id,
                    agent_session_id=self.agent_session_pk,
                    event_type="app.clinic_saved",
                    summary=f"Saved {data.business_name} — lead score {result.lead_score}/100",
                    payload={
                        "clinic_id": result.clinic_id,
                        "business_name": data.business_name,
                        "lead_score": result.lead_score,
                        "created": result.created,
                        "saved_count": saved,
                        "target_count": target,
                    },
                )
            await self.broadcaster.notify(self.project_id)
            return json.dumps(
                {
                    "saved": True,
                    "clinic_id": result.clinic_id,
                    "created": result.created,
                    "server_lead_score": result.lead_score,
                    "research_status": result.research_status.value,
                    "outreach_preserved_because_already_approved": result.outreach_preserved,
                    "clinics_saved_for_this_project": saved,
                    "target_count": target,
                }
            )

        if isinstance(data, FinishResearchInput):
            self.finished_reported = True
            await self._record_app_event("app.research_finished", "Agent reported research complete", {"summary": data.summary})
            return "Acknowledged. End your turn now."

        raise AssertionError(f"unhandled tool {name}")  # pragma: no cover

    async def _deny(self, event: Any) -> None:
        await self.client.beta.sessions.events.send(
            self._sid(),
            events=[
                {
                    "type": "user.tool_confirmation",
                    "tool_use_id": event.id,
                    "result": "deny",
                    "deny_message": "This run is unattended, so tool calls that need approval are denied. Continue without it.",
                }
            ],
        )

    # ------------------------------------------------------------------ state transitions

    def _note_error(self, event: Any) -> None:
        err = getattr(event, "error", None)
        message = redact(getattr(err, "message", "") or "Unknown agent error")[:500]
        self.last_error = message
        retry = getattr(getattr(err, "retry_status", None), "type", None)
        if retry in ("exhausted", "terminal"):
            self.fatal_error = message

    async def _interrupt_requested(self) -> bool:
        if self.agent_session_pk is None:
            return False
        async with session_scope() as db:
            stmt = select(AgentSession.interrupt_requested).where(AgentSession.id == self.agent_session_pk)
            return bool((await db.execute(stmt)).scalar_one_or_none())

    async def _on_idle(self, reason: str | None) -> None:
        if reason == "end_turn":
            if await self._interrupt_requested():
                await self._finalize(ProjectStatus.STOPPED, SessionStatus.INTERRUPTED, task="Stopped by user. Use Resume to continue.")
                return
            task = "Research complete"
            async with session_scope() as db:
                saved = await clinic_repo.count_for_project(db, self.project_id)
                project = await project_repo.get_project(db, self.project_id)
                if project is not None and saved < project.target_count:
                    task = (
                        f"Agent ended its turn with {saved} of {project.target_count} clinics saved. "
                        "Use Resume to ask it to continue."
                    )
            await self._finalize(ProjectStatus.COMPLETED, SessionStatus.COMPLETED, task=task)
        elif reason == "budget_reached":
            await self._finalize(
                ProjectStatus.PAUSED, SessionStatus.BUDGET_REACHED,
                task="Paused: the session budget was reached. Resume raises the budget and continues.",
            )
        elif reason == "refusal":
            await self._finalize(ProjectStatus.FAILED, SessionStatus.FAILED, error="The model declined to continue this task.")
        else:  # retries_exhausted
            await self._finalize(
                ProjectStatus.FAILED, SessionStatus.FAILED,
                error=self.fatal_error or self.last_error or "The agent stopped after exhausting retries.",
            )

    async def _on_terminated(self) -> None:
        if self.fatal_error:
            await self._finalize(ProjectStatus.FAILED, SessionStatus.TERMINATED, error=self.fatal_error)
        elif await self._interrupt_requested():
            await self._finalize(ProjectStatus.STOPPED, SessionStatus.TERMINATED, task="Session terminated after stop request.")
        else:
            await self._finalize(ProjectStatus.COMPLETED, SessionStatus.TERMINATED, task="Session ended.")

    async def _finalize(
        self,
        project_status: ProjectStatus,
        session_status: SessionStatus | None,
        *,
        error: str | None = None,
        task: str | None = None,
    ) -> None:
        if self._finalized:
            return
        self._finalized = True
        async with session_scope() as db:
            project = await db.get(ResearchProject, self.project_id, with_for_update=True)
            if project is not None:
                project.status = project_status
                project.error_message = error
                if task is not None:
                    project.current_task = task[:500]
                elif error is not None:
                    project.current_task = "Failed"
            if self.agent_session_pk is not None and session_status is not None:
                agent_session = await db.get(AgentSession, self.agent_session_pk, with_for_update=True)
                if agent_session is not None:
                    agent_session.status = session_status
                    agent_session.error_message = error
                    agent_session.completed_at = datetime.now(UTC)
            await event_repo.add_event(
                db,
                project_id=self.project_id,
                agent_session_id=self.agent_session_pk,
                event_type=f"app.run_{project_status.value}",
                summary=error or task or f"Research {project_status.value}",
                payload={"status": project_status.value, "error": error},
            )
        await self.broadcaster.notify(self.project_id)
        logger.info("Project %s finalized as %s", self.project_id, project_status.value)

    # ------------------------------------------------------------------ persistence helpers

    async def _record(self, event: Any) -> None:
        mapped = map_event(event)
        if mapped is None:
            return
        eid = getattr(event, "id", None) or None
        async with session_scope() as db:
            await event_repo.add_event(
                db,
                project_id=self.project_id,
                agent_session_id=self.agent_session_pk,
                anthropic_event_id=eid,
                event_type=mapped.event_type,
                summary=mapped.summary,
                payload=mapped.payload,
            )
            if self.agent_session_pk is not None and eid:
                agent_session = await db.get(AgentSession, self.agent_session_pk)
                if agent_session is not None:
                    agent_session.last_event_id = eid
            if mapped.current_task:
                project = await db.get(ResearchProject, self.project_id)
                if project is not None:
                    project.current_task = mapped.current_task[:500]
        await self.broadcaster.notify(self.project_id)

    async def _record_app_event(self, event_type: str, summary: str, payload: dict[str, Any] | None = None) -> None:
        async with session_scope() as db:
            await event_repo.add_event(
                db,
                project_id=self.project_id,
                agent_session_id=self.agent_session_pk,
                event_type=event_type,
                summary=summary,
                payload=payload or {},
            )
        await self.broadcaster.notify(self.project_id)

    def _sid(self) -> str:
        if not self.managed_session_id:
            raise RuntimeError("No managed agent session is attached")
        return self.managed_session_id
