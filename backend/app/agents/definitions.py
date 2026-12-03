"""Managed Agent + Environment definitions (shared by provisioning and runtime).

Security posture:
* All sandbox tools (bash, read, write, edit, glob, grep) are DISABLED. The
  agent cannot run code or touch a filesystem.
* Only ``web_search`` and ``web_fetch`` (both run on Anthropic's servers) plus
  our custom tools are enabled.
* The environment uses ``unrestricted`` networking, because clinic websites
  can't be listed in advance, and ``limited`` networking also restricts the
  web tools to ``allowed_hosts``. With no sandbox tools enabled, nothing in the
  container can use that egress.
* No secrets, vaults, or credentials are ever attached to the session. Data
  goes back to our backend through custom tools over our own authenticated
  event stream.
"""

from __future__ import annotations

from typing import Any

from app.core.config import AGENT_PROMPT_PATH, Settings
from app.schemas.agent_tools import (
    CheckExistingClinicInput,
    FinishResearchInput,
    ReportProgressInput,
    SaveClinicResearchInput,
    tool_input_schema,
)

AGENT_NAME = "Dental Clinic Prospecting & Research Agent"
AGENT_DESCRIPTION = (
    "Discovers dental clinics from public sources, analyses their websites, "
    "identifies evidence-backed AI/web opportunities, scores leads, and drafts outreach."
)
ENVIRONMENT_NAME = "dentalreach-research"
TOOLSET_TYPE = "agent_toolset_20260401"
SANDBOX_TOOLS = ("bash", "read", "write", "edit", "glob", "grep")
WEB_FETCH_MAX_CONTENT_TOKENS = 30_000

TOOL_CHECK_EXISTING = "check_existing_clinic"
TOOL_REPORT_PROGRESS = "report_progress"
TOOL_SAVE_CLINIC = "save_clinic_research"
TOOL_FINISH = "finish_research"

CUSTOM_TOOL_MODELS = {
    TOOL_CHECK_EXISTING: CheckExistingClinicInput,
    TOOL_REPORT_PROGRESS: ReportProgressInput,
    TOOL_SAVE_CLINIC: SaveClinicResearchInput,
    TOOL_FINISH: FinishResearchInput,
}

CUSTOM_TOOL_DESCRIPTIONS = {
    TOOL_CHECK_EXISTING: (
        "Check whether a dental clinic is already stored in the DentalReach database. "
        "Call this for each candidate BEFORE researching it. Returns whether it exists and, "
        "if so, its stored ID so you can skip it."
    ),
    TOOL_REPORT_PROGRESS: (
        "Send a short progress update to the operator's live dashboard. Call it when starting "
        "a new stage or a new clinic. Returns an acknowledgement."
    ),
    TOOL_SAVE_CLINIC: (
        "Save one fully researched dental clinic: verified business details, evidence-backed "
        "findings, recommended services, proposed category scores, and outreach drafts. The "
        "server validates the payload. If it returns an error, fix the payload as described "
        "and call it again. On success it returns the stored clinic ID and the final server-"
        "computed lead score."
    ),
    TOOL_FINISH: (
        "Call exactly once when the research is complete (target reached, or no more "
        "qualifying clinics found). Provide a short summary."
    ),
}


def load_system_prompt() -> str:
    return AGENT_PROMPT_PATH.read_text(encoding="utf-8")


def build_toolset() -> dict[str, Any]:
    configs: list[dict[str, Any]] = [{"name": name, "enabled": False} for name in SANDBOX_TOOLS]
    configs.append({"name": "web_search", "enabled": True})
    configs.append(
        {"name": "web_fetch", "enabled": True, "max_content_tokens": WEB_FETCH_MAX_CONTENT_TOKENS}
    )
    return {
        "type": TOOLSET_TYPE,
        "default_config": {"enabled": False, "permission_policy": {"type": "auto"}},
        "configs": configs,
    }


def build_custom_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "custom",
            "name": name,
            "description": CUSTOM_TOOL_DESCRIPTIONS[name],
            "input_schema": tool_input_schema(model),
        }
        for name, model in CUSTOM_TOOL_MODELS.items()
    ]


def build_agent_params(settings: Settings) -> dict[str, Any]:
    """Keyword arguments for ``client.beta.agents.create`` / ``.update``."""
    return {
        "name": AGENT_NAME,
        "description": AGENT_DESCRIPTION,
        "model": {"id": settings.anthropic_model, "effort": settings.anthropic_effort},
        "system": load_system_prompt(),
        "tools": [build_toolset(), *build_custom_tools()],
        "metadata": {"app": "dentalreach-ai"},
    }


def build_environment_params() -> dict[str, Any]:
    """Keyword arguments for ``client.beta.environments.create``."""
    return {
        "name": ENVIRONMENT_NAME,
        "description": "DentalReach AI research sessions (web tools only, no sandbox tools).",
        "config": {"type": "cloud", "networking": {"type": "unrestricted"}},
        "metadata": {"app": "dentalreach-ai"},
    }


def build_session_agent_ref(settings: Settings) -> str | dict[str, Any]:
    if not settings.anthropic_agent_id:
        raise ValueError("ANTHROPIC_AGENT_ID is not configured")
    if settings.anthropic_agent_version is not None:
        return {
            "type": "agent",
            "id": settings.anthropic_agent_id,
            "version": settings.anthropic_agent_version,
        }
    return settings.anthropic_agent_id


def build_budget(settings: Settings) -> dict[str, Any]:
    return {
        "type": "limit",
        "max_list_cost": {"amount": settings.session_budget_cents, "currency": "USD"},
    }


def console_session_url(settings: Settings, session_id: str) -> str:
    return (
        f"https://platform.claude.com/workspaces/{settings.anthropic_workspace_id}"
        f"/sessions/{session_id}"
    )
