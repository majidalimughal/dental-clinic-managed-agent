"use client";

import Link from "next/link";
import { useState } from "react";

import { Button, Card, EmptyState, ErrorBanner, LoadingBlock, PageHeader, StatusBadge } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { formatDateTime } from "@/lib/format";
import type { Page, Project } from "@/types/api";

const PAGE_SIZE = 20;

export default function ResearchListPage() {
  const [offset, setOffset] = useState(0);
  const { data, error, loading } = useApi<Page<Project>>("/research/projects", { limit: PAGE_SIZE, offset });

  return (
    <>
      <PageHeader
        title="Research projects"
        actions={
          <Link href="/research/new" className="rounded-lg bg-accent px-3.5 py-2 text-sm font-medium text-white hover:bg-accent-strong dark:text-[#06181a]">
            New research
          </Link>
        }
      />
      <ErrorBanner message={error} />
      {loading && !data ? <LoadingBlock /> : null}
      {data && data.items.length === 0 ? (
        <EmptyState title="No research projects yet">
          <Link href="/research/new" className="text-accent hover:underline">
            Start your first research project
          </Link>
        </EmptyState>
      ) : null}
      {data && data.items.length > 0 ? (
        <Card className="p-0">
          <ul className="divide-y divide-border">
            {data.items.map((p) => (
              <li key={p.id}>
                <Link href={`/research/${p.id}`} className="flex flex-col gap-2 px-5 py-4 hover:bg-surface-muted sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{p.name}</p>
                    <p className="text-xs text-muted">
                      {p.city}, {p.country} · created {formatDateTime(p.created_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-3 text-sm">
                    <span className="tabular-nums text-muted">
                      {p.clinics_found}/{p.target_count} clinics
                    </span>
                    <StatusBadge status={p.status} />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between border-t border-border px-5 py-3 text-sm text-muted">
            <span>
              {data.total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}
            </span>
            <div className="flex gap-2">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
                Previous
              </Button>
              <Button variant="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>
                Next
              </Button>
            </div>
          </div>
        </Card>
      ) : null}
    </>
  );
}
