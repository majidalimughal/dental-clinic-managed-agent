"""Input schemas for the agent's custom tools.

These models are the single source of truth: they validate everything the
agent submits (agent output is untrusted), and ``tool_input_schema()`` turns
them into the JSON Schemas registered on the Managed Agent.
"""

from __future__ import annotations

import copy
import re
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.core.url_safety import UnsafeURLError, validate_public_url
from app.models.enums import FindingCategory, ServiceName

# ---------------------------------------------------------------------------
# Reusable field types
# ---------------------------------------------------------------------------

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Patterns that indicate personal/health data, which we never store. Kept
# narrow on purpose: dental *service* descriptions (e.g. "root canal
# treatment") are fine; identifiers and records about individuals are not.
_PHI_PATTERNS = [
    re.compile(r"(?i)\b(date of birth|d\.?o\.?b\.?\s*[:\-])"),
    re.compile(r"(?i)\bNHS\s*(number|no\.?)\s*[:#]?\s*\d"),
    re.compile(r"(?i)\b(medical|patient|dental)\s+records?\s+(of|for)\s+[A-Z]"),
    re.compile(r"(?i)\bpatient\s+(name|id)\s*[:#]"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # US SSN
]


def _clean_text(value: Any) -> Any:
    if isinstance(value, str):
        value = _CONTROL_CHARS.sub("", value).strip()
        for pattern in _PHI_PATTERNS:
            if pattern.search(value):
                raise ValueError(
                    "Text appears to contain personal or health information about an "
                    "individual. Only public business information may be submitted."
                )
    return value


def _empty_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _url(value: Any) -> Any:
    if value is None:
        return None
    try:
        return validate_public_url(value)
    except UnsafeURLError as exc:
        raise ValueError(f"Invalid URL {str(value)[:120]!r}: {exc}") from exc


def _phone(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("phone must be a string")
    if not re.fullmatch(r"[+0-9 ().\-/]{6,40}", value.strip()):
        raise ValueError("phone may contain only digits, spaces and + ( ) . - /")
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        raise ValueError("phone must contain 7-15 digits")
    return re.sub(r"\s+", " ", value.strip())


Text = Annotated[str, BeforeValidator(_clean_text)]
OptText = Annotated[str | None, BeforeValidator(_empty_to_none), BeforeValidator(_clean_text)]
PublicURL = Annotated[str, BeforeValidator(_url)]
OptPublicURL = Annotated[str | None, BeforeValidator(_url), BeforeValidator(_empty_to_none)]
OptPhone = Annotated[str | None, BeforeValidator(_phone), BeforeValidator(_empty_to_none)]
OptEmail = Annotated[EmailStr | None, BeforeValidator(_empty_to_none)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# check_existing_clinic
# ---------------------------------------------------------------------------


class CheckExistingClinicInput(_Strict):
    """Check whether a clinic is already stored, before researching it."""

    business_name: Text = Field(min_length=1, max_length=300, description="Clinic's business name.")
    city: OptText = Field(default=None, max_length=150, description="City of the clinic.")
    website: OptPublicURL = Field(default=None, description="Clinic website URL, if known.")


# ---------------------------------------------------------------------------
# report_progress
# ---------------------------------------------------------------------------


class ReportProgressInput(_Strict):
    """Send a short status line to the operator's live dashboard."""

    stage: Literal[
        "discovering", "deduplicating", "researching", "scoring", "writing_outreach", "saving", "other"
    ] = Field(description="Current stage of the research workflow.")
    message: Text = Field(min_length=1, max_length=300, description="One short status sentence.")
    clinic_name: OptText = Field(default=None, max_length=300, description="Clinic being worked on, if any.")


# ---------------------------------------------------------------------------
# save_clinic_research
# ---------------------------------------------------------------------------


class FindingInput(_Strict):
    category: FindingCategory = Field(description="Area the finding relates to.")
    observation: Text = Field(min_length=5, max_length=1000, description="What was observed.")
    why_it_matters: Text = Field(min_length=5, max_length=1000, description="Why it matters for patient enquiries/bookings.")
    evidence: Text = Field(
        min_length=5,
        max_length=1500,
        description="Supporting evidence: a short quote or concrete description of what the page shows.",
    )
    source_url: OptPublicURL = Field(default=None, description="URL of the page the evidence came from.")
    confidence: float = Field(ge=0, le=1, description="0-1. 0.9+ quoted fact, 0.6-0.8 clear observation, <=0.5 inference.")
    is_verified: bool = Field(description="True only if directly observed (not inferred).")
    recommended_service: ServiceName | None = Field(default=None, description="Service this finding supports, if any.")

    @model_validator(mode="after")
    def _verified_needs_source(self) -> FindingInput:
        if self.is_verified and not self.source_url:
            raise ValueError("a finding with is_verified=true must include source_url")
        return self


class ServiceRecommendationInput(_Strict):
    service_name: ServiceName
    explanation: Text = Field(min_length=10, max_length=1500, description="Why this service is relevant, tied to findings.")
    priority: int = Field(ge=1, le=4, description="1 = primary recommendation.")


class CategoryScoreInput(_Strict):
    score: float = Field(description="Proposed points for this category (0..category max).")
    reasons: list[Text] = Field(min_length=1, max_length=3, description="1-3 short reasons.")
    finding_indexes: list[int] = Field(
        default_factory=list, max_length=30, description="Zero-based indexes into `findings` that support this score."
    )

    @field_validator("reasons")
    @classmethod
    def _reason_len(cls, v: list[str]) -> list[str]:
        for r in v:
            if not 3 <= len(r) <= 500:
                raise ValueError("each reason must be 3-500 characters")
        return v


class LeadScoreInput(_Strict):
    website_quality: CategoryScoreInput = Field(description="Max 20.")
    booking_experience: CategoryScoreInput = Field(description="Max 25.")
    enquiry_accessibility: CategoryScoreInput = Field(description="Max 20.")
    ai_automation_opportunity: CategoryScoreInput = Field(description="Max 25.")
    public_information: CategoryScoreInput = Field(description="Max 10.")


class OutreachInput(_Strict):
    subject_lines: list[Text] = Field(min_length=2, max_length=3, description="2-3 subject line options for the initial email.")
    initial_email: Text = Field(min_length=200, max_length=2000, description="Initial outreach email body.")
    followup_one: Text = Field(min_length=80, max_length=1200, description="Follow-up to send after 3 days.")
    followup_two: Text = Field(
        min_length=80, max_length=1200,
        description="Final follow-up after another 4 days, politely asking if the recipient is the right person.",
    )
    linkedin_message: Text = Field(min_length=20, max_length=300, description="LinkedIn connection note (<=280 chars preferred).")
    primary_service: ServiceName = Field(description="Must match the priority-1 recommended service.")
    service_rationale: Text = Field(min_length=20, max_length=1500, description="Why the primary service is relevant to this clinic.")

    @field_validator("subject_lines")
    @classmethod
    def _subjects(cls, v: list[str]) -> list[str]:
        for s in v:
            if not 3 <= len(s) <= 150:
                raise ValueError("each subject line must be 3-150 characters")
        if len({s.lower() for s in v}) != len(v):
            raise ValueError("subject lines must be distinct")
        return v


class SaveClinicResearchInput(_Strict):
    """Submit one fully researched clinic."""

    business_name: Text = Field(min_length=1, max_length=300)
    website: OptPublicURL = Field(default=None, description="Official clinic website (homepage).")
    address: OptText = Field(default=None, max_length=500, description="Published address, or null.")
    city: Text = Field(min_length=1, max_length=150)
    country: Text = Field(min_length=1, max_length=100)
    phone: OptPhone = Field(default=None, description="Published business phone, or null. Never guessed.")
    public_email: OptEmail = Field(default=None, description="Published business email, or null. Never guessed.")
    contact_url: OptPublicURL = Field(default=None, description="Contact or enquiry page URL, or null.")
    business_description: OptText = Field(default=None, max_length=2000)
    opening_hours: OptText = Field(default=None, max_length=1000, description="As published, or null.")
    services_offered: list[Text] = Field(default_factory=list, max_length=40, description="Dental services listed on the site.")
    source_urls: list[PublicURL] = Field(min_length=1, max_length=30, description="Every URL you used for this clinic.")
    findings: list[FindingInput] = Field(min_length=1, max_length=30)
    recommended_services: list[ServiceRecommendationInput] = Field(min_length=1, max_length=4)
    lead_score: LeadScoreInput
    opportunity_summary: Text = Field(min_length=20, max_length=2000, description="2-4 sentence AI opportunity analysis.")
    outreach: OutreachInput

    @field_validator("services_offered")
    @classmethod
    def _services_len(cls, v: list[str]) -> list[str]:
        cleaned = [s for s in v if s]
        for s in cleaned:
            if len(s) > 200:
                raise ValueError("each service must be at most 200 characters")
        return cleaned

    @field_validator("source_urls")
    @classmethod
    def _dedupe_urls(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _consistency(self) -> SaveClinicResearchInput:
        priorities = [s.priority for s in self.recommended_services]
        if len(set(priorities)) != len(priorities):
            raise ValueError("recommended_services priorities must be unique")
        if 1 not in priorities:
            raise ValueError("exactly one recommended service must have priority 1")
        names = [s.service_name for s in self.recommended_services]
        if len(set(names)) != len(names):
            raise ValueError("recommended_services must not repeat a service")
        primary = next(s for s in self.recommended_services if s.priority == 1)
        if self.outreach.primary_service != primary.service_name:
            raise ValueError("outreach.primary_service must equal the priority-1 recommended service")
        n = len(self.findings)
        for key in LeadScoreInput.model_fields:
            for idx in getattr(self.lead_score, key).finding_indexes:
                if not 0 <= idx < n:
                    raise ValueError(f"lead_score.{key}.finding_indexes contains {idx}, but findings has {n} items")
        if not any(f.is_verified for f in self.findings):
            raise ValueError("at least one finding must be verified (is_verified=true with a source_url)")
        return self


# ---------------------------------------------------------------------------
# finish_research
# ---------------------------------------------------------------------------


class FinishResearchInput(_Strict):
    """Signal that research is complete."""

    summary: Text = Field(min_length=5, max_length=4000, description="Clinics saved, skipped and why, coverage gaps.")


# ---------------------------------------------------------------------------
# JSON Schema generation for the Managed Agent custom tools
# ---------------------------------------------------------------------------


def _inline_refs(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            resolved = _inline_refs(copy.deepcopy(defs[name]), defs)
            extra = {k: v for k, v in node.items() if k != "$ref"}
            return {**resolved, **extra}
        return {k: _inline_refs(v, defs) for k, v in node.items() if k not in ("title", "$defs")}
    if isinstance(node, list):
        return [_inline_refs(v, defs) for v in node]
    return node


def tool_input_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema for a tool input, with ``$ref``s inlined and titles removed."""
    schema = model.model_json_schema()
    defs = schema.get("$defs", {})
    inlined = _inline_refs(schema, defs)
    inlined["type"] = "object"
    inlined.setdefault("properties", {})
    return inlined
