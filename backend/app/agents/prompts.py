"""Builds the per-project research brief sent as the session's first user message.

Operator inputs are inserted as *data* inside clearly delimited fields. They
were already validated by the API schema, and they never contain secrets.
"""

from __future__ import annotations

from app.core.config import Settings
from app.models import ResearchProject


def _line(label: str, value: str | None) -> str:
    return f"- {label}: {value.strip() if value and value.strip() else 'not specified'}"


def build_research_brief(project: ResearchProject, settings: Settings) -> str:
    services = ", ".join(project.preferred_services) if project.preferred_services else None
    sender = settings.outreach_sender_name or None
    company = settings.outreach_company_name or None
    return "\n".join(
        [
            "New research task from the DentalReach operator.",
            "",
            "## Target",
            _line("Country", project.country),
            _line("City / region", project.city),
            _line("Location description", project.location),
            f"- Number of clinics to research and save: {project.target_count}",
            _line("Dental specialty focus", project.specialty),
            _line("Services to investigate first", services),
            "",
            "## Sender details for outreach drafts",
            _line("Sender name", sender),
            _line("Company name", company),
            _line("What we offer", settings.outreach_services_summary),
            "If the sender name or company is 'not specified', sign drafts with the "
            "placeholders [Your Name] and [Your Company] instead of inventing names.",
            "",
            "## Instructions",
            f"Find and research {project.target_count} real dental clinics in the target area, "
            "following your workflow. Call check_existing_clinic before researching each "
            "candidate, and save each clinic with save_clinic_research as soon as it is done. "
            "Use report_progress to keep the dashboard updated. When finished, call "
            "finish_research exactly once.",
        ]
    )


def build_continue_message(saved: int, target: int) -> str:
    remaining = max(target - saved, 0)
    return (
        f"Resuming the research task. {saved} of {target} clinics are already saved. "
        f"Continue the same workflow and research {remaining} more new clinics (use "
        "check_existing_clinic to skip ones already saved), then call finish_research."
    )
