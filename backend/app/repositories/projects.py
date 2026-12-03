from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AgentSession, DentalClinic, ProjectStatus, ResearchProject


async def create_project(db: AsyncSession, **fields: object) -> ResearchProject:
    project = ResearchProject(**fields)
    db.add(project)
    await db.flush()
    await db.refresh(project)
    return project


async def get_project(db: AsyncSession, project_id: int, *, for_update: bool = False) -> ResearchProject | None:
    stmt = select(ResearchProject).where(ResearchProject.id == project_id)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_project_with_sessions(db: AsyncSession, project_id: int) -> ResearchProject | None:
    stmt = (
        select(ResearchProject)
        .where(ResearchProject.id == project_id)
        .options(selectinload(ResearchProject.sessions))
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_projects(
    db: AsyncSession, *, limit: int, offset: int, status: ProjectStatus | None = None
) -> tuple[Sequence[ResearchProject], int]:
    base = select(ResearchProject)
    if status is not None:
        base = base.where(ResearchProject.status == status)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (
        await db.execute(
            base.order_by(ResearchProject.created_at.desc(), ResearchProject.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return rows, total


async def clinic_counts_by_project(db: AsyncSession, project_ids: Sequence[int]) -> dict[int, int]:
    if not project_ids:
        return {}
    stmt = (
        select(DentalClinic.project_id, func.count())
        .where(DentalClinic.project_id.in_(project_ids))
        .group_by(DentalClinic.project_id)
    )
    return {pid: n for pid, n in (await db.execute(stmt)).all() if pid is not None}


async def latest_session(db: AsyncSession, project_id: int) -> AgentSession | None:
    stmt = (
        select(AgentSession)
        .where(AgentSession.research_project_id == project_id)
        .order_by(AgentSession.id.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_session_by_managed_id(db: AsyncSession, managed_id: str) -> AgentSession | None:
    stmt = select(AgentSession).where(AgentSession.managed_agent_session_id == managed_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def projects_with_status(db: AsyncSession, statuses: Sequence[ProjectStatus]) -> Sequence[ResearchProject]:
    stmt = select(ResearchProject).where(ResearchProject.status.in_(statuses))
    return (await db.execute(stmt)).scalars().all()
