"""Start / stop / resume / delete research sessions (called by the API layer)."""

from __future__ import annotations

import asyncio
import logging

from anthropic import AsyncAnthropic, NotFoundError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.client import get_anthropic_client
from app.agents.prompts import build_continue_message
from app.agents.runner_registry import RunnerRegistry
from app.agents.session_runner import safe_error
from app.core.config import Settings
from app.models import ProjectStatus, ResearchProject, SessionStatus
from app.repositories import clinics as clinic_repo
from app.repositories import events as event_repo
from app.repositories import projects as project_repo

logger = logging.getLogger(__name__)

STARTABLE = {ProjectStatus.DRAFT, ProjectStatus.COMPLETED, ProjectStatus.STOPPED, ProjectStatus.FAILED}
ACTIVE = {ProjectStatus.STARTING, ProjectStatus.RUNNING, ProjectStatus.STOPPING}


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _require_configured(settings: Settings) -> None:
    missing = [
        name
        for name, value in (
            ("ANTHROPIC_API_KEY", settings.anthropic_api_key),
            ("ANTHROPIC_AGENT_ID", settings.anthropic_agent_id),
            ("ANTHROPIC_ENVIRONMENT_ID", settings.anthropic_environment_id),
        )
        if not value
    ]
    if missing:
        raise ServiceError(
            503,
            "Managed Agents is not configured. Set "
            + ", ".join(missing)
            + " in .env (run scripts/provision_managed_agent.py for the IDs), then restart the backend.",
        )


def _client(settings: Settings) -> AsyncAnthropic:
    _require_configured(settings)
    return get_anthropic_client(settings)


async def start_research(
    db: AsyncSession, project: ResearchProject, settings: Settings, registry: RunnerRegistry
) -> None:
    _require_configured(settings)
    if registry.is_active(project.id) or project.status in ACTIVE:
        raise ServiceError(409, "Research is already running for this project.")
    if project.status == ProjectStatus.PAUSED:
        raise ServiceError(409, "This project is paused at its budget. Use Resume instead.")
    if project.status not in STARTABLE:
        raise ServiceError(409, f"Cannot start a project in status '{project.status.value}'.")
    project.status = ProjectStatus.STARTING
    project.error_message = None
    project.current_task = "Creating the Managed Agent session"
    await event_repo.add_event(db, project_id=project.id, event_type="app.starting", summary="Starting research")
    await db.commit()
    registry.start_new(project.id)


async def stop_research(
    db: AsyncSession, project: ResearchProject, settings: Settings, registry: RunnerRegistry
) -> None:
    if project.status not in ACTIVE:
        raise ServiceError(409, f"Research is not running (status '{project.status.value}').")
    if project.status == ProjectStatus.STARTING:
        raise ServiceError(409, "The agent session is still being created. Try again in a few seconds.")
    agent_session = await project_repo.latest_session(db, project.id)
    if agent_session is None:
        raise ServiceError(409, "This project has no agent session to stop.")
    client = _client(settings)
    agent_session.interrupt_requested = True
    project.status = ProjectStatus.STOPPING
    project.current_task = "Stopping: waiting for the agent to reach a safe point"
    await event_repo.add_event(
        db, project_id=project.id, agent_session_id=agent_session.id,
        event_type="app.stop_requested", summary="Stop requested by user",
    )
    await db.commit()
    try:
        await client.beta.sessions.events.send(
            agent_session.managed_agent_session_id, events=[{"type": "user.interrupt"}]
        )
    except Exception as exc:
        raise ServiceError(502, f"Could not send the interrupt. {safe_error(exc)}") from exc

    if not registry.is_active(project.id):
        # No runner is watching this session, so record the stop directly.
        project.status = ProjectStatus.STOPPED
        project.current_task = "Stopped by user. Use Resume to continue."
        agent_session.status = SessionStatus.INTERRUPTED
        await db.commit()


async def resume_research(
    db: AsyncSession, project: ResearchProject, settings: Settings, registry: RunnerRegistry
) -> str:
    """Re-attach to the latest session. Returns a short description of what was done."""
    if registry.is_active(project.id):
        raise ServiceError(409, "This project's session is already attached.")
    if project.status in (ProjectStatus.DRAFT, ProjectStatus.STARTING):
        raise ServiceError(409, "This project has no session to resume. Use Start.")
    agent_session = await project_repo.latest_session(db, project.id)
    if agent_session is None or agent_session.status == SessionStatus.DELETED:
        raise ServiceError(409, "This project has no session to resume. Use Start.")
    client = _client(settings)
    sid = agent_session.managed_agent_session_id
    try:
        remote = await client.beta.sessions.retrieve(sid)
    except NotFoundError as exc:
        raise ServiceError(409, "The agent session no longer exists. Use Start to begin a new run.") from exc
    except Exception as exc:
        raise ServiceError(502, f"Could not reach the agent session. {safe_error(exc)}") from exc

    if remote.status == "terminated":
        raise ServiceError(409, "The agent session has ended. Use Start to begin a new run.")

    continue_message: str | None = None
    action = "Reattached to the running session."
    if project.status == ProjectStatus.PAUSED or agent_session.status == SessionStatus.BUDGET_REACHED:
        consumed = 0
        try:
            consumed = int(remote.usage.list_cost.amount) if remote.usage and remote.usage.list_cost else 0
        except (TypeError, ValueError):
            consumed = 0
        new_cap = consumed + int(settings.session_budget_cents)
        try:
            await client.beta.sessions.update(
                sid, budget={"type": "limit", "max_list_cost": {"amount": str(new_cap), "currency": "USD"}}
            )
        except Exception as exc:
            raise ServiceError(502, f"Could not raise the session budget. {safe_error(exc)}") from exc
        action = f"Raised the session budget to ${new_cap / 100:.2f} and resumed."
    elif remote.status == "idle":
        saved = await clinic_repo.count_for_project(db, project.id)
        if saved >= project.target_count and project.status == ProjectStatus.COMPLETED:
            raise ServiceError(409, "This project already reached its target. Start a new project for more clinics.")
        continue_message = build_continue_message(saved, project.target_count)
        action = "Asked the agent to continue."

    agent_session.interrupt_requested = False
    project.status = ProjectStatus.RUNNING
    project.error_message = None
    project.current_task = action
    await event_repo.add_event(
        db, project_id=project.id, agent_session_id=agent_session.id,
        event_type="app.resumed", summary=action,
    )
    await db.commit()
    registry.attach(project.id, continue_message)
    return action


async def delete_session(
    db: AsyncSession, project: ResearchProject, settings: Settings, registry: RunnerRegistry
) -> None:
    if registry.is_active(project.id) or project.status in ACTIVE:
        raise ServiceError(409, "Stop the research before deleting its session.")
    agent_session = await project_repo.latest_session(db, project.id)
    if agent_session is None or agent_session.status == SessionStatus.DELETED:
        raise ServiceError(404, "No agent session to delete.")
    client = _client(settings)
    sid = agent_session.managed_agent_session_id
    try:
        # The session's status can lag the idle event slightly, so poll first.
        for _ in range(10):
            remote = await client.beta.sessions.retrieve(sid)
            if remote.status != "running":
                break
            await asyncio.sleep(0.3)
        else:
            raise ServiceError(409, "The agent session is still running. Stop it first.")
        await client.beta.sessions.delete(sid)
    except NotFoundError:
        logger.info("Session %s already gone remotely", sid)
    except ServiceError:
        raise
    except Exception as exc:
        raise ServiceError(502, f"Could not delete the agent session. {safe_error(exc)}") from exc

    agent_session.status = SessionStatus.DELETED
    project.agent_session_id = None
    await event_repo.add_event(
        db, project_id=project.id, agent_session_id=agent_session.id,
        event_type="app.session_deleted",
        summary="Agent session and its event history deleted from Anthropic",
    )


async def reattach_on_startup(db: AsyncSession, registry: RunnerRegistry, settings: Settings) -> int:
    """Re-attach runners to sessions that were active when the backend stopped."""
    projects = await project_repo.projects_with_status(db, list(ACTIVE))
    if not projects:
        return 0
    if not settings.managed_agents_configured():
        for p in projects:
            p.status = ProjectStatus.FAILED
            p.error_message = "Backend restarted without Managed Agents configuration."
        return 0
    count = 0
    for p in projects:
        latest = await project_repo.latest_session(db, p.id)
        if p.status == ProjectStatus.STARTING or latest is None:
            p.status = ProjectStatus.FAILED
            p.error_message = "The backend restarted while the session was being created. Start again."
            continue
        if registry.attach(p.id):
            count += 1
    await db.commit()
    return count


__all__ = [
    "ServiceError",
    "delete_session",
    "reattach_on_startup",
    "resume_research",
    "start_research",
    "stop_research",
]
