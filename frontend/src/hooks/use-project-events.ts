"use client";

import { useEffect, useState } from "react";

import { eventsUrl } from "@/lib/api";
import type { ProjectStatusSnapshot, ResearchEvent } from "@/types/api";

const MAX_EVENTS = 1000;

interface StreamState {
  projectId: number | null;
  events: ResearchEvent[];
  status: ProjectStatusSnapshot | null;
  connected: boolean;
}

const EMPTY: StreamState = { projectId: null, events: [], status: null, connected: false };

/**
 * Subscribes to the backend's Server-Sent Events stream for a project.
 * The browser's EventSource reconnects automatically and sends Last-Event-ID,
 * which the backend uses to replay any events missed while disconnected.
 */
export function useProjectEvents(projectId: number | null) {
  const [state, setState] = useState<StreamState>(EMPTY);

  useEffect(() => {
    if (projectId === null) return;
    const source = new EventSource(eventsUrl(projectId), { withCredentials: true });
    // State from a previous project is discarded the first time this stream updates it.
    const forThis = (prev: StreamState): StreamState => (prev.projectId === projectId ? prev : { ...EMPTY, projectId });

    source.onopen = () => setState((prev) => ({ ...forThis(prev), connected: true }));
    source.onerror = () => setState((prev) => ({ ...forThis(prev), connected: false }));
    source.addEventListener("agent_event", (msg) => {
      let event: ResearchEvent;
      try {
        event = JSON.parse((msg as MessageEvent<string>).data) as ResearchEvent;
      } catch {
        return;
      }
      setState((prev) => {
        const base = forThis(prev);
        if (base.events.some((e) => e.id === event.id)) return base;
        const events = [...base.events, event];
        return { ...base, events: events.length > MAX_EVENTS ? events.slice(events.length - MAX_EVENTS) : events };
      });
    });
    source.addEventListener("status", (msg) => {
      try {
        const status = JSON.parse((msg as MessageEvent<string>).data) as ProjectStatusSnapshot;
        setState((prev) => ({ ...forThis(prev), status }));
      } catch {
        /* ignore malformed event */
      }
    });

    return () => source.close();
  }, [projectId]);

  const current = state.projectId === projectId ? state : EMPTY;
  return { events: current.events, status: current.status, connected: current.connected };
}
