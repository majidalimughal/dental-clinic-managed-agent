"""SQLAlchemy ORM models."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    ApprovalStatus,
    FindingCategory,
    ProjectStatus,
    ResearchStatus,
    SessionStatus,
)


def _enum(cls: type[enum.Enum], name: str) -> SAEnum:
    # Stored as VARCHAR + CHECK constraint (portable, easy to migrate).
    return SAEnum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class ResearchProject(TimestampMixin, Base):
    __tablename__ = "research_projects"
    __table_args__ = (
        CheckConstraint("target_count BETWEEN 1 AND 100", name="target_count_range"),
        Index("ix_research_projects_status", "status"),
        Index("ix_research_projects_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(300), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    city: Mapped[str] = mapped_column(String(150), nullable=False)
    target_count: Mapped[int] = mapped_column(Integer, nullable=False)
    specialty: Mapped[str | None] = mapped_column(String(150))
    preferred_services: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, default=list, server_default=text("'{}'")
    )
    status: Mapped[ProjectStatus] = mapped_column(
        _enum(ProjectStatus, "project_status"), nullable=False, default=ProjectStatus.DRAFT
    )
    agent_session_id: Mapped[str | None] = mapped_column(String(128))
    current_task: Mapped[str | None] = mapped_column(String(500))
    error_message: Mapped[str | None] = mapped_column(Text)

    clinics: Mapped[list[DentalClinic]] = relationship(back_populates="project")
    sessions: Mapped[list[AgentSession]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="AgentSession.id"
    )


class AgentSession(Base):
    __tablename__ = "agent_sessions"
    __table_args__ = (Index("ix_agent_sessions_research_project_id", "research_project_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    research_project_id: Mapped[int] = mapped_column(
        ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False
    )
    managed_agent_session_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[SessionStatus] = mapped_column(
        _enum(SessionStatus, "session_status"), nullable=False, default=SessionStatus.CREATED
    )
    last_event_id: Mapped[str | None] = mapped_column(String(128))
    interrupt_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    project: Mapped[ResearchProject] = relationship(back_populates="sessions")


class DentalClinic(TimestampMixin, Base):
    __tablename__ = "dental_clinics"
    __table_args__ = (
        CheckConstraint("lead_score IS NULL OR lead_score BETWEEN 0 AND 100", name="lead_score_range"),
        CheckConstraint(
            "research_confidence IS NULL OR research_confidence BETWEEN 0 AND 1",
            name="confidence_range",
        ),
        # Same website domain can never be stored twice.
        Index(
            "uq_dental_clinics_normalized_domain",
            "normalized_domain",
            unique=True,
            postgresql_where=text("normalized_domain IS NOT NULL"),
        ),
        Index("ix_dental_clinics_lead_score", "lead_score"),
        Index("ix_dental_clinics_research_status", "research_status"),
        Index("ix_dental_clinics_city", "city"),
        Index("ix_dental_clinics_country", "country"),
        Index("ix_dental_clinics_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("research_projects.id", ondelete="SET NULL")
    )
    business_name: Mapped[str] = mapped_column(String(300), nullable=False)
    website: Mapped[str | None] = mapped_column(String(2048))
    normalized_domain: Mapped[str | None] = mapped_column(String(255))
    # normalised business name + city — unique business identity
    identity_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    address: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(150))
    country: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(50))
    public_email: Mapped[str | None] = mapped_column(String(320))
    contact_url: Mapped[str | None] = mapped_column(String(2048))
    business_description: Mapped[str | None] = mapped_column(Text)
    opening_hours: Mapped[str | None] = mapped_column(Text)
    services_offered: Mapped[list[str]] = mapped_column(
        ARRAY(String(200)), nullable=False, default=list, server_default=text("'{}'")
    )
    source_urls: Mapped[list[str]] = mapped_column(
        ARRAY(String(2048)), nullable=False, default=list, server_default=text("'{}'")
    )
    research_status: Mapped[ResearchStatus] = mapped_column(
        _enum(ResearchStatus, "research_status"), nullable=False, default=ResearchStatus.PENDING
    )
    lead_score: Mapped[int | None] = mapped_column(Integer)
    research_confidence: Mapped[float | None] = mapped_column(Float)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    opportunity_summary: Mapped[str | None] = mapped_column(Text)

    project: Mapped[ResearchProject | None] = relationship(back_populates="clinics")
    findings: Mapped[list[ResearchFinding]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan", order_by="ResearchFinding.id"
    )
    recommended_services: Mapped[list[RecommendedService]] = relationship(
        back_populates="clinic",
        cascade="all, delete-orphan",
        order_by="RecommendedService.priority",
    )
    outreach_draft: Mapped[OutreachDraft | None] = relationship(
        back_populates="clinic", cascade="all, delete-orphan", uselist=False
    )


class ResearchFinding(Base):
    __tablename__ = "research_findings"
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        Index("ix_research_findings_clinic_id", "clinic_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("dental_clinics.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[FindingCategory] = mapped_column(
        _enum(FindingCategory, "finding_category"), nullable=False
    )
    observation: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recommended_service: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    clinic: Mapped[DentalClinic] = relationship(back_populates="findings")


class RecommendedService(Base):
    __tablename__ = "recommended_services"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 10", name="priority_range"),
        Index("ix_recommended_services_clinic_id", "clinic_id"),
        Index("uq_recommended_services_clinic_service", "clinic_id", "service_name", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("dental_clinics.id", ondelete="CASCADE"), nullable=False
    )
    service_name: Mapped[str] = mapped_column(String(64), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    clinic: Mapped[DentalClinic] = relationship(back_populates="recommended_services")


class OutreachDraft(TimestampMixin, Base):
    __tablename__ = "outreach_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("dental_clinics.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    initial_subject: Mapped[str] = mapped_column(String(200), nullable=False)
    subject_options: Mapped[list[str]] = mapped_column(
        ARRAY(String(200)), nullable=False, default=list, server_default=text("'{}'")
    )
    initial_email: Mapped[str] = mapped_column(Text, nullable=False)
    followup_one: Mapped[str] = mapped_column(Text, nullable=False)
    followup_two: Mapped[str] = mapped_column(Text, nullable=False)
    linkedin_message: Mapped[str] = mapped_column(Text, nullable=False)
    primary_service: Mapped[str | None] = mapped_column(String(64))
    service_rationale: Mapped[str | None] = mapped_column(Text)
    approval_status: Mapped[ApprovalStatus] = mapped_column(
        _enum(ApprovalStatus, "approval_status"), nullable=False, default=ApprovalStatus.DRAFT
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    clinic: Mapped[DentalClinic] = relationship(back_populates="outreach_draft")


class ResearchEvent(Base):
    """Append-only log of agent events (redacted) — backs SSE replay and resume."""

    __tablename__ = "research_events"
    __table_args__ = (
        Index("ix_research_events_project_id_id", "project_id", "id"),
        Index(
            "uq_research_events_anthropic_event_id",
            "anthropic_event_id",
            unique=True,
            postgresql_where=text("anthropic_event_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False
    )
    agent_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_sessions.id", ondelete="SET NULL")
    )
    anthropic_event_id: Mapped[str | None] = mapped_column(String(128))
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
