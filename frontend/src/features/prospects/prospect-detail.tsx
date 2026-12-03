"use client";

import Link from "next/link";
import { use } from "react";

import { Badge, Card, CardTitle, ErrorBanner, LoadingBlock, PageHeader, SafeLink, ScoreBar, ScorePill, StatusBadge } from "@/components/ui";
import { OutreachEditor } from "@/features/prospects/outreach-editor";
import { useApi } from "@/hooks/use-api";
import { displayHost, formatDateTime, formatPercent } from "@/lib/format";
import type { ClinicDetail } from "@/types/api";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 whitespace-pre-wrap break-words text-sm">{children || <span className="text-muted">Not published</span>}</dd>
    </div>
  );
}

export function ProspectDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const clinicId = /^\d+$/.test(id) ? Number(id) : null;
  const { data: c, error, loading } = useApi<ClinicDetail>(clinicId ? `/clinics/${clinicId}` : null);

  if (clinicId === null) return <ErrorBanner message="Invalid clinic ID." />;
  if (loading && !c) return <LoadingBlock />;
  if (!c) return <ErrorBanner message={error ?? "Clinic not found."} />;

  const categories = c.score_breakdown.categories ?? [];

  return (
    <>
      <PageHeader
        title={c.business_name}
        description={
          <>
            {[c.city, c.country].filter(Boolean).join(", ")} · researched {formatDateTime(c.updated_at)}
            {c.project_id ? (
              <>
                {" · "}
                <Link href={`/research/${c.project_id}`} className="text-accent hover:underline">
                  project #{c.project_id}
                </Link>
              </>
            ) : null}
          </>
        }
        actions={
          <div className="flex items-center gap-2">
            <ScorePill score={c.lead_score} />
            <StatusBadge status={c.research_status} />
          </div>
        }
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardTitle>Business information</CardTitle>
          <dl className="grid gap-4 sm:grid-cols-2">
            <Field label="Website">{c.website ? <SafeLink href={c.website}>{displayHost(c.website)}</SafeLink> : null}</Field>
            <Field label="Phone">{c.phone}</Field>
            <Field label="Public email">{c.public_email}</Field>
            <Field label="Contact / enquiry page">{c.contact_url ? <SafeLink href={c.contact_url}>{displayHost(c.contact_url)}</SafeLink> : null}</Field>
            <Field label="Address">{c.address}</Field>
            <Field label="Opening hours">{c.opening_hours}</Field>
          </dl>
          {c.business_description ? (
            <div className="mt-4">
              <Field label="Description">{c.business_description}</Field>
            </div>
          ) : null}
          {c.services_offered.length > 0 ? (
            <div className="mt-4">
              <p className="mb-1 text-xs text-muted">Dental services listed</p>
              <div className="flex flex-wrap gap-1.5">
                {c.services_offered.map((s) => (
                  <Badge key={s}>{s}</Badge>
                ))}
              </div>
            </div>
          ) : null}
        </Card>

        <Card>
          <CardTitle>Lead score</CardTitle>
          <p className="text-4xl font-semibold tabular-nums">
            {c.lead_score ?? "—"}
            <span className="text-base font-normal text-muted">/100</span>
          </p>
          <p className="mb-4 mt-1 text-xs text-muted">
            Research confidence {formatPercent(c.research_confidence)}. A higher score means a stronger opportunity for your services.
          </p>
          <div className="space-y-3">
            {categories.map((cat) => (
              <ScoreBar key={cat.key} label={cat.label} value={cat.score} max={cat.weight} />
            ))}
          </div>
        </Card>
      </div>

      {c.opportunity_summary ? (
        <Card className="mt-4">
          <CardTitle>AI opportunity analysis</CardTitle>
          <p className="whitespace-pre-wrap text-sm leading-relaxed">{c.opportunity_summary}</p>
        </Card>
      ) : null}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardTitle>Recommended services</CardTitle>
          <ol className="space-y-3">
            {c.recommended_services.map((s) => (
              <li key={s.id} className="rounded-lg border border-border p-3">
                <div className="flex items-center gap-2">
                  <Badge tone={s.priority === 1 ? "accent" : "neutral"}>{s.priority === 1 ? "Primary" : `Priority ${s.priority}`}</Badge>
                  <span className="font-medium">{s.service_name}</span>
                </div>
                <p className="mt-2 text-sm text-muted">{s.explanation}</p>
              </li>
            ))}
          </ol>
        </Card>

        <Card>
          <CardTitle>Score breakdown</CardTitle>
          <ul className="space-y-4">
            {categories.map((cat) => (
              <li key={cat.key} className="text-sm">
                <p className="font-medium">
                  {cat.label} <span className="font-normal tabular-nums text-muted">· {cat.score}/{cat.weight}</span>
                </p>
                <ul className="mt-1 list-disc pl-5 text-muted">
                  {cat.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
                <p className="mt-1 text-xs text-muted">
                  Evidence: {cat.evidence_count} sourced finding{cat.evidence_count === 1 ? "" : "s"}
                  {cat.finding_indexes.length > 0 ? ` (#${cat.finding_indexes.map((i) => i + 1).join(", #")})` : ""}
                </p>
                {cat.adjustments.length > 0 ? <p className="mt-1 text-xs text-warning">{cat.adjustments.join(" ")}</p> : null}
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card className="mt-4">
        <CardTitle>Research findings & evidence</CardTitle>
        <ol className="space-y-3">
          {c.findings.map((f, i) => (
            <li key={f.id} className="rounded-lg border border-border p-4">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold text-muted">#{i + 1}</span>
                <Badge>{f.category.replace(/_/g, " ")}</Badge>
                <Badge tone={f.is_verified ? "success" : "warning"}>{f.is_verified ? "Verified" : "Inferred"}</Badge>
                <span className="text-muted">Confidence {formatPercent(f.confidence)}</span>
                {f.recommended_service ? <Badge tone="accent">{f.recommended_service}</Badge> : null}
              </div>
              <p className="mt-2 text-sm font-medium">{f.observation}</p>
              {f.why_it_matters ? <p className="mt-1 text-sm text-muted">Why it matters: {f.why_it_matters}</p> : null}
              <blockquote className="mt-2 border-l-2 border-border pl-3 text-sm italic text-muted">{f.evidence}</blockquote>
              {f.source_url ? (
                <p className="mt-2 text-xs">
                  Source: <SafeLink href={f.source_url} />
                </p>
              ) : (
                <p className="mt-2 text-xs text-warning">No source URL (inference)</p>
              )}
            </li>
          ))}
        </ol>
        {c.source_urls.length > 0 ? (
          <div className="mt-4">
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">All sources</p>
            <ul className="space-y-1 text-xs">
              {c.source_urls.map((u) => (
                <li key={u}>
                  <SafeLink href={u} />
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      <div className="mt-4">
        {c.outreach_draft ? (
          <OutreachEditor initial={c.outreach_draft} />
        ) : (
          <Card>
            <CardTitle>Outreach drafts</CardTitle>
            <p className="text-sm text-muted">No drafts for this clinic yet.</p>
          </Card>
        )}
      </div>
    </>
  );
}
