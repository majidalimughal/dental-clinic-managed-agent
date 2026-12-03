from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, DbDep
from app.models import ResearchStatus, ServiceName
from app.repositories import clinics as clinic_repo
from app.repositories.clinics import ClinicFilters
from app.schemas.api import ClinicDetail, ClinicSummary, OutreachOut, OutreachUpdate, Page
from app.services.outreach import apply_outreach_update

router = APIRouter(prefix="/clinics", tags=["clinics"])


def _primary_service(clinic: object) -> str | None:
    services = getattr(clinic, "recommended_services", None) or []
    primary = next((s for s in services if s.priority == 1), None)
    return primary.service_name if primary else None


@router.get("", response_model=Page[ClinicSummary])
async def list_clinics(
    db: DbDep,
    _: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str | None, Query(max_length=200)] = None,
    city: Annotated[str | None, Query(max_length=150)] = None,
    country: Annotated[str | None, Query(max_length=100)] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    max_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
    research_status: Annotated[ResearchStatus | None, Query()] = None,
    service: Annotated[ServiceName | None, Query(description="Primary recommended service")] = None,
    project_id: Annotated[int | None, Query(ge=1)] = None,
    sort: Annotated[Literal["lead_score", "created_at", "business_name", "research_confidence"], Query()] = "lead_score",
    order: Annotated[Literal["asc", "desc"], Query()] = "desc",
) -> Page[ClinicSummary]:
    filters = ClinicFilters(
        q=q or None,
        city=city or None,
        country=country or None,
        min_score=min_score,
        max_score=max_score,
        research_status=research_status,
        service=service.value if service else None,
        project_id=project_id,
        min_confidence=min_confidence,
    )
    rows, total = await clinic_repo.list_clinics(
        db, filters, limit=limit, offset=offset, sort=sort, descending=order == "desc"
    )
    items = []
    for c in rows:
        item = ClinicSummary.model_validate(c)
        item.primary_service = _primary_service(c)
        items.append(item)
    return Page[ClinicSummary](items=items, total=total, limit=limit, offset=offset)


@router.get("/{clinic_id}", response_model=ClinicDetail)
async def get_clinic(clinic_id: int, db: DbDep, _: CurrentUser) -> ClinicDetail:
    clinic = await clinic_repo.get_clinic_detail(db, clinic_id)
    if clinic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Clinic not found")
    detail = ClinicDetail.model_validate(clinic)
    detail.primary_service = _primary_service(clinic)
    return detail


@router.get("/{clinic_id}/outreach", response_model=OutreachOut)
async def get_outreach(clinic_id: int, db: DbDep, _: CurrentUser) -> OutreachOut:
    draft = await clinic_repo.get_outreach(db, clinic_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No outreach drafts for this clinic")
    return OutreachOut.model_validate(draft)


@router.patch("/{clinic_id}/outreach", response_model=OutreachOut)
async def update_outreach(clinic_id: int, body: OutreachUpdate, db: DbDep, _: CurrentUser) -> OutreachOut:
    draft = await clinic_repo.get_outreach(db, clinic_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No outreach drafts for this clinic")
    apply_outreach_update(draft, body)
    await db.flush()
    await db.refresh(draft)
    return OutreachOut.model_validate(draft)
