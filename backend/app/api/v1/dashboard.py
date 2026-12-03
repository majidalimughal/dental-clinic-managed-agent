from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.models import (
    ApprovalStatus,
    DentalClinic,
    OutreachDraft,
    ProjectStatus,
    RecommendedService,
    ResearchProject,
    ServiceName,
)
from app.repositories import events as event_repo
from app.schemas.api import DashboardStats, EventOut

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

ACTIVE = [ProjectStatus.STARTING, ProjectStatus.RUNNING, ProjectStatus.STOPPING]
# Event types worth showing in "recent activity" (skip low-level noise).
ACTIVITY_TYPES = {
    "app.clinic_saved", "app.session_created", "app.research_finished", "app.stop_requested",
    "app.resumed", "app.run_completed", "app.run_failed", "app.run_stopped", "app.run_paused",
    "session.error",
}


async def _service_count(db: DbDep, service: ServiceName) -> int:
    stmt = select(func.count(func.distinct(RecommendedService.clinic_id))).where(
        RecommendedService.service_name == service.value
    )
    return (await db.execute(stmt)).scalar_one()


@router.get("/stats", response_model=DashboardStats)
async def stats(db: DbDep, settings: SettingsDep, _: CurrentUser) -> DashboardStats:
    total_projects = (await db.execute(select(func.count()).select_from(ResearchProject))).scalar_one()
    active = (
        await db.execute(select(func.count()).select_from(ResearchProject).where(ResearchProject.status.in_(ACTIVE)))
    ).scalar_one()
    total_clinics = (await db.execute(select(func.count()).select_from(DentalClinic))).scalar_one()
    threshold = settings.qualified_score_threshold
    qualified = (
        await db.execute(select(func.count()).select_from(DentalClinic).where(DentalClinic.lead_score >= threshold))
    ).scalar_one()
    avg = (await db.execute(select(func.avg(DentalClinic.lead_score)))).scalar_one()
    awaiting = (
        await db.execute(
            select(func.count()).select_from(OutreachDraft).where(OutreachDraft.approval_status == ApprovalStatus.DRAFT)
        )
    ).scalar_one()

    recent_rows = await event_repo.recent_events(db, limit=200)
    recent = [EventOut.model_validate(e) for e in recent_rows if e.event_type in ACTIVITY_TYPES][:12]

    return DashboardStats(
        total_projects=total_projects,
        active_projects=active,
        total_clinics=total_clinics,
        qualified_prospects=qualified,
        qualified_threshold=threshold,
        average_lead_score=round(float(avg), 1) if avg is not None else None,
        voice_receptionist_opportunities=await _service_count(db, ServiceName.AI_VOICE_RECEPTIONIST),
        website_improvement_opportunities=await _service_count(db, ServiceName.WEBSITE_AND_SEO),
        chatbot_opportunities=await _service_count(db, ServiceName.AI_WEBSITE_CHATBOT),
        appointment_automation_opportunities=await _service_count(db, ServiceName.APPOINTMENT_AUTOMATION),
        drafts_awaiting_review=awaiting,
        recent_activity=recent,
    )
