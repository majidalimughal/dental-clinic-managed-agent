"use client";

import Link from "next/link";
import { use, useEffect, useMemo, useState } from "react";

import {
  Button,
  Card,
  CardTitle,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  PageHeader,
  SafeLink,
  ScorePill,
  StatusBadge,
} from "@/components/ui";
import { EventIcon } from "@/features/research/event-icon";
import { useApi } from "@/hooks/use-api";
import { useProjectEvents } from "@/hooks/use-project-events";
import { api } from "@/lib/api";
import { formatDateTime, formatTime } from "@/lib/format";
import type { ClinicSummary, Page, ProjectDetail, ProjectStatus } from "@/types/api";

// Low-level events hidden unless "Show all events" is on.
const NOISY = new Set([
  "span.model_request_start",
  "span.model_request_end",
  "agent.thinking",
  "session.usage",
  "session.status_running",
  "user.message",
  "user.custom_tool_result",
]);

const ACTIVE: ProjectStatus[] = ["starting", "running", "stopping"];

export function LiveResearch({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const projectId = /^\d+$/.test(id) ? Number(id) : null;
  const { data: project, error, loading, reload } = useApi<ProjectDetail>(projectId ? `/research/projects/${projectId}` : null);
  const { events, status, connected } = useProjectEvents(projectId);
  const [showAll, setShowAll] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const savedCount = useMemo(() => events.filter((e) => e.event_type === "app.clinic_saved").length, [events]);
  const clinics = useApi<Page<ClinicSummary>>(projectId ? "/clinics" : null, { project_id: projectId, limit: 100, sort: "created_at" });
  const reloadClinics = clinics.reload;

  // Refresh the clinic list and project details when the agent saves clinics or the status changes.
  useEffect(() => {
    if (savedCount > 0) reloadClinics();
  }, [savedCount, reloadClinics]);
  useEffect(() => {
    if (status) reload();
  }, [status?.status, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  if (projectId === null) return <ErrorBanner message="Invalid project ID." />;
  if (loading && !project) return <LoadingBlock />;
  if (!project) return <ErrorBanner message={error ?? "Project not found."} />;

  const current = status?.status ?? project.status;
  const attached = status?.runner_attached ?? project.runner_attached;
  const clinicsFound = status?.clinics_found ?? project.clinics_found;
  const currentTask = status?.current_task ?? project.current_task;
  const errorMessage = status?.error_message ?? project.error_message;
  const isActive = ACTIVE.includes(current);
  const canResume = !attached && ["stopped", "paused", "failed", "completed", "running"].includes(current) && Boolean(project.agent_session_id);
  const canStart = !isActive && ["draft", "completed", "stopped", "failed"].includes(current);
  const visible = showAll ? events : events.filter((e) => !NOISY.has(e.event_type));

  async function act(kind: "start" | "stop" | "resume" | "delete") {
    setActionError(null);
    setActionInfo(null);
    if (kind === "delete" && !window.confirm("Delete this agent session and its history from Anthropic? Saved clinics are kept.")) return;
    setBusy(kind);
    try {
      const path = kind === "delete" ? `/research/projects/${projectId}/session` : `/research/projects/${projectId}/${kind}`;
      const res = await api<{ message: string }>(path, { method: kind === "delete" ? "DELETE" : "POST" });
      setActionInfo(res.message);
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        title={project.name}
        description={
          <>
            {project.city}, {project.country}
            {project.specialty ? ` · ${project.specialty}` : ""} · created {formatDateTime(project.created_at)}
          </>
        }
        actions={
          <>
            {isActive ? (
              <Button variant="danger" loading={busy === "stop"} disabled={current === "stopping" || current === "starting"} onClick={() => act("stop")}>
                {current === "stopping" ? "Stopping…" : "Stop research"}
              </Button>
            ) : null}
            {canResume ? (
              <Button variant="secondary" loading={busy === "resume"} onClick={() => act("resume")}>
                Resume
              </Button>
            ) : null}
            {canStart ? (
              <Button loading={busy === "start"} onClick={() => act("start")}>
                {current === "draft" ? "Start research" : "Start new run"}
              </Button>
            ) : null}
          </>
        }
      />
      <ErrorBanner message={actionError} />
      {actionInfo ? <div className="mb-4 rounded-lg bg-accent-soft px-4 py-3 text-sm text-accent-strong">{actionInfo}</div> : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={current} />
            <span className="text-sm text-muted">
              {clinicsFound} of {project.target_count} clinics saved
            </span>
            <span className={`ml-auto text-xs ${connected ? "text-success" : "text-muted"}`}>{connected ? "● Live" : "○ Reconnecting…"}</span>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-surface-muted">
            <div
              className="h-full rounded-full bg-accent transition-all"
              style={{ width: `${Math.min(100, (clinicsFound / Math.max(1, project.target_count)) * 100)}%` }}
            />
          </div>
          <p className="mt-1 text-xs text-muted">Progress counts clinics actually saved by the agent.</p>
          <div className="mt-4">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">Current task</p>
            <p className="mt-1 break-words text-sm">{currentTask || "—"}</p>
          </div>
          {errorMessage ? (
            <div className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger" role="alert">
              {errorMessage}
            </div>
          ) : null}
        </Card>

        <Card>
          <CardTitle>Agent session</CardTitle>
          <dl className="space-y-2 text-sm">
            <div>
              <dt className="text-xs text-muted">Managed Agents session</dt>
              <dd className="break-all font-mono text-xs">{project.agent_session_id ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Runner</dt>
              <dd>{attached ? "Attached and streaming" : "Not attached"}</dd>
            </div>
            {project.console_url ? (
              <div>
                <dt className="text-xs text-muted">Trace</dt>
                <dd>
                  <SafeLink href={project.console_url}>Open in Claude Console</SafeLink>
                </dd>
              </div>
            ) : null}
          </dl>
          {!isActive && project.agent_session_id ? (
            <Button variant="ghost" className="mt-4 px-0 text-danger" loading={busy === "delete"} onClick={() => act("delete")}>
              Delete agent session
            </Button>
          ) : null}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardTitle
            action={
              <label className="flex items-center gap-2 text-xs text-muted">
                <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
                Show all events
              </label>
            }
          >
            Research events
          </CardTitle>
          {visible.length === 0 ? (
            <EmptyState title={isActive ? "Waiting for the agent…" : "No events yet"} />
          ) : (
            <ol className="max-h-[32rem] space-y-1 overflow-y-auto pr-1" aria-live="polite">
              {visible.map((e) => (
                <li key={e.id} className="flex items-start gap-3 rounded-lg px-2 py-2 text-sm hover:bg-surface-muted">
                  <EventIcon type={e.event_type} payload={e.payload} />
                  <div className="min-w-0 flex-1">
                    <p className="whitespace-pre-wrap break-words">{e.summary}</p>
                    <p className="text-xs text-muted">
                      {formatTime(e.created_at)} · {e.event_type}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </Card>

        <Card>
          <CardTitle>Clinics discovered</CardTitle>
          {clinics.data && clinics.data.items.length > 0 ? (
            <ul className="divide-y divide-border">
              {clinics.data.items.map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-2 py-2.5 text-sm">
                  <Link href={`/prospects/${c.id}`} className="min-w-0 truncate hover:underline">
                    {c.business_name}
                  </Link>
                  <ScorePill score={c.lead_score} />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="None yet">Clinics appear here as the agent saves them.</EmptyState>
          )}
        </Card>
      </div>
    </>
  );
}
