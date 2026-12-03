"""Persistence, deduplication and scoring of agent submissions (PostgreSQL)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ApprovalStatus,
    DentalClinic,
    ProjectStatus,
    RecommendedService,
    ResearchFinding,
    ResearchProject,
    ResearchStatus,
)
from app.schemas.agent_tools import CheckExistingClinicInput, SaveClinicResearchInput
from app.services import research_ingest
from tests.payloads import clinic_payload


async def _project(db: AsyncSession) -> ResearchProject:
    p = ResearchProject(name="t", location="London, UK", country="UK", city="London", target_count=5,
                        status=ProjectStatus.RUNNING, preferred_services=[])
    db.add(p)
    await db.flush()
    return p


async def _count(db: AsyncSession, model) -> int:  # type: ignore[no-untyped-def]
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_save_creates_clinic_with_findings_services_outreach(db: AsyncSession) -> None:
    project = await _project(db)
    data = SaveClinicResearchInput.model_validate(clinic_payload())
    result = await research_ingest.save_clinic_research(db, data, project_id=project.id)
    await db.commit()

    assert result.created is True
    clinic = await db.get(DentalClinic, result.clinic_id)
    assert clinic is not None
    assert clinic.normalized_domain == "brightsmile-dental.co.uk"
    assert clinic.project_id == project.id
    assert clinic.lead_score == result.lead_score and 0 <= result.lead_score <= 100
    assert clinic.score_breakdown["total"] == result.lead_score
    assert clinic.research_status == ResearchStatus.RESEARCHED
    assert await _count(db, ResearchFinding) == 3
    assert await _count(db, RecommendedService) == 2
    await db.refresh(clinic, ["outreach_draft"])
    assert clinic.outreach_draft is not None
    assert clinic.outreach_draft.approval_status == ApprovalStatus.DRAFT
    assert clinic.outreach_draft.initial_subject == "Booking calls at Bright Smile"


async def test_duplicate_by_domain_variant_is_merged(db: AsyncSession) -> None:
    project = await _project(db)
    first = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload()), project_id=project.id
    )
    # Same domain, different spelling of URL and slightly different name.
    second_payload = clinic_payload(business_name="Bright Smile Dental Clinic", website="http://BRIGHTSMILE-DENTAL.co.uk/home")
    second = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(second_payload), project_id=project.id
    )
    await db.commit()
    assert second.created is False and second.clinic_id == first.clinic_id
    assert await _count(db, DentalClinic) == 1
    assert await _count(db, ResearchFinding) == 3  # replaced, not appended


async def test_duplicate_by_name_and_city_without_website(db: AsyncSession) -> None:
    project = await _project(db)
    a = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload(website=None)), project_id=project.id
    )
    b = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload(business_name="THE Bright Smile Dental Ltd", website=None)),
        project_id=project.id,
    )
    await db.commit()
    assert a.clinic_id == b.clinic_id
    assert await _count(db, DentalClinic) == 1


async def test_same_name_different_city_is_distinct(db: AsyncSession) -> None:
    project = await _project(db)
    await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload(website=None)), project_id=project.id
    )
    await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload(website=None, city="Leeds")), project_id=project.id
    )
    await db.commit()
    assert await _count(db, DentalClinic) == 2


async def test_check_existing(db: AsyncSession) -> None:
    project = await _project(db)
    await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload()), project_id=project.id
    )
    await db.commit()
    found = await research_ingest.check_existing(
        db, CheckExistingClinicInput(business_name="Other name", website="https://brightsmile-dental.co.uk")
    )
    assert found is not None
    missing = await research_ingest.check_existing(db, CheckExistingClinicInput(business_name="Unknown Dental", city="London"))
    assert missing is None


async def test_approved_outreach_is_never_overwritten(db: AsyncSession) -> None:
    project = await _project(db)
    r = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload()), project_id=project.id
    )
    clinic = await db.get(DentalClinic, r.clinic_id)
    await db.refresh(clinic, ["outreach_draft"])
    clinic.outreach_draft.approval_status = ApprovalStatus.APPROVED
    clinic.outreach_draft.initial_email = "Human-edited approved email"
    await db.commit()

    again = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload()), project_id=project.id
    )
    await db.commit()
    assert again.outreach_preserved is True
    await db.refresh(clinic, ["outreach_draft"])
    assert clinic.outreach_draft.initial_email == "Human-edited approved email"
    assert clinic.outreach_draft.approval_status == ApprovalStatus.APPROVED


async def test_resave_keeps_known_contact_details(db: AsyncSession) -> None:
    project = await _project(db)
    r = await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload()), project_id=project.id
    )
    await research_ingest.save_clinic_research(
        db, SaveClinicResearchInput.model_validate(clinic_payload(phone=None, public_email=None)), project_id=project.id
    )
    await db.commit()
    clinic = await db.get(DentalClinic, r.clinic_id)
    await db.refresh(clinic)
    assert clinic.phone == "+44 20 7946 0000"
    assert clinic.public_email == "hello@brightsmile-dental.co.uk"


async def test_unique_constraints_enforced_at_db_level(db: AsyncSession) -> None:
    db.add(DentalClinic(business_name="A", identity_key="a|london", normalized_domain="dup.co.uk"))
    await db.flush()
    db.add(DentalClinic(business_name="B", identity_key="b|london", normalized_domain="dup.co.uk"))
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


async def test_db_check_constraints(db: AsyncSession) -> None:
    db.add(DentalClinic(business_name="A", identity_key="x|y", lead_score=150))
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()
