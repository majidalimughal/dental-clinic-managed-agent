"""Explainable 0-100 lead scoring.

The agent *proposes* a score per category, with reasons and the findings that
support it. This module is the source of truth for the final score:

1. Each category score is clamped to ``0..weight``.
2. Only findings that exist, belong to that clinic and carry a source URL count
   as evidence. A category with no such evidence is capped at
   ``UNSUPPORTED_CAP`` of its weight, so missing information can never produce
   a high score.
3. The score is scaled by the mean confidence of its supporting evidence
   (floored at ``MIN_CONFIDENCE_FACTOR``), so weak evidence lowers the score.
4. The total is recomputed here; the agent's own arithmetic is never trusted.

A higher score means a stronger opportunity for our services, not a worse clinic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

CATEGORY_WEIGHTS: dict[str, int] = {
    "website_quality": 20,
    "booking_experience": 25,
    "enquiry_accessibility": 20,
    "ai_automation_opportunity": 25,
    "public_information": 10,
}
CATEGORY_LABELS: dict[str, str] = {
    "website_quality": "Website quality & usability",
    "booking_experience": "Appointment booking experience",
    "enquiry_accessibility": "Online enquiry accessibility",
    "ai_automation_opportunity": "AI automation opportunity",
    "public_information": "Available public business information",
}
assert sum(CATEGORY_WEIGHTS.values()) == 100

UNSUPPORTED_CAP = 0.30
MIN_CONFIDENCE_FACTOR = 0.5


@dataclass(frozen=True)
class EvidenceRef:
    """The minimum the scorer needs to know about a finding."""

    source_url: str | None
    confidence: float
    is_verified: bool


@dataclass(frozen=True)
class ProposedCategory:
    score: float
    reasons: list[str] = field(default_factory=list)
    finding_indexes: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class CategoryResult:
    key: str
    label: str
    weight: int
    proposed: float
    score: int
    reasons: list[str]
    finding_indexes: list[int]
    evidence_count: int
    adjustments: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "weight": self.weight,
            "proposed": self.proposed,
            "score": self.score,
            "reasons": self.reasons,
            "finding_indexes": self.finding_indexes,
            "evidence_count": self.evidence_count,
            "adjustments": self.adjustments,
        }


@dataclass(frozen=True)
class LeadScore:
    total: int
    categories: list[CategoryResult]
    research_confidence: float | None

    def breakdown(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "categories": [c.as_dict() for c in self.categories],
            "rules": {
                "unsupported_cap": UNSUPPORTED_CAP,
                "min_confidence_factor": MIN_CONFIDENCE_FACTOR,
            },
        }


def _score_category(
    key: str, proposal: ProposedCategory | None, findings: list[EvidenceRef]
) -> CategoryResult:
    weight = CATEGORY_WEIGHTS[key]
    adjustments: list[str] = []

    if proposal is None:
        return CategoryResult(
            key=key, label=CATEGORY_LABELS[key], weight=weight, proposed=0.0, score=0,
            reasons=["No assessment was provided for this category."],
            finding_indexes=[], evidence_count=0,
            adjustments=["Missing category scored as 0."],
        )

    raw = float(proposal.score)
    value = min(max(raw, 0.0), float(weight))
    if value != raw:
        adjustments.append(f"Proposed score {raw:g} clamped to 0-{weight}.")

    # Keep only valid, unique indexes that point to sourced findings.
    valid_idx: list[int] = []
    for idx in proposal.finding_indexes:
        if 0 <= idx < len(findings) and idx not in valid_idx:
            valid_idx.append(idx)
    if len(valid_idx) != len(set(proposal.finding_indexes)):
        adjustments.append("Ignored finding references that do not exist.")
    sourced = [findings[i] for i in valid_idx if findings[i].source_url]

    if not sourced:
        cap = weight * UNSUPPORTED_CAP
        if value > cap:
            value = cap
            adjustments.append(
                f"No source-backed evidence: capped at {int(UNSUPPORTED_CAP * 100)}% of weight."
            )
    else:
        mean_conf = sum(f.confidence for f in sourced) / len(sourced)
        factor = max(MIN_CONFIDENCE_FACTOR, min(1.0, mean_conf))
        if factor < 1.0:
            value *= factor
            adjustments.append(f"Scaled by evidence confidence ({factor:.2f}).")

    return CategoryResult(
        key=key,
        label=CATEGORY_LABELS[key],
        weight=weight,
        proposed=raw,
        # Round down so caps and confidence scaling can never be exceeded.
        score=int(math.floor(value + 1e-9)),
        reasons=list(proposal.reasons),
        finding_indexes=valid_idx,
        evidence_count=len(sourced),
        adjustments=adjustments,
    )


def research_confidence(findings: list[EvidenceRef]) -> float | None:
    """Mean finding confidence, where unverified (inferred) findings count half."""
    if not findings:
        return None
    weights = [1.0 if f.is_verified else 0.5 for f in findings]
    total = sum(w * f.confidence for w, f in zip(weights, findings, strict=True))
    return round(total / sum(weights), 3)


def compute_lead_score(
    proposals: dict[str, ProposedCategory], findings: list[EvidenceRef]
) -> LeadScore:
    categories = [_score_category(k, proposals.get(k), findings) for k in CATEGORY_WEIGHTS]
    total = max(0, min(100, sum(c.score for c in categories)))
    return LeadScore(
        total=total, categories=categories, research_confidence=research_confidence(findings)
    )
