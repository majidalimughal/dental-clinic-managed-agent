"""Lead scoring rules."""

from __future__ import annotations

from app.services.scoring import (
    CATEGORY_WEIGHTS,
    UNSUPPORTED_CAP,
    EvidenceRef,
    ProposedCategory,
    compute_lead_score,
    research_confidence,
)

SOURCED_HIGH = EvidenceRef("https://a.example-dental.co.uk/", 1.0, True)
SOURCED_LOW = EvidenceRef("https://a.example-dental.co.uk/", 0.4, False)
UNSOURCED = EvidenceRef(None, 0.9, False)


def full(score_fraction: float, idx: list[int]) -> dict[str, ProposedCategory]:
    return {k: ProposedCategory(w * score_fraction, ["r"], idx) for k, w in CATEGORY_WEIGHTS.items()}


def test_weights_sum_to_100() -> None:
    assert sum(CATEGORY_WEIGHTS.values()) == 100


def test_full_evidence_full_score() -> None:
    result = compute_lead_score(full(1.0, [0]), [SOURCED_HIGH])
    assert result.total == 100
    assert all(c.score == c.weight for c in result.categories)


def test_scores_clamped_to_weights() -> None:
    proposals = {k: ProposedCategory(999, ["r"], [0]) for k in CATEGORY_WEIGHTS}
    proposals["website_quality"] = ProposedCategory(-50, ["r"], [0])
    result = compute_lead_score(proposals, [SOURCED_HIGH])
    by_key = {c.key: c for c in result.categories}
    assert by_key["website_quality"].score == 0
    assert by_key["booking_experience"].score == 25
    assert result.total == 80
    assert any("clamped" in a for a in by_key["booking_experience"].adjustments)


def test_missing_evidence_cannot_produce_high_score() -> None:
    # Agent claims maximum everywhere but cites no sourced findings.
    result = compute_lead_score(full(1.0, [0]), [UNSOURCED])
    assert result.total <= round(100 * UNSUPPORTED_CAP) + len(CATEGORY_WEIGHTS)
    for c in result.categories:
        assert c.score <= round(c.weight * UNSUPPORTED_CAP)
        assert c.evidence_count == 0


def test_no_findings_referenced_is_capped() -> None:
    result = compute_lead_score(full(1.0, []), [SOURCED_HIGH])
    assert result.total <= 30


def test_low_confidence_scales_down() -> None:
    high = compute_lead_score(full(1.0, [0]), [SOURCED_HIGH]).total
    low = compute_lead_score(full(1.0, [0]), [SOURCED_LOW]).total
    assert low < high
    # factor floored at MIN_CONFIDENCE_FACTOR (0.5), category scores rounded down
    assert low == 10 + 12 + 10 + 12 + 5


def test_missing_category_scores_zero() -> None:
    proposals = full(1.0, [0])
    del proposals["booking_experience"]
    result = compute_lead_score(proposals, [SOURCED_HIGH])
    assert result.total == 75
    cat = next(c for c in result.categories if c.key == "booking_experience")
    assert cat.score == 0


def test_invalid_finding_indexes_ignored() -> None:
    proposals = {k: ProposedCategory(w, ["r"], [5, 7]) for k, w in CATEGORY_WEIGHTS.items()}
    result = compute_lead_score(proposals, [SOURCED_HIGH])
    assert result.total <= 30
    assert all("do not exist" in " ".join(c.adjustments) for c in result.categories)


def test_breakdown_is_serialisable_and_explains() -> None:
    result = compute_lead_score(full(0.5, [0]), [SOURCED_HIGH])
    data = result.breakdown()
    assert data["total"] == result.total
    assert len(data["categories"]) == 5
    assert {"key", "label", "weight", "score", "reasons", "adjustments"} <= set(data["categories"][0])


def test_research_confidence_weights_unverified_lower() -> None:
    assert research_confidence([]) is None
    assert research_confidence([SOURCED_HIGH]) == 1.0
    mixed = research_confidence([EvidenceRef("u", 1.0, True), EvidenceRef(None, 0.0, False)])
    assert mixed is not None and mixed > 0.5
