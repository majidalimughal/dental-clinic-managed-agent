"""Initial schema: projects, sessions, clinics, findings, services, outreach, events, users.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROJECT_STATUS = ("draft", "starting", "running", "stopping", "stopped", "completed", "paused", "failed")
SESSION_STATUS = ("created", "running", "idle", "interrupted", "completed", "budget_reached", "failed", "terminated", "deleted")
RESEARCH_STATUS = ("pending", "researched", "partial", "failed")
APPROVAL_STATUS = ("draft", "approved", "rejected")
FINDING_CATEGORY = (
    "website_quality", "mobile_usability", "navigation", "contact_accessibility", "booking", "after_hours",
    "performance", "enquiry", "chat", "seo", "business_info", "other",
)


def _enum(values: tuple[str, ...], name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )

    op.create_table(
        "research_projects",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=300), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("city", sa.String(length=150), nullable=False),
        sa.Column("target_count", sa.Integer(), nullable=False),
        sa.Column("specialty", sa.String(length=150), nullable=True),
        sa.Column("preferred_services", postgresql.ARRAY(sa.String(length=64)), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("status", _enum(PROJECT_STATUS, "project_status"), nullable=False),
        sa.Column("agent_session_id", sa.String(length=128), nullable=True),
        sa.Column("current_task", sa.String(length=500), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("target_count BETWEEN 1 AND 100", name=op.f("ck_research_projects_target_count_range")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_projects")),
    )
    op.create_index("ix_research_projects_status", "research_projects", ["status"])
    op.create_index("ix_research_projects_created_at", "research_projects", ["created_at"])

    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("research_project_id", sa.Integer(), nullable=False),
        sa.Column("managed_agent_session_id", sa.String(length=128), nullable=False),
        sa.Column("status", _enum(SESSION_STATUS, "session_status"), nullable=False),
        sa.Column("last_event_id", sa.String(length=128), nullable=True),
        sa.Column("interrupt_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["research_project_id"], ["research_projects.id"],
            name=op.f("fk_agent_sessions_research_project_id_research_projects"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_sessions")),
        sa.UniqueConstraint("managed_agent_session_id", name=op.f("uq_agent_sessions_managed_agent_session_id")),
    )
    op.create_index("ix_agent_sessions_research_project_id", "agent_sessions", ["research_project_id"])

    op.create_table(
        "dental_clinics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("business_name", sa.String(length=300), nullable=False),
        sa.Column("website", sa.String(length=2048), nullable=True),
        sa.Column("normalized_domain", sa.String(length=255), nullable=True),
        sa.Column("identity_key", sa.String(length=500), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("city", sa.String(length=150), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("public_email", sa.String(length=320), nullable=True),
        sa.Column("contact_url", sa.String(length=2048), nullable=True),
        sa.Column("business_description", sa.Text(), nullable=True),
        sa.Column("opening_hours", sa.Text(), nullable=True),
        sa.Column("services_offered", postgresql.ARRAY(sa.String(length=200)), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("source_urls", postgresql.ARRAY(sa.String(length=2048)), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("research_status", _enum(RESEARCH_STATUS, "research_status"), nullable=False),
        sa.Column("lead_score", sa.Integer(), nullable=True),
        sa.Column("research_confidence", sa.Float(), nullable=True),
        sa.Column("score_breakdown", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("opportunity_summary", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("lead_score IS NULL OR lead_score BETWEEN 0 AND 100", name=op.f("ck_dental_clinics_lead_score_range")),
        sa.CheckConstraint(
            "research_confidence IS NULL OR research_confidence BETWEEN 0 AND 1", name=op.f("ck_dental_clinics_confidence_range")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["research_projects.id"],
            name=op.f("fk_dental_clinics_project_id_research_projects"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dental_clinics")),
        sa.UniqueConstraint("identity_key", name=op.f("uq_dental_clinics_identity_key")),
    )
    op.create_index(
        "uq_dental_clinics_normalized_domain", "dental_clinics", ["normalized_domain"],
        unique=True, postgresql_where=sa.text("normalized_domain IS NOT NULL"),
    )
    op.create_index("ix_dental_clinics_lead_score", "dental_clinics", ["lead_score"])
    op.create_index("ix_dental_clinics_research_status", "dental_clinics", ["research_status"])
    op.create_index("ix_dental_clinics_city", "dental_clinics", ["city"])
    op.create_index("ix_dental_clinics_country", "dental_clinics", ["country"])
    op.create_index("ix_dental_clinics_project_id", "dental_clinics", ["project_id"])

    op.create_table(
        "research_findings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("category", _enum(FINDING_CATEGORY, "finding_category"), nullable=False),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("why_it_matters", sa.Text(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("recommended_service", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1", name=op.f("ck_research_findings_confidence_range")),
        sa.ForeignKeyConstraint(
            ["clinic_id"], ["dental_clinics.id"],
            name=op.f("fk_research_findings_clinic_id_dental_clinics"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_findings")),
    )
    op.create_index("ix_research_findings_clinic_id", "research_findings", ["clinic_id"])

    op.create_table(
        "recommended_services",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("service_name", sa.String(length=64), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("priority BETWEEN 1 AND 10", name=op.f("ck_recommended_services_priority_range")),
        sa.ForeignKeyConstraint(
            ["clinic_id"], ["dental_clinics.id"],
            name=op.f("fk_recommended_services_clinic_id_dental_clinics"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recommended_services")),
    )
    op.create_index("ix_recommended_services_clinic_id", "recommended_services", ["clinic_id"])
    op.create_index(
        "uq_recommended_services_clinic_service", "recommended_services", ["clinic_id", "service_name"], unique=True
    )

    op.create_table(
        "outreach_drafts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("initial_subject", sa.String(length=200), nullable=False),
        sa.Column("subject_options", postgresql.ARRAY(sa.String(length=200)), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("initial_email", sa.Text(), nullable=False),
        sa.Column("followup_one", sa.Text(), nullable=False),
        sa.Column("followup_two", sa.Text(), nullable=False),
        sa.Column("linkedin_message", sa.Text(), nullable=False),
        sa.Column("primary_service", sa.String(length=64), nullable=True),
        sa.Column("service_rationale", sa.Text(), nullable=True),
        sa.Column("approval_status", _enum(APPROVAL_STATUS, "approval_status"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["clinic_id"], ["dental_clinics.id"],
            name=op.f("fk_outreach_drafts_clinic_id_dental_clinics"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outreach_drafts")),
        sa.UniqueConstraint("clinic_id", name=op.f("uq_outreach_drafts_clinic_id")),
    )

    op.create_table(
        "research_events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("agent_session_id", sa.Integer(), nullable=True),
        sa.Column("anthropic_event_id", sa.String(length=128), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["agent_session_id"], ["agent_sessions.id"],
            name=op.f("fk_research_events_agent_session_id_agent_sessions"), ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["research_projects.id"],
            name=op.f("fk_research_events_project_id_research_projects"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_events")),
    )
    op.create_index("ix_research_events_project_id_id", "research_events", ["project_id", "id"])
    op.create_index(
        "uq_research_events_anthropic_event_id", "research_events", ["anthropic_event_id"],
        unique=True, postgresql_where=sa.text("anthropic_event_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("research_events")
    op.drop_table("outreach_drafts")
    op.drop_table("recommended_services")
    op.drop_table("research_findings")
    op.drop_table("dental_clinics")
    op.drop_table("agent_sessions")
    op.drop_table("research_projects")
    op.drop_table("users")
