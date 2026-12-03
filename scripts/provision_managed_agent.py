#!/usr/bin/env python3
"""Provision (or update) the DentalReach Managed Agent and its environment.

Run once, from the repository root, with the backend venv active:

    python scripts/provision_managed_agent.py            # create agent + environment
    python scripts/provision_managed_agent.py --update   # push prompt/tool changes to the existing agent
    python scripts/provision_managed_agent.py --dry-run  # print the configuration, no API calls

The script prints the IDs to put in `.env`. It never edits `.env` itself, and
it never prints your API key.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.agents import definitions as defs  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.logging import redact  # noqa: E402


def provision(client: Any, settings: Settings, *, update: bool, new_environment: bool) -> dict[str, Any]:
    """Create/update resources. Returns the IDs. ``client`` is a sync ``anthropic.Anthropic``."""
    result: dict[str, Any] = {}
    agent_params = defs.build_agent_params(settings)

    # --- environment ---------------------------------------------------
    if settings.anthropic_environment_id and not new_environment:
        env = client.beta.environments.retrieve(settings.anthropic_environment_id)
        result["environment_id"] = env.id
        result["environment_action"] = "existing"
    else:
        env = client.beta.environments.create(**defs.build_environment_params())
        result["environment_id"] = env.id
        result["environment_action"] = "created"

    # --- agent -----------------------------------------------------------
    if update:
        if not settings.anthropic_agent_id:
            raise SystemExit("--update needs ANTHROPIC_AGENT_ID in .env")
        agent = client.beta.agents.update(settings.anthropic_agent_id, **agent_params)
        result["agent_action"] = "updated"
    else:
        if settings.anthropic_agent_id:
            raise SystemExit(
                "ANTHROPIC_AGENT_ID is already set in .env. Use --update to change that agent, "
                "or clear the value to create a new one."
            )
        agent = client.beta.agents.create(**agent_params)
        result["agent_action"] = "created"
    result["agent_id"] = agent.id
    result["agent_version"] = agent.version
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", action="store_true", help="update the agent in ANTHROPIC_AGENT_ID")
    parser.add_argument("--new-environment", action="store_true", help="create a new environment even if one is set")
    parser.add_argument("--dry-run", action="store_true", help="print the configuration without calling the API")
    args = parser.parse_args(argv)

    settings = get_settings()

    if args.dry_run:
        print(json.dumps({"environment": defs.build_environment_params(),
                          "agent": {**defs.build_agent_params(settings), "system": "<agents/dental_research_agent.md>"}},
                         indent=2))
        return 0

    if settings.anthropic_api_key is None:
        print("ANTHROPIC_API_KEY is not set. Add it to .env first.", file=sys.stderr)
        return 1

    import anthropic

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key.get_secret_value())
    try:
        result = provision(client, settings, update=args.update, new_environment=args.new_environment)
    except anthropic.APIStatusError as exc:
        print(redact(f"Anthropic API error {exc.status_code}: {exc.message}"), file=sys.stderr)
        return 1
    except anthropic.APIConnectionError:
        print("Could not reach the Anthropic API. Check your network connection.", file=sys.stderr)
        return 1

    print(f"Environment {result['environment_action']}: {result['environment_id']}")
    print(f"Agent {result['agent_action']}: {result['agent_id']} (version {result['agent_version']})")
    print("\nAdd or confirm these lines in your .env, then restart the backend:\n")
    print(f"ANTHROPIC_ENVIRONMENT_ID={result['environment_id']}")
    print(f"ANTHROPIC_AGENT_ID={result['agent_id']}")
    print("# Optional, pins new sessions to this version (leave blank to use the latest):")
    print(f"# ANTHROPIC_AGENT_VERSION={result['agent_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
