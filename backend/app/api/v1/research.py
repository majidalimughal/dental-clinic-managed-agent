from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from sse_starlette import EventSourceResponse

from app.agents import definitions as defs
from app.agents.broadcaster import broadcaster
from app.api.deps import CurrentUser, DbDep, RegistryDep, SettingsDep, StreamUser
from app.db.session import session_scope
from app.models import ProjectStatus, ResearchProject
from app.repositories import clinics as clinic_repo
from app.repositories import events as event_repo
from app.repositories import projects as project_repo
from app.schemas.api import EventOut, Message, Page, ProjectCreate, ProjectDetail, ProjectOut
from app.services import research_control
from app.services.research_control import ServiceError

router = APIRouter(prefix="/research/projects", tags=["research"])

SSE_WAIT_SECONDS = 10.0
SSE_BATCH = 200


def _raise(exc: ServiceError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _project_out(p: ResearchProject, clinics_found: int, attached: bool) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    out.clinics_found = clinics_found
    out.runner_attached = attached
    return out


async def _load(db: DbDep, project_id: int) -> ResearchProject:
    project = await project_repo.get_project(db, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(body: ProjectCreate, db: DbDep, _: CurrentUser) -> ProjectOut:
    project = await project_repo.create_project(
        db,
        name=body.name,
        location=f"{body.city}, {body.country}",
        country=body.country,
        city=body.city,
        target_count=body.target_count,
        specialty=body.specialty,
        preferred_services=[s.value for s in body.preferred_services],
        status=ProjectStatus.DRAFT,
    )
    return _project_out(project, 0, False)


@router.get("", response_model=Page[ProjectOut])
async def list_projects(
    db: DbDep,
    registry: RegistryDep,
    _: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
) -> Page[ProjectOut]:
    rows, total = await project_repo.list_projects(db, limit=limit, offset=offset, status=status_filter)
    counts = await project_repo.clinic_counts_by_project(db, [p.id for p in rows])
    items = [_project_out(p, counts.get(p.id, 0), registry.is_active(p.id)) for p in rows]
    return Page[ProjectOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectDetail)
async def get_project(project_id: int, db: DbDep, registry: RegistryDep, settings: SettingsDep, _: CurrentUser) -> ProjectDetail:
    project = await project_repo.get_project_with_sessions(db, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    count = await clinic_repo.count_for_project(db, project_id)
    detail = ProjectDetail.model_validate(project)
    detail.clinics_found = count
    detail.runner_attached = registry.is_active(project_id)
    if project.agent_session_id:
        detail.console_url = defs.console_session_url(settings, project.agent_session_id)
    return detail


@router.post("/{project_id}/start", response_model=Message, status_code=status.HTTP_202_ACCEPTED)
async def start_project(project_id: int, db: DbDep, registry: RegistryDep, settings: SettingsDep, _: CurrentUser) -> Message:
    project = await project_repo.get_project(db, project_id, for_update=True)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        await research_control.start_research(db, project, settings, registry)
    except ServiceError as exc:
        _raise(exc)
    return Message(message="Research started")


@router.post("/{project_id}/stop", response_model=Message, status_code=status.HTTP_202_ACCEPTED)
async def stop_project(project_id: int, db: DbDep, registry: RegistryDep, settings: SettingsDep, _: CurrentUser) -> Message:
    project = await project_repo.get_project(db, project_id, for_update=True)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        await research_control.stop_research(db, project, settings, registry)
    except ServiceError as exc:
        _raise(exc)
    return Message(message="Stop requested. The agent will stop at the next safe point.")


@router.post("/{project_id}/resume", response_model=Message, status_code=status.HTTP_202_ACCEPTED)
async def resume_project(project_id: int, db: DbDep, registry: RegistryDep, settings: SettingsDep, _: CurrentUser) -> Message:
    project = await project_repo.get_project(db, project_id, for_update=True)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        action = await research_control.resume_research(db, project, settings, registry)
    except ServiceError as exc:
        _raise(exc)
    return Message(message=action)


@router.delete("/{project_id}/session", response_model=Message)
async def delete_project_session(project_id: int, db: DbDep, registry: RegistryDep, settings: SettingsDep, _: CurrentUser) -> Message:
    project = await project_repo.get_project(db, project_id, for_update=True)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        await research_control.delete_session(db, project, settings, registry)
    except ServiceError as exc:
        _raise(exc)
    return Message(message="Agent session deleted. Saved clinics and drafts are kept.")


@router.get("/{project_id}/events/history", response_model=list[EventOut])
async def event_history(
    project_id: int,
    db: DbDep,
    _: CurrentUser,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[EventOut]:
    await _load(db, project_id)
    rows = await event_repo.events_after(db, project_id, after, limit)
    return [EventOut.model_validate(r) for r in rows]


def _snapshot(project: ResearchProject, clinics_found: int, attached: bool) -> dict[str, Any]:
    return {
        "status": project.status.value,
        "current_task": project.current_task,
        "error_message": project.error_message,
        "clinics_found": clinics_found,
        "target_count": project.target_count,
        "runner_attached": attached,
    }


@router.get("/{project_id}/events")
async def stream_events(
    project_id: int,
    request: Request,
    registry: RegistryDep,
    _: StreamUser,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    after: Annotated[int, Query(ge=0)] = 0,
) -> EventSourceResponse:
    """Server-Sent Events stream of real agent events for a project.

    Replays stored events after ``Last-Event-ID`` (or ``?after=``), then tails
    new ones. Each ``agent_event`` carries a stored event, and each ``status``
    carries the project's current status snapshot.
    """
    async with session_scope() as s:
        if await project_repo.get_project(s, project_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    start_after = after
    if last_event_id and last_event_id.isdigit():
        start_after = max(start_after, int(last_event_id))

    async def generator() -> AsyncIterator[dict[str, str]]:
        cursor = start_after
        last_snapshot: dict[str, Any] | None = None
        while True:
            if await request.is_disconnected():
                return
            async with session_scope() as s:
                rows = await event_repo.events_after(s, project_id, cursor, SSE_BATCH)
                project = await project_repo.get_project(s, project_id)
                if project is None:
                    yield {"event": "error", "data": json.dumps({"message": "Project deleted"})}
                    return
                count = await clinic_repo.count_for_project(s, project_id)
                snapshot = _snapshot(project, count, registry.is_active(project_id))
            for row in rows:
                cursor = row.id
                yield {
                    "id": str(row.id),
                    "event": "agent_event",
                    "data": EventOut.model_validate(row).model_dump_json(),
                }
            if snapshot != last_snapshot:
                last_snapshot = snapshot
                yield {"event": "status", "data": json.dumps(snapshot)}
            if len(rows) < SSE_BATCH:
                await broadcaster.wait(project_id, SSE_WAIT_SECONDS)

    return EventSourceResponse(generator(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
