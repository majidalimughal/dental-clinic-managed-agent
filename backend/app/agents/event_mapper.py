"""Turns Managed Agents events into compact, redacted records for the dashboard.

We never store raw web page content or full tool payloads in the event log.
Only short, human-readable summaries and small structured fields are kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.logging import redact

MAX_TEXT = 4000
MAX_SHORT = 300

# Events that carry no useful information for the operator and are not stored.
SKIPPED_TYPES = {"event_start", "event_delta"}


@dataclass
class MappedEvent:
    event_type: str
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    current_task: str | None = None


def _trim(text: str | None, limit: int) -> str:
    if not text:
        return ""
    text = redact(str(text))
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _text_blocks(content: Any) -> str:
    parts: list[str] = []
    for block in content or []:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", "") or "")
    return "\n".join(parts)


def _custom_tool_summary(name: str, data: dict[str, Any]) -> tuple[str, dict[str, Any], str | None]:
    if name == "report_progress":
        msg = _trim(str(data.get("message", "")), MAX_SHORT)
        stage = _trim(str(data.get("stage", "")), 40)
        clinic = _trim(str(data.get("clinic_name") or ""), 120)
        task = f"{msg}" + (f" — {clinic}" if clinic else "")
        return f"Progress ({stage}): {msg}", {"stage": stage, "message": msg, "clinic_name": clinic}, task
    if name == "check_existing_clinic":
        bn = _trim(str(data.get("business_name", "")), 200)
        return f"Checking for duplicates: {bn}", {"business_name": bn}, f"Checking duplicates: {bn}"
    if name == "save_clinic_research":
        bn = _trim(str(data.get("business_name", "")), 200)
        return f"Saving research for {bn}", {"business_name": bn, "website": _trim(str(data.get("website") or ""), 300)}, f"Saving {bn}"
    if name == "finish_research":
        s = _trim(str(data.get("summary", "")), MAX_TEXT)
        return "Agent reported research finished", {"summary": s}, "Finishing research"
    return f"Custom tool: {name}", {}, None


def map_event(event: Any) -> MappedEvent | None:
    """Map an SDK event object to a ``MappedEvent`` (or ``None`` to skip it)."""
    etype = getattr(event, "type", None) or "unknown"
    if etype in SKIPPED_TYPES:
        return None

    if etype == "agent.message":
        text = _trim(_text_blocks(getattr(event, "content", None)), MAX_TEXT)
        return MappedEvent(etype, text or "(agent message)", {"text": text})

    if etype == "agent.thinking":
        return MappedEvent(etype, "Thinking…")

    if etype in ("agent.tool_use", "agent.mcp_tool_use"):
        name = getattr(event, "name", "tool")
        data = getattr(event, "input", {}) or {}
        perm = getattr(event, "evaluated_permission", None)
        payload: dict[str, Any] = {"name": name, "evaluated_permission": perm}
        if name == "web_search":
            q = _trim(str(data.get("query", "")), MAX_SHORT)
            payload["query"] = q
            return MappedEvent(etype, f"Web search: {q}", payload, f"Searching: {q}")
        if name == "web_fetch":
            url = _trim(str(data.get("url", "")), 500)
            payload["url"] = url
            return MappedEvent(etype, f"Fetching page: {url}", payload, f"Reading {url}")
        return MappedEvent(etype, f"Tool call: {name}", payload)

    if etype in ("agent.tool_result", "agent.mcp_tool_result"):
        is_error = bool(getattr(event, "is_error", False))
        summary = "Tool returned an error" if is_error else "Tool result received"
        if is_error:
            summary += ": " + _trim(_text_blocks(getattr(event, "content", None)), MAX_SHORT)
        return MappedEvent(etype, summary, {"is_error": is_error})

    if etype == "agent.custom_tool_use":
        name = getattr(event, "name", "")
        data = getattr(event, "input", {}) or {}
        summary, payload, task = _custom_tool_summary(name, data)
        payload["name"] = name
        return MappedEvent(etype, summary, payload, task)

    if etype == "user.custom_tool_result":
        is_error = bool(getattr(event, "is_error", False))
        text = _trim(_text_blocks(getattr(event, "content", None)), MAX_SHORT)
        return MappedEvent(etype, ("Rejected: " if is_error else "") + (text or "Tool result sent"), {"is_error": is_error})

    if etype == "user.message":
        return MappedEvent(etype, "Instructions sent to the agent")

    if etype == "user.interrupt":
        return MappedEvent(etype, "Interrupt requested")

    if etype == "user.tool_confirmation":
        return MappedEvent(etype, f"Tool confirmation: {getattr(event, 'result', '')}")

    if etype == "session.status_running":
        return MappedEvent(etype, "Agent is running")

    if etype == "session.status_rescheduled":
        return MappedEvent(etype, "Session rescheduled after a retryable error")

    if etype == "session.status_idle":
        reason = getattr(getattr(event, "stop_reason", None), "type", None)
        labels = {
            "end_turn": "Agent finished its turn",
            "requires_action": "Waiting for a tool result",
            "retries_exhausted": "Agent stopped: retries exhausted",
            "budget_reached": "Session paused: budget reached",
            "refusal": "Agent stopped: the model declined to continue",
        }
        return MappedEvent(etype, labels.get(reason or "", f"Agent idle ({reason})"), {"stop_reason": reason})

    if etype == "session.status_terminated":
        return MappedEvent(etype, "Session terminated")

    if etype == "session.error":
        err = getattr(event, "error", None)
        etype_err = getattr(err, "type", "error")
        msg = _trim(getattr(err, "message", "") or "", MAX_SHORT)
        retry = getattr(getattr(err, "retry_status", None), "type", None)
        return MappedEvent(etype, f"Error ({etype_err}): {msg}", {"error_type": etype_err, "message": msg, "retry_status": retry})

    if etype == "span.model_request_end":
        usage = getattr(event, "model_usage", None)
        payload = {}
        if usage is not None:
            payload = {
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
            }
        return MappedEvent(etype, "Model request completed", payload)

    if etype == "span.model_request_start":
        return MappedEvent(etype, "Model request started")

    if etype == "session.usage":
        usage = getattr(event, "usage", None)
        cost = getattr(usage, "list_cost", None)
        payload = {}
        if cost is not None:
            payload = {"list_cost_cents": getattr(cost, "amount", None), "currency": getattr(cost, "currency", None)}
        return MappedEvent(etype, "Usage updated", payload)

    if etype == "agent.thread_context_compacted":
        return MappedEvent(etype, "Context compacted")

    return MappedEvent(etype, etype)
