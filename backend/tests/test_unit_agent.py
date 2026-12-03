"""Agent definition, tool schemas, agent-output validation, provisioning, event mapping."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agents import definitions as defs
from app.agents.event_mapper import map_event
from app.agents.prompts import build_research_brief
from app.core.config import get_settings
from app.models import ResearchProject
from app.schemas.agent_tools import SaveClinicResearchInput
from tests.fakes import FakeSyncResources, ev, idle, text_blocks
from tests.payloads import clinic_payload

# ----------------------------------------------------------------------------- definitions


def test_toolset_disables_sandbox_and_enables_web_tools() -> None:
    toolset = defs.build_toolset()
    assert toolset["type"] == "agent_toolset_20260401"
    assert toolset["default_config"]["enabled"] is False
    assert toolset["default_config"]["permission_policy"] == {"type": "auto"}
    configs = {c["name"]: c for c in toolset["configs"]}
    for name in ("bash", "read", "write", "edit", "glob", "grep"):
        assert configs[name]["enabled"] is False
    assert configs["web_search"]["enabled"] is True
    assert configs["web_fetch"]["enabled"] is True
    assert configs["web_fetch"]["max_content_tokens"] > 0


def test_agent_params() -> None:
    settings = get_settings()
    params = defs.build_agent_params(settings)
    assert params["model"] == {"id": settings.anthropic_model, "effort": settings.anthropic_effort}
    assert "untrusted" in params["system"].lower()
    names = [t.get("name") for t in params["tools"] if t["type"] == "custom"]
    assert names == ["check_existing_clinic", "report_progress", "save_clinic_research", "finish_research"]
    for tool in params["tools"][1:]:
        schema_text = json.dumps(tool["input_schema"])
        assert "$ref" not in schema_text and "$defs" not in schema_text
        assert tool["input_schema"]["type"] == "object"
    # No secrets in anything sent to Anthropic.
    blob = json.dumps(params)
    assert "test-key-not-real" not in blob and "test-jwt-secret" not in blob


def test_environment_params_have_no_secrets_and_cloud_config() -> None:
    env = defs.build_environment_params()
    assert env["config"] == {"type": "cloud", "networking": {"type": "unrestricted"}}
    assert "packages" not in env["config"]


def test_budget_and_agent_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    assert defs.build_budget(settings) == {"type": "limit", "max_list_cost": {"amount": "1000", "currency": "USD"}}
    assert defs.build_session_agent_ref(settings) == "agent_test"
    pinned = settings.model_copy(update={"anthropic_agent_version": 3})
    assert defs.build_session_agent_ref(pinned) == {"type": "agent", "id": "agent_test", "version": 3}
    with pytest.raises(ValueError):
        defs.build_session_agent_ref(settings.model_copy(update={"anthropic_agent_id": None}))


def test_research_brief_contains_inputs_but_no_secrets() -> None:
    project = ResearchProject(
        id=1, name="p", location="London, UK", country="United Kingdom", city="London",
        target_count=30, specialty="Orthodontics", preferred_services=["AI Voice Receptionist"],
    )
    brief = build_research_brief(project, get_settings())
    assert "30" in brief and "London" in brief and "Orthodontics" in brief and "AI Voice Receptionist" in brief
    assert "test-key-not-real" not in brief


# ----------------------------------------------------------------------------- agent output validation


def test_valid_payload_accepted() -> None:
    data = SaveClinicResearchInput.model_validate(clinic_payload())
    assert data.website == "https://www.brightsmile-dental.co.uk/"
    assert data.outreach.primary_service.value == "AI Voice Receptionist"


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda p: p.update(website="javascript:alert(1)"), "website"),
        (lambda p: p.update(phone="call us!"), "phone"),
        (lambda p: p.update(public_email="not-an-email"), "public_email"),
        (lambda p: p.update(source_urls=[]), "source_urls"),
        (lambda p: p["findings"][0].update(source_url=None), "source_url"),
        (lambda p: p["findings"][0].update(confidence=1.5), "confidence"),
        (lambda p: p["outreach"].update(primary_service="Website & SEO"), "primary_service"),
        (lambda p: p["lead_score"]["website_quality"].update(finding_indexes=[99]), "finding_indexes"),
        (lambda p: p.update(business_description="Patient name: John Smith, DOB: 01/02/1980"), "personal or health"),
        (lambda p: p.update(unexpected_field="x"), "unexpected_field"),
        (lambda p: p["outreach"].update(subject_lines=["only one"]), "subject_lines"),
        (lambda p: [f.update(is_verified=False) for f in p["findings"]], "verified"),
        (lambda p: p["recommended_services"][1].update(priority=1), "priorit"),
    ],
)
def test_invalid_agent_output_rejected(mutate, fragment: str) -> None:  # type: ignore[no-untyped-def]
    payload = clinic_payload()
    mutate(payload)
    with pytest.raises(ValidationError) as exc:
        SaveClinicResearchInput.model_validate(payload)
    assert fragment in str(exc.value)


def test_missing_contact_data_is_allowed_as_null() -> None:
    data = SaveClinicResearchInput.model_validate(
        clinic_payload(phone=None, public_email="", address=None, opening_hours=None, contact_url=None)
    )
    assert data.phone is None and data.public_email is None and data.address is None


# ----------------------------------------------------------------------------- provisioning script


def _load_provision_module():  # type: ignore[no-untyped-def]
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts"))
    import provision_managed_agent

    return provision_managed_agent


def test_provision_creates_environment_and_agent() -> None:
    mod = _load_provision_module()
    fake = FakeSyncResources()
    settings = get_settings().model_copy(update={"anthropic_agent_id": None, "anthropic_environment_id": None})
    result = mod.provision(fake, settings, update=False, new_environment=False)
    assert result == {
        "environment_id": "env_new", "environment_action": "created",
        "agent_id": "agent_new", "agent_action": "created", "agent_version": 1,
    }
    names = [c[0] for c in fake.calls]
    assert names == ["environments.create", "agents.create"]


def test_provision_update_uses_existing_ids() -> None:
    mod = _load_provision_module()
    fake = FakeSyncResources()
    result = mod.provision(fake, get_settings(), update=True, new_environment=False)
    assert result["agent_action"] == "updated" and result["agent_id"] == "agent_test"
    assert [c[0] for c in fake.calls] == ["environments.retrieve", "agents.update"]


def test_provision_refuses_to_create_duplicate_agent() -> None:
    mod = _load_provision_module()
    with pytest.raises(SystemExit):
        mod.provision(FakeSyncResources(), get_settings(), update=False, new_environment=False)


# ----------------------------------------------------------------------------- event mapping


def test_event_mapping_redacts_and_summarises() -> None:
    secret = "sk-ant-api03-" + "C" * 40
    m = map_event(ev("agent.message", content=text_blocks(f"Found it {secret}")))
    assert m is not None and secret not in m.summary and secret not in json.dumps(m.payload)

    m = map_event(ev("agent.tool_use", name="web_search", input={"query": "dentists london"}, evaluated_permission="allow"))
    assert m is not None and m.summary == "Web search: dentists london" and m.current_task

    m = map_event(ev("agent.custom_tool_use", name="save_clinic_research", input=clinic_payload()))
    assert m is not None and "Bright Smile Dental" in m.summary
    assert "findings" not in m.payload  # full payload is not stored in the event log

    assert map_event(SimpleNamespace(type="event_delta")) is None
    m = map_event(idle("budget_reached"))
    assert m is not None and "budget" in m.summary.lower()
    err = SimpleNamespace(type="model_overloaded_error", message="overloaded", retry_status=SimpleNamespace(type="retrying"))
    m = map_event(ev("session.error", error=err))
    assert m is not None and m.payload["retry_status"] == "retrying"
