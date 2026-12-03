from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    DentalClinic,
    OutreachDraft,
    RecommendedService,
    ResearchFinding,
    ResearchStatus,
)


@dataclass(frozen=True)
class ClinicFilters:
    q: str | None = None
    city: str | None = None
    country: str | None = None
    min_score: int | None = None
    max_score: int | None = None
    research_status: ResearchStatus | None = None
    service: str | None = None
    project_id: int | None = None
    min_confidence: float | None = None


SORTABLE = {
    "lead_score": DentalClinic.lead_score,
    "created_at": DentalClinic.created_at,
    "business_name": DentalClinic.business_name,
    "research_confidence": DentalClinic.research_confidence,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_filters(stmt: Select, f: ClinicFilters) -> Select:
    conds = []
    if f.q:
        like = f"%{_escape_like(f.q.strip())}%"
        conds.append(
            or_(
                DentalClinic.business_name.ilike(like, escape="\\"),
                DentalClinic.website.ilike(like, escape="\\"),
                DentalClinic.address.ilike(like, escape="\\"),
                DentalClinic.city.ilike(like, escape="\\"),
            )
        )
    if f.city:
        conds.append(func.lower(DentalClinic.city) == f.city.strip().lower())
    if f.country:
        conds.append(func.lower(DentalClinic.country) == f.country.strip().lower())
    if f.min_score is not None:
        conds.append(DentalClinic.lead_score >= f.min_score)
    if f.max_score is not None:
        conds.append(DentalClinic.lead_score <= f.max_score)
    if f.research_status is not None:
        conds.append(DentalClinic.research_status == f.research_status)
    if f.project_id is not None:
        conds.append(DentalClinic.project_id == f.project_id)
    if f.min_confidence is not None:
        conds.append(DentalClinic.research_confidence >= f.min_confidence)
    if f.service:
        conds.append(
            exists().where(
                and_(
                    RecommendedService.clinic_id == DentalClinic.id,
                    RecommendedService.service_name == f.service,
                    RecommendedService.priority == 1,
                )
            )
        )
    return stmt.where(*conds) if conds else stmt


async def list_clinics(
    db: AsyncSession,
    filters: ClinicFilters,
    *,
    limit: int,
    offset: int,
    sort: str = "lead_score",
    descending: bool = True,
) -> tuple[Sequence[DentalClinic], int]:
    base = _apply_filters(select(DentalClinic), filters)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    col = SORTABLE.get(sort, DentalClinic.lead_score)
    order = col.desc().nulls_last() if descending else col.asc().nulls_last()
    stmt = (
        base.options(selectinload(DentalClinic.recommended_services))
        .order_by(order, DentalClinic.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await db.execute(stmt)).scalars().all(), total


async def get_clinic_detail(db: AsyncSession, clinic_id: int) -> DentalClinic | None:
    stmt = (
        select(DentalClinic)
        .where(DentalClinic.id == clinic_id)
        .options(
            selectinload(DentalClinic.findings),
            selectinload(DentalClinic.recommended_services),
            selectinload(DentalClinic.outreach_draft),
        )
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def find_existing(
    db: AsyncSession, *, normalized_domain: str | None, identity_key: str
) -> DentalClinic | None:
    conds = [DentalClinic.identity_key == identity_key]
    if normalized_domain:
        conds.append(DentalClinic.normalized_domain == normalized_domain)
    stmt = (
        select(DentalClinic)
        .where(or_(*conds))
        .options(
            selectinload(DentalClinic.findings),
            selectinload(DentalClinic.recommended_services),
            selectinload(DentalClinic.outreach_draft),
        )
        .order_by(DentalClinic.id)
        .limit(1)
        .with_for_update()
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_outreach(db: AsyncSession, clinic_id: int) -> OutreachDraft | None:
    stmt = select(OutreachDraft).where(OutreachDraft.clinic_id == clinic_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def count_for_project(db: AsyncSession, project_id: int) -> int:
    stmt = select(func.count()).select_from(DentalClinic).where(DentalClinic.project_id == project_id)
    return (await db.execute(stmt)).scalar_one()


__all__ = [
    "ClinicFilters",
    "ResearchFinding",
    "count_for_project",
    "find_existing",
    "get_clinic_detail",
    "get_outreach",
    "list_clinics",
]
