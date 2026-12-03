"use client";

import { useState } from "react";

import { Button, Card, CardTitle, CopyButton, ErrorBanner, StatusBadge, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { ApprovalStatus, Outreach } from "@/types/api";

type Field = "initial_subject" | "initial_email" | "followup_one" | "followup_two" | "linkedin_message";

const SECTIONS: { field: Field; label: string; hint?: string; rows: number; max: number }[] = [
  { field: "initial_subject", label: "Subject line", rows: 1, max: 200 },
  { field: "initial_email", label: "Initial email", rows: 10, max: 5000 },
  { field: "followup_one", label: "Follow-up 1", hint: "Send after 3 days", rows: 6, max: 5000 },
  { field: "followup_two", label: "Follow-up 2", hint: "Send 4 days after follow-up 1", rows: 6, max: 5000 },
  { field: "linkedin_message", label: "LinkedIn connection note", rows: 3, max: 300 },
];

export function OutreachEditor({ initial }: { initial: Outreach }) {
  const [draft, setDraft] = useState<Outreach>(initial);
  const [values, setValues] = useState<Record<Field, string>>(() => pick(initial));
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const dirty = SECTIONS.some((s) => values[s.field] !== draft[s.field]);

  async function save(approval?: ApprovalStatus) {
    setError(null);
    setSaved(null);
    setSaving(approval ?? "save");
    const body: Record<string, string> = {};
    for (const s of SECTIONS) if (values[s.field] !== draft[s.field]) body[s.field] = values[s.field];
    if (approval) body.approval_status = approval;
    try {
      const updated = await api<Outreach>(`/clinics/${draft.clinic_id}/outreach`, { method: "PATCH", body });
      setDraft(updated);
      setValues(pick(updated));
      setSaved(approval === "approved" ? "Approved. Ready for you to send manually." : approval === "rejected" ? "Marked as rejected." : "Changes saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(null);
    }
  }

  return (
    <Card>
      <CardTitle action={<StatusBadge status={draft.approval_status} />}>Outreach drafts</CardTitle>
      <p className="mb-4 text-sm text-muted">
        Drafts are never sent automatically. Review and edit them, approve them, then copy them into your own email or LinkedIn.
        {draft.approved_at ? ` Approved ${formatDateTime(draft.approved_at)}.` : ""}
      </p>
      <ErrorBanner message={error} />
      {saved ? <div className="mb-4 rounded-lg bg-success-soft px-3 py-2 text-sm text-success">{saved}</div> : null}

      {draft.subject_options.length > 1 ? (
        <div className="mb-4">
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">Subject line options</p>
          <div className="flex flex-wrap gap-2">
            {draft.subject_options.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setValues((v) => ({ ...v, initial_subject: s }))}
                className={`rounded-full border px-3 py-1 text-xs ${values.initial_subject === s ? "border-accent bg-accent-soft text-accent-strong" : "border-border hover:bg-surface-muted"}`}
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      <div className="space-y-5">
        {SECTIONS.map((s) => (
          <div key={s.field}>
            <div className="mb-1 flex items-center justify-between gap-2">
              <label htmlFor={s.field} className="text-sm font-medium">
                {s.label} {s.hint ? <span className="font-normal text-muted">· {s.hint}</span> : null}
              </label>
              <CopyButton text={values[s.field]} />
            </div>
            {s.rows === 1 ? (
              <input
                id={s.field}
                maxLength={s.max}
                value={values[s.field]}
                onChange={(e) => setValues((v) => ({ ...v, [s.field]: e.target.value }))}
                className={inputClass}
              />
            ) : (
              <textarea
                id={s.field}
                rows={s.rows}
                maxLength={s.max}
                value={values[s.field]}
                onChange={(e) => setValues((v) => ({ ...v, [s.field]: e.target.value }))}
                className={`${inputClass} font-sans leading-relaxed`}
              />
            )}
            {s.field === "linkedin_message" ? (
              <p className={`mt-1 text-xs ${values.linkedin_message.length > 280 ? "text-warning" : "text-muted"}`}>
                {values.linkedin_message.length}/280 characters recommended
              </p>
            ) : null}
          </div>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap gap-2">
        <Button variant="secondary" disabled={!dirty} loading={saving === "save"} onClick={() => save()}>
          Save changes
        </Button>
        <Button loading={saving === "approved"} onClick={() => save("approved")}>
          {dirty ? "Save & approve" : "Approve"}
        </Button>
        <Button variant="ghost" loading={saving === "rejected"} onClick={() => save("rejected")}>
          Reject
        </Button>
      </div>
      {draft.approval_status === "approved" && dirty ? (
        <p className="mt-2 text-xs text-warning">Saving edits without approving returns the draft to review.</p>
      ) : null}
    </Card>
  );
}

function pick(o: Outreach): Record<Field, string> {
  return {
    initial_subject: o.initial_subject,
    initial_email: o.initial_email,
    followup_one: o.followup_one,
    followup_two: o.followup_two,
    linkedin_message: o.linkedin_message,
  };
}
