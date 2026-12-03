import { cn } from "@/components/ui";

const KIND: Record<string, { label: string; className: string }> = {
  search: { label: "S", className: "bg-accent-soft text-accent-strong" },
  fetch: { label: "W", className: "bg-accent-soft text-accent-strong" },
  saved: { label: "✓", className: "bg-success-soft text-success" },
  error: { label: "!", className: "bg-danger-soft text-danger" },
  status: { label: "•", className: "bg-surface-muted text-muted" },
  message: { label: "A", className: "bg-surface-muted text-foreground" },
  progress: { label: "→", className: "bg-warning-soft text-warning" },
};

export function eventKind(type: string, payload?: Record<string, unknown>): keyof typeof KIND {
  if (type === "app.clinic_saved" || type === "app.run_completed" || type === "app.research_finished") return "saved";
  if (type === "session.error" || type === "app.run_failed" || type === "app.validation_failed" || type === "app.db_error") return "error";
  if (type === "agent.message") return "message";
  if (type === "agent.tool_use") return payload?.name === "web_fetch" ? "fetch" : "search";
  if (type === "agent.custom_tool_use") return "progress";
  return "status";
}

export function EventIcon({ type, payload }: { type: string; payload?: Record<string, unknown> }) {
  const kind = KIND[eventKind(type, payload)];
  return (
    <span aria-hidden className={cn("mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-semibold", kind.className)}>
      {kind.label}
    </span>
  );
}
