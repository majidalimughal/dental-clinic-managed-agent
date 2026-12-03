from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ResearchEvent


async def add_event(
    db: AsyncSession,
    *,
    project_id: int,
    event_type: str,
    summary: str,
    payload: dict[str, Any] | None = None,
    agent_session_id: int | None = None,
    anthropic_event_id: str | None = None,
) -> ResearchEvent | None:
    """Insert an event. Returns ``None`` if this Anthropic event was already stored."""
    stmt = (
        insert(ResearchEvent)
        .values(
            project_id=project_id,
            agent_session_id=agent_session_id,
            anthropic_event_id=anthropic_event_id,
            event_type=event_type,
            summary=summary,
            payload=payload or {},
        )
        .on_conflict_do_nothing(
            index_elements=["anthropic_event_id"],
            index_where=ResearchEvent.anthropic_event_id.isnot(None),
        )
        .returning(ResearchEvent)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def events_after(
    db: AsyncSession, project_id: int, after_id: int, limit: int = 500
) -> Sequence[ResearchEvent]:
    stmt = (
        select(ResearchEvent)
        .where(ResearchEvent.project_id == project_id, ResearchEvent.id > after_id)
        .order_by(ResearchEvent.id)
        .limit(limit)
    )
    return (await db.execute(stmt)).scalars().all()


async def seen_anthropic_event_ids(db: AsyncSession, agent_session_id: int) -> set[str]:
    stmt = select(ResearchEvent.anthropic_event_id).where(
        ResearchEvent.agent_session_id == agent_session_id,
        ResearchEvent.anthropic_event_id.isnot(None),
    )
    return {row for row in (await db.execute(stmt)).scalars().all() if row}


async def recent_events(db: AsyncSession, limit: int = 20) -> Sequence[ResearchEvent]:
    stmt = select(ResearchEvent).order_by(ResearchEvent.id.desc()).limit(limit)
    return (await db.execute(stmt)).scalars().all()
