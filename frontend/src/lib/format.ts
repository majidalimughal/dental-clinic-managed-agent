export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
}

/** Only http(s) URLs are ever rendered as links (agent output is untrusted). */
export function safeHref(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function displayHost(url: string | null | undefined): string {
  const href = safeHref(url);
  if (!href) return url ?? "—";
  const u = new URL(href);
  return u.hostname.replace(/^www\./, "") + (u.pathname !== "/" ? u.pathname : "");
}

export function scoreTone(score: number | null | undefined): "high" | "medium" | "low" | "none" {
  if (score === null || score === undefined) return "none";
  if (score >= 60) return "high";
  if (score >= 35) return "medium";
  return "low";
}
