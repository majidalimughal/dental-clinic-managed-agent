"use client";

import Link from "next/link";

import { Card, CardTitle, EmptyState, ErrorBanner, LoadingBlock, PageHeader } from "@/components/ui";
import { EventIcon } from "@/features/research/event-icon";
import { useApi } from "@/hooks/use-api";
import { formatDateTime } from "@/lib/format";
import type { DashboardStats } from "@/types/api";

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-2 text-2xl font-semibold tabular-nums">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </Card>
  );
}

export default function DashboardPage() {
  const { data, error, loading } = useApi<DashboardStats>("/dashboard/stats");

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Overview of your research projects and prospects."
        actions={
          <Link href="/research/new" className="rounded-lg bg-accent px-3.5 py-2 text-sm font-medium text-white hover:bg-accent-strong dark:text-[#06181a]">
            New research
          </Link>
        }
      />
      <ErrorBanner message={error} />
      {loading && !data ? <LoadingBlock /> : null}
      {data ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Research projects" value={data.total_projects} hint={`${data.active_projects} active`} />
            <Stat label="Clinics discovered" value={data.total_clinics} />
            <Stat label="Qualified prospects" value={data.qualified_prospects} hint={`Lead score ≥ ${data.qualified_threshold}`} />
            <Stat label="Average lead score" value={data.average_lead_score ?? "—"} />
            <Stat label="AI voice receptionist" value={data.voice_receptionist_opportunities} hint="Recommended opportunities" />
            <Stat label="Website improvement" value={data.website_improvement_opportunities} hint="Recommended opportunities" />
            <Stat label="Website chatbot" value={data.chatbot_opportunities} hint="Recommended opportunities" />
            <Stat label="Drafts to review" value={data.drafts_awaiting_review} hint="Outreach awaiting approval" />
          </div>

          <Card className="mt-6">
            <CardTitle>Recent research activity</CardTitle>
            {data.recent_activity.length === 0 ? (
              <EmptyState title="No activity yet">Start a research project to see agent activity here.</EmptyState>
            ) : (
              <ul className="divide-y divide-border">
                {data.recent_activity.map((e) => (
                  <li key={e.id} className="flex items-start gap-3 py-3 text-sm">
                    <EventIcon type={e.event_type} />
                    <div className="min-w-0 flex-1">
                      <Link href={`/research/${e.project_id}`} className="break-words hover:underline">
                        {e.summary}
                      </Link>
                      <p className="text-xs text-muted">
                        Project #{e.project_id} · {formatDateTime(e.created_at)}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      ) : null}
    </>
  );
}
