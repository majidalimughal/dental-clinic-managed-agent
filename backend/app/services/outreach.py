"""Outreach draft editing and approval rules.

* Drafts are never sent by the application. Approval only marks a draft as
  reviewed and ready for a human to send manually.
* Any content edit resets an approved or rejected draft back to ``draft``,
  unless the same request explicitly sets ``approval_status``. Approval
  therefore always applies to the exact text that was reviewed.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.models import ApprovalStatus, OutreachDraft
from app.schemas.api import OutreachUpdate

CONTENT_FIELDS = ("initial_subject", "initial_email", "followup_one", "followup_two", "linkedin_message")


def apply_outreach_update(draft: OutreachDraft, update: OutreachUpdate) -> OutreachDraft:
    changed_content = False
    for name in CONTENT_FIELDS:
        if name in update.model_fields_set:
            value = getattr(update, name)
            if value != getattr(draft, name):
                setattr(draft, name, value)
                changed_content = True

    if "approval_status" in update.model_fields_set and update.approval_status is not None:
        draft.approval_status = update.approval_status
    elif changed_content:
        draft.approval_status = ApprovalStatus.DRAFT

    if draft.approval_status == ApprovalStatus.APPROVED:
        if changed_content or draft.approved_at is None:
            draft.approved_at = datetime.now(UTC)
    else:
        draft.approved_at = None
    return draft
