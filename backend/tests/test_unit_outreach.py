"""Outreach approval state machine (pure, no DB)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models import ApprovalStatus, OutreachDraft
from app.schemas.api import OutreachUpdate
from app.services.outreach import apply_outreach_update


def _draft(status: ApprovalStatus = ApprovalStatus.DRAFT) -> OutreachDraft:
    return OutreachDraft(
        initial_subject="Hello", subject_options=["Hello"], initial_email="Body", followup_one="F1",
        followup_two="F2", linkedin_message="Hi", approval_status=status, approved_at=None,
    )


def test_approve_sets_timestamp() -> None:
    d = apply_outreach_update(_draft(), OutreachUpdate(approval_status=ApprovalStatus.APPROVED))
    assert d.approval_status == ApprovalStatus.APPROVED and d.approved_at is not None


def test_editing_approved_draft_resets_to_draft() -> None:
    d = apply_outreach_update(_draft(), OutreachUpdate(approval_status=ApprovalStatus.APPROVED))
    d = apply_outreach_update(d, OutreachUpdate(initial_email="Edited body"))
    assert d.initial_email == "Edited body"
    assert d.approval_status == ApprovalStatus.DRAFT and d.approved_at is None


def test_edit_and_approve_in_one_request() -> None:
    d = apply_outreach_update(_draft(), OutreachUpdate(followup_one="New", approval_status=ApprovalStatus.APPROVED))
    assert d.followup_one == "New" and d.approval_status == ApprovalStatus.APPROVED


def test_reject_clears_approval() -> None:
    d = apply_outreach_update(_draft(), OutreachUpdate(approval_status=ApprovalStatus.APPROVED))
    d = apply_outreach_update(d, OutreachUpdate(approval_status=ApprovalStatus.REJECTED))
    assert d.approved_at is None


def test_update_validation() -> None:
    with pytest.raises(ValidationError):
        OutreachUpdate()
    with pytest.raises(ValidationError):
        OutreachUpdate(linkedin_message="x" * 301)
    with pytest.raises(ValidationError):
        OutreachUpdate.model_validate({"initial_email": None})
    with pytest.raises(ValidationError):
        OutreachUpdate.model_validate({"send_now": True})
