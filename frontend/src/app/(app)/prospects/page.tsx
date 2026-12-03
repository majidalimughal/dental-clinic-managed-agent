"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  PageHeader,
  SafeLink,
  ScorePill,
  StatusBadge,
  inputClass,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { displayHost, formatPercent } from "@/lib/format";
import { SERVICE_NAMES, type ClinicSummary, type Page } from "@/types/api";

const PAGE_SIZE = 25;

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export default function ProspectsPage() {
  const [q, setQ] = useState("");
  const [city, setCity] = useState("");
  const [minScore, setMinScore] = useState("");
  const [service, setService] = useState("");
  const [researchStatus, setResearchStatus] = useState("");
  const [sort, setSort] = useState("lead_score");
  const [offset, setOffset] = useState(0);
  const debouncedQ = useDebounced(q, 300);
  const debouncedCity = useDebounced(city, 300);

  const { data, error, loading } = useApi<Page<ClinicSummary>>("/clinics", {
    q: debouncedQ,
    city: debouncedCity,
    min_score: minScore,
    service,
    research_status: researchStatus,
    sort,
    order: sort === "business_name" ? "asc" : "desc",
    limit: PAGE_SIZE,
    offset,
  });

  const resetPage = <T,>(setter: (v: T) => void) => (v: T) => {
    setter(v);
    setOffset(0);
  };

  return (
    <>
      <PageHeader title="Prospects" description="Clinics researched by the agent, with lead scores based on evidence." />
      <Card className="mb-4 p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <input
            aria-label="Search"
            placeholder="Search name, website, address…"
            value={q}
            onChange={(e) => resetPage(setQ)(e.target.value)}
            className={`${inputClass} lg:col-span-2`}
          />
          <input aria-label="City" placeholder="City" value={city} onChange={(e) => resetPage(setCity)(e.target.value)} className={inputClass} />
          <select aria-label="Minimum score" value={minScore} onChange={(e) => resetPage(setMinScore)(e.target.value)} className={inputClass}>
            <option value="">Any score</option>
            <option value="40">Score ≥ 40</option>
            <option value="60">Score ≥ 60</option>
            <option value="75">Score ≥ 75</option>
          </select>
          <select aria-label="Recommended service" value={service} onChange={(e) => resetPage(setService)(e.target.value)} className={inputClass}>
            <option value="">Any service</option>
            {SERVICE_NAMES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <select aria-label="Research status" value={researchStatus} onChange={(e) => resetPage(setResearchStatus)(e.target.value)} className={inputClass}>
            <option value="">Any status</option>
            <option value="researched">Researched</option>
            <option value="partial">Partial</option>
          </select>
        </div>
        <div className="mt-3 flex items-center gap-2 text-sm">
          <label htmlFor="sort" className="text-muted">
            Sort by
          </label>
          <select id="sort" value={sort} onChange={(e) => resetPage(setSort)(e.target.value)} className={`${inputClass} w-auto`}>
            <option value="lead_score">Lead score</option>
            <option value="research_confidence">Confidence</option>
            <option value="created_at">Newest</option>
            <option value="business_name">Name</option>
          </select>
        </div>
      </Card>

      <ErrorBanner message={error} />
      {loading && !data ? <LoadingBlock /> : null}
      {data && data.items.length === 0 ? <EmptyState title="No prospects match these filters" /> : null}
      {data && data.items.length > 0 ? (
        <Card className="overflow-hidden p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="border-b border-border bg-surface-muted text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">Business</th>
                  <th className="px-4 py-3 font-medium">Location</th>
                  <th className="px-4 py-3 font-medium">Website</th>
                  <th className="px-4 py-3 font-medium">Lead score</th>
                  <th className="px-4 py-3 font-medium">Recommended service</th>
                  <th className="px-4 py-3 font-medium">Confidence</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.items.map((c) => (
                  <tr key={c.id} className="hover:bg-surface-muted">
                    <td className="px-4 py-3 font-medium">
                      <Link href={`/prospects/${c.id}`} className="hover:underline">
                        {c.business_name}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-muted">{[c.city, c.country].filter(Boolean).join(", ") || "—"}</td>
                    <td className="max-w-[14rem] truncate px-4 py-3">
                      {c.website ? <SafeLink href={c.website}>{displayHost(c.website)}</SafeLink> : "—"}
                    </td>
                    <td className="px-4 py-3">
                      <ScorePill score={c.lead_score} />
                    </td>
                    <td className="px-4 py-3">{c.primary_service ?? "—"}</td>
                    <td className="px-4 py-3 tabular-nums">{formatPercent(c.research_confidence)}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={c.research_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between border-t border-border px-4 py-3 text-sm text-muted">
            <span>
              {offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}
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
