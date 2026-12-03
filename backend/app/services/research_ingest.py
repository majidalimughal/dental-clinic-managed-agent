"""Applies validated agent tool calls to the database."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ApprovalStatus,
    DentalClinic,
    OutreachDraft,
    RecommendedService,
    ResearchFinding,
    ResearchStatus,
)
from app.repositories import clinics as clinic_repo
from app.schemas.agent_tools import CheckExistingClinicInput, SaveClinicResearchInput
from app.services.dedupe import build_identity_key, normalize_domain
from app.services.scoring import EvidenceRef, ProposedCategory, compute_lead_score

# Fewer source-backed findings than this marks the clinic as "partial" research.
MIN_SOURCED_FINDINGS_FOR_COMPLETE = 2


@dataclass(frozen=True)
class SaveResult:
    clinic_id: int
    created: bool
    lead_score: int
    research_confidence: float | None
    research_status: ResearchStatus
    outreach_preserved: bool


async def check_existing(db: AsyncSession, data: CheckExistingClinicInput) -> DentalClinic | None:
    return await clinic_repo.find_existing(
        db,
        normalized_domain=normalize_domain(data.website),
        identity_key=build_identity_key(data.business_name, data.city),
    )


def _apply_fields(clinic: DentalClinic, data: SaveClinicResearchInput, project_id: int | None) -> None:
    clinic.business_name = data.business_name
    # Never erase a known value with "unknown" on a re-save.
    clinic.website = data.website or clinic.website
    clinic.normalized_domain = normalize_domain(data.website) or clinic.normalized_domain
    clinic.address = data.address or clinic.address
    clinic.city = data.city
    clinic.country = data.country
    clinic.phone = data.phone or clinic.phone
    clinic.public_email = str(data.public_email) if data.public_email else clinic.public_email
    clinic.contact_url = data.contact_url or clinic.contact_url
    clinic.business_description = data.business_description or clinic.business_description
    clinic.opening_hours = data.opening_hours or clinic.opening_hours
    clinic.services_offered = list(data.services_offered) or list(clinic.services_offered or [])
    merged_sources = list(dict.fromkeys([*(clinic.source_urls or []), *data.source_urls]))
    clinic.source_urls = merged_sources[:60]
    clinic.opportunity_summary = data.opportunity_summary
    if clinic.project_id is None:
        clinic.project_id = project_id


async def save_clinic_research(
    db: AsyncSession, data: SaveClinicResearchInput, *, project_id: int | None
) -> SaveResult:
    """Create or merge a clinic and replace its research with the new submission.

    Runs inside a SAVEPOINT. If a concurrent insert wins the unique index, we
    retry once as an update.
    """
    for attempt in range(2):
        try:
            async with db.begin_nested():
                return await _save(db, data, project_id=project_id)
        except IntegrityError:
            if attempt == 1:
                raise
    raise AssertionError("unreachable")  # pragma: no cover


async def _save(db: AsyncSession, data: SaveClinicResearchInput, *, project_id: int | None) -> SaveResult:
    identity_key = build_identity_key(data.business_name, data.city)
    domain = normalize_domain(data.website)
    clinic = await clinic_repo.find_existing(db, normalized_domain=domain, identity_key=identity_key)
    created = clinic is None
    if clinic is None:
        clinic = DentalClinic(identity_key=identity_key, services_offered=[], source_urls=[], score_breakdown={})
        db.add(clinic)
        clinic.findings = []
        clinic.recommended_services = []
        clinic.outreach_draft = None
    _apply_fields(clinic, data, project_id)

    # --- findings (replaced by the latest research) ----------------------
    clinic.findings.clear()
    for f in data.findings:
        clinic.findings.append(
            ResearchFinding(
                category=f.category,
                observation=f.observation,
                why_it_matters=f.why_it_matters,
                evidence=f.evidence,
                source_url=f.source_url,
                confidence=f.confidence,
                is_verified=f.is_verified,
                recommended_service=f.recommended_service.value if f.recommended_service else None,
            )
        )

    # --- recommended services --------------------------------------------
    clinic.recommended_services.clear()
    await db.flush()  # delete old service rows before re-inserting (unique clinic+service)
    for s in sorted(data.recommended_services, key=lambda s: s.priority):
        clinic.recommended_services.append(
            RecommendedService(service_name=s.service_name.value, explanation=s.explanation, priority=s.priority)
        )

    # --- scoring (server-side, authoritative) ----------------------------
    evidence = [EvidenceRef(f.source_url, f.confidence, f.is_verified) for f in data.findings]
    proposals = {
        key: ProposedCategory(
            score=getattr(data.lead_score, key).score,
            reasons=list(getattr(data.lead_score, key).reasons),
            finding_indexes=list(getattr(data.lead_score, key).finding_indexes),
        )
        for key in type(data.lead_score).model_fields
    }
    result = compute_lead_score(proposals, evidence)
    clinic.lead_score = result.total
    clinic.research_confidence = result.research_confidence
    clinic.score_breakdown = result.breakdown()
    sourced = sum(1 for f in data.findings if f.source_url)
    clinic.research_status = (
        ResearchStatus.RESEARCHED if sourced >= MIN_SOURCED_FINDINGS_FOR_COMPLETE else ResearchStatus.PARTIAL
    )

    # --- outreach (never overwrite a human-approved draft) ---------------
    o = data.outreach
    draft = clinic.outreach_draft
    preserved = draft is not None and draft.approval_status == ApprovalStatus.APPROVED
    if not preserved:
        if draft is None:
            draft = OutreachDraft()
            clinic.outreach_draft = draft
        draft.initial_subject = o.subject_lines[0]
        draft.subject_options = list(o.subject_lines)
        draft.initial_email = o.initial_email
        draft.followup_one = o.followup_one
        draft.followup_two = o.followup_two
        draft.linkedin_message = o.linkedin_message
        draft.primary_service = o.primary_service.value
        draft.service_rationale = o.service_rationale
        draft.approval_status = ApprovalStatus.DRAFT
        draft.approved_at = None

    await db.flush()
    return SaveResult(
        clinic_id=clinic.id,
        created=created,
        lead_score=result.total,
        research_confidence=result.research_confidence,
        research_status=clinic.research_status,
        outreach_preserved=preserved,
    )
