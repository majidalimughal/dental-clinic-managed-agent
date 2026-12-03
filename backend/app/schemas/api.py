"""Public REST API request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import (
    ApprovalStatus,
    ProjectStatus,
    ResearchStatus,
    ServiceName,
    SessionStatus,
)
from app.schemas.agent_tools import _clean_text

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Message(BaseModel):
    message: str


# ---------------------------------------------------------------- auth


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str


# ---------------------------------------------------------------- research projects


def _clean(v: Any) -> Any:
    v = _clean_text(v)
    if isinstance(v, str) and any(c in v for c in "<>{}"):
        raise ValueError("must not contain < > { } characters")
    return v


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, max_length=200)
    country: str = Field(min_length=2, max_length=100)
    city: str = Field(min_length=1, max_length=150, description="City or target region")
    target_count: int = Field(ge=1, le=100)
    specialty: str | None = Field(default=None, max_length=150)
    preferred_services: list[ServiceName] = Field(default_factory=list, max_length=4)

    _v_text = field_validator("name", "country", "city", "specialty", mode="before")(_clean)

    @field_validator("preferred_services")
    @classmethod
    def _unique(cls, v: list[ServiceName]) -> list[ServiceName]:
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _default_name(self) -> ProjectCreate:
        if not self.name:
            self.name = f"{self.target_count} dental clinics in {self.city}, {self.country}"[:200]
        return self


class AgentSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    managed_agent_session_id: str
    status: SessionStatus
    last_event_id: str | None
    started_at: datetime
    completed_at: datetime | None
    error_message: str | None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    location: str
    country: str
    city: str
    target_count: int
    specialty: str | None
    preferred_services: list[str]
    status: ProjectStatus
    agent_session_id: str | None
    current_task: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    clinics_found: int = 0
    runner_attached: bool = False


class ProjectDetail(ProjectOut):
    sessions: list[AgentSessionOut] = []
    console_url: str | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    event_type: str
    summary: str
    payload: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------- clinics


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    observation: str
    why_it_matters: str | None
    evidence: str
    source_url: str | None
    confidence: float
    is_verified: bool
    recommended_service: str | None
    created_at: datetime


class RecommendedServiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    service_name: str
    explanation: str
    priority: int


class OutreachOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    clinic_id: int
    initial_subject: str
    subject_options: list[str]
    initial_email: str
    followup_one: str
    followup_two: str
    linkedin_message: str
    primary_service: str | None
    service_rationale: str | None
    approval_status: ApprovalStatus
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ClinicSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int | None
    business_name: str
    website: str | None
    city: str | None
    country: str | None
    lead_score: int | None
    research_confidence: float | None
    research_status: ResearchStatus
    primary_service: str | None = None
    created_at: datetime


class ClinicDetail(ClinicSummary):
    address: str | None
    phone: str | None
    public_email: str | None
    contact_url: str | None
    business_description: str | None
    opening_hours: str | None
    services_offered: list[str]
    source_urls: list[str]
    score_breakdown: dict[str, Any]
    opportunity_summary: str | None
    findings: list[FindingOut]
    recommended_services: list[RecommendedServiceOut]
    outreach_draft: OutreachOut | None
    updated_at: datetime


class OutreachUpdate(BaseModel):
    """Partial update of an outreach draft. Content edits reset approval to draft."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    initial_subject: str | None = Field(default=None, min_length=1, max_length=200)
    initial_email: str | None = Field(default=None, min_length=1, max_length=5000)
    followup_one: str | None = Field(default=None, min_length=1, max_length=5000)
    followup_two: str | None = Field(default=None, min_length=1, max_length=5000)
    linkedin_message: str | None = Field(default=None, min_length=1, max_length=300)
    approval_status: ApprovalStatus | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> OutreachUpdate:
        if not self.model_fields_set:
            raise ValueError("provide at least one field to update")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


# ---------------------------------------------------------------- dashboard


class DashboardStats(BaseModel):
    total_projects: int
    active_projects: int
    total_clinics: int
    qualified_prospects: int
    qualified_threshold: int
    average_lead_score: float | None
    voice_receptionist_opportunities: int
    website_improvement_opportunities: int
    chatbot_opportunities: int
    appointment_automation_opportunities: int
    drafts_awaiting_review: int
    recent_activity: list[EventOut]
