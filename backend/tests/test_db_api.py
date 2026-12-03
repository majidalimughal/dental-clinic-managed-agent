"""HTTP API tests: auth, CSRF, validation, research flow, clinics, outreach, dashboard, SSE, DB failures."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runner_registry import registry
from app.db import session as db_session
from app.models import ProjectStatus, ResearchProject
from app.schemas.agent_tools import SaveClinicResearchInput
from app.services import research_ingest
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, CSRF, wait_for
from tests.fakes import FakeManagedAgents, FakeRemoteSession, custom_tool_use, ev, idle
from tests.payloads import clinic_payload

API = "/api/v1"


# ----------------------------------------------------------------------------- auth & CSRF


async def test_login_sets_httponly_cookie(client: httpx.AsyncClient, admin) -> None:  # type: ignore[no-untyped-def]
    r = await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, headers=CSRF)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    me = await client.get(f"{API}/auth/me")
    assert me.status_code == 200 and me.json()["email"] == ADMIN_EMAIL
    assert "password" not in me.text


async def test_login_wrong_password_and_unknown_user(client: httpx.AsyncClient, admin) -> None:  # type: ignore[no-untyped-def]
    r1 = await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password"}, headers=CSRF)
    r2 = await client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "x"}, headers=CSRF)
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


async def test_protected_routes_require_auth(client: httpx.AsyncClient) -> None:
    for path in ("/research/projects", "/clinics", "/dashboard/stats", "/auth/me"):
        assert (await client.get(f"{API}{path}")).status_code == 401
    client.cookies.set("dentalreach_session", "forged.token.value")
    assert (await client.get(f"{API}/clinics")).status_code == 401


async def test_csrf_header_required_for_mutations(auth_client: httpx.AsyncClient) -> None:
    body = {"country": "United Kingdom", "city": "London", "target_count": 5}
    assert (await auth_client.post(f"{API}/research/projects", json=body)).status_code == 403
    bad_origin = {**CSRF, "Origin": "https://evil.example.com"}
    assert (await auth_client.post(f"{API}/research/projects", json=body, headers=bad_origin)).status_code == 403
    ok = await auth_client.post(f"{API}/research/projects", json=body, headers={**CSRF, "Origin": "http://localhost:3000"})
    assert ok.status_code == 201


async def test_logout_clears_cookie(auth_client: httpx.AsyncClient) -> None:
    r = await auth_client.post(f"{API}/auth/logout", headers=CSRF)
    assert r.status_code == 200
    assert (await auth_client.get(f"{API}/auth/me")).status_code == 401


async def test_cors_allows_only_frontend_origin(client: httpx.AsyncClient) -> None:
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-requested-with"}
    ok = await client.options(f"{API}/research/projects", headers={**pre, "Origin": "http://localhost:3000"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert ok.headers.get("access-control-allow-credentials") == "true"
    bad = await client.options(f"{API}/research/projects", headers={**pre, "Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in bad.headers


# ----------------------------------------------------------------------------- projects


async def test_create_project_validation(auth_client: httpx.AsyncClient) -> None:
    bad = [
        {"country": "UK", "city": "London", "target_count": 0},
        {"country": "UK", "city": "London", "target_count": 500},
        {"country": "UK", "city": "", "target_count": 5},
        {"country": "UK", "city": "<script>", "target_count": 5},
        {"country": "UK", "city": "London", "target_count": 5, "preferred_services": ["Crypto"]},
        {"country": "UK", "city": "London", "target_count": 5, "extra": 1},
    ]
    for body in bad:
        r = await auth_client.post(f"{API}/research/projects", json=body, headers=CSRF)
        assert r.status_code == 422, body
    good = await auth_client.post(
        f"{API}/research/projects",
        json={"country": "United Kingdom", "city": "London", "target_count": 30, "specialty": "Orthodontics",
              "preferred_services": ["AI Voice Receptionist", "Website & SEO"]},
        headers=CSRF,
    )
    assert good.status_code == 201
    data = good.json()
    assert data["status"] == "draft" and data["name"] == "30 dental clinics in London, United Kingdom"
    listing = await auth_client.get(f"{API}/research/projects")
    assert listing.json()["total"] == 1
    assert (await auth_client.get(f"{API}/research/projects/999")).status_code == 404


async def test_start_requires_managed_agents_config(auth_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    r = await auth_client.post(f"{API}/research/projects", json={"country": "UK", "city": "London", "target_count": 2}, headers=CSRF)
    pid = r.json()["id"]
    settings = get_settings()
    monkeypatch.setattr(settings, "anthropic_agent_id", None)
    r = await auth_client.post(f"{API}/research/projects/{pid}/start", headers=CSRF)
    assert r.status_code == 503
    assert "ANTHROPIC_AGENT_ID" in r.json()["detail"]
    assert "test-key-not-real" not in r.text


def _full_responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
    if event["type"] == "user.message":
        s.push(ev("session.status_running"), custom_tool_use("save_clinic_research", clinic_payload()), idle("requires_action"))
    elif event["type"] == "user.custom_tool_result":
        s.push(idle("end_turn"))


async def test_full_research_flow_via_api(auth_client: httpx.AsyncClient, use_fake_runner: FakeManagedAgents) -> None:
    use_fake_runner.responder = _full_responder
    r = await auth_client.post(f"{API}/research/projects", json={"country": "United Kingdom", "city": "London", "target_count": 1}, headers=CSRF)
    pid = r.json()["id"]

    r = await auth_client.post(f"{API}/research/projects/{pid}/start", headers=CSRF)
    assert r.status_code == 202

    async def done() -> bool:
        d = (await auth_client.get(f"{API}/research/projects/{pid}")).json()
        return d["status"] == "completed" and not d["runner_attached"]

    await wait_for(done)
    detail = (await auth_client.get(f"{API}/research/projects/{pid}")).json()
    assert detail["clinics_found"] == 1
    assert detail["console_url"].startswith("https://platform.claude.com/workspaces/default/sessions/")
    assert len(detail["sessions"]) == 1

    # Starting again while running is rejected, and stopping a finished project is a 409.
    assert (await auth_client.post(f"{API}/research/projects/{pid}/stop", headers=CSRF)).status_code == 409

    history = (await auth_client.get(f"{API}/research/projects/{pid}/events/history")).json()
    assert any(e["event_type"] == "app.clinic_saved" for e in history)


async def test_double_start_rejected(auth_client: httpx.AsyncClient, use_fake_runner: FakeManagedAgents) -> None:
    use_fake_runner.responder = lambda f, s, e: s.push(ev("session.status_running")) if e["type"] == "user.message" else None
    pid = (await auth_client.post(f"{API}/research/projects", json={"country": "UK", "city": "Leeds", "target_count": 1}, headers=CSRF)).json()["id"]
    assert (await auth_client.post(f"{API}/research/projects/{pid}/start", headers=CSRF)).status_code == 202
    assert (await auth_client.post(f"{API}/research/projects/{pid}/start", headers=CSRF)).status_code == 409
    await registry.shutdown()


# ----------------------------------------------------------------------------- clinics & outreach


async def _seed_clinics(db: AsyncSession) -> list[int]:
    ids = []
    for name, site, city in [
        ("Bright Smile Dental", "https://brightsmile-dental.co.uk", "London"),
        ("Harbour Dental Care", "https://harbour-dental.co.uk", "Bristol"),
    ]:
        r = await research_ingest.save_clinic_research(
            db, SaveClinicResearchInput.model_validate(clinic_payload(business_name=name, website=site, city=city)),
            project_id=None,
        )
        ids.append(r.clinic_id)
    await db.commit()
    return ids


async def test_list_and_filter_clinics(auth_client: httpx.AsyncClient, db: AsyncSession) -> None:
    await _seed_clinics(db)
    all_ = (await auth_client.get(f"{API}/clinics")).json()
    assert all_["total"] == 2
    assert all_["items"][0]["primary_service"] == "AI Voice Receptionist"
    assert (await auth_client.get(f"{API}/clinics", params={"city": "bristol"})).json()["total"] == 1
    assert (await auth_client.get(f"{API}/clinics", params={"q": "harbour"})).json()["total"] == 1
    assert (await auth_client.get(f"{API}/clinics", params={"q": "%"})).json()["total"] == 0  # LIKE wildcards escaped
    assert (await auth_client.get(f"{API}/clinics", params={"min_score": 101})).status_code == 422
    assert (await auth_client.get(f"{API}/clinics", params={"service": "Website & SEO"})).json()["total"] == 0
    page = (await auth_client.get(f"{API}/clinics", params={"limit": 1, "offset": 1})).json()
    assert len(page["items"]) == 1 and page["total"] == 2


async def test_clinic_detail_has_evidence_and_breakdown(auth_client: httpx.AsyncClient, db: AsyncSession) -> None:
    cid = (await _seed_clinics(db))[0]
    d = (await auth_client.get(f"{API}/clinics/{cid}")).json()
    assert len(d["findings"]) == 3 and d["findings"][0]["source_url"]
    assert d["score_breakdown"]["total"] == d["lead_score"]
    assert len(d["score_breakdown"]["categories"]) == 5
    assert d["outreach_draft"]["approval_status"] == "draft"
    assert (await auth_client.get(f"{API}/clinics/9999")).status_code == 404


async def test_outreach_edit_and_approve(auth_client: httpx.AsyncClient, db: AsyncSession) -> None:
    cid = (await _seed_clinics(db))[0]
    o = (await auth_client.get(f"{API}/clinics/{cid}/outreach")).json()
    assert o["approval_status"] == "draft"

    r = await auth_client.patch(f"{API}/clinics/{cid}/outreach", json={"approval_status": "approved"}, headers=CSRF)
    assert r.status_code == 200 and r.json()["approval_status"] == "approved" and r.json()["approved_at"]

    r = await auth_client.patch(f"{API}/clinics/{cid}/outreach", json={"initial_email": "Edited <b>text</b>"}, headers=CSRF)
    assert r.json()["approval_status"] == "draft"  # edits require re-approval
    assert r.json()["initial_email"] == "Edited <b>text</b>"  # stored as text; the UI renders it escaped

    assert (await auth_client.patch(f"{API}/clinics/{cid}/outreach", json={}, headers=CSRF)).status_code == 422
    assert (await auth_client.patch(f"{API}/clinics/{cid}/outreach", json={"approval_status": "sent"}, headers=CSRF)).status_code == 422
    assert (await auth_client.patch(f"{API}/clinics/{cid}/outreach", json={"approval_status": "approved"})).status_code == 403


async def test_dashboard_stats(auth_client: httpx.AsyncClient, db: AsyncSession) -> None:
    await _seed_clinics(db)
    s = (await auth_client.get(f"{API}/dashboard/stats")).json()
    assert s["total_clinics"] == 2
    assert s["voice_receptionist_opportunities"] == 2
    assert s["drafts_awaiting_review"] == 2
    assert s["average_lead_score"] is not None


# ----------------------------------------------------------------------------- SSE


async def test_sse_replays_events_after_last_event_id(auth_client: httpx.AsyncClient, db: AsyncSession) -> None:
    from app.api.v1.research import stream_events
    from app.repositories import events as event_repo

    p = ResearchProject(name="p", location="x", country="UK", city="London", target_count=1,
                        status=ProjectStatus.RUNNING, preferred_services=[])
    db.add(p)
    await db.flush()
    ids = []
    for i in range(3):
        e = await event_repo.add_event(db, project_id=p.id, event_type="agent.message", summary=f"msg {i}")
        ids.append(e.id)
    await db.commit()

    calls = {"n": 0}

    async def is_disconnected() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    request = SimpleNamespace(is_disconnected=is_disconnected)
    response = await stream_events(p.id, request, registry, None, last_event_id=str(ids[0]), after=0)  # type: ignore[arg-type]
    chunks = []
    async for item in response.body_iterator:
        chunks.append(item)
    agent_events = [c for c in chunks if isinstance(c, dict) and c.get("event") == "agent_event"]
    assert [json.loads(c["data"])["summary"] for c in agent_events] == ["msg 1", "msg 2"]
    status = [c for c in chunks if isinstance(c, dict) and c.get("event") == "status"]
    assert json.loads(status[0]["data"])["status"] == "running"


async def test_sse_requires_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/research/projects/1/events")).status_code == 401


# ----------------------------------------------------------------------------- failures


async def test_database_unavailable_returns_503(auth_client: httpx.AsyncClient) -> None:
    db_session.init_engine("postgresql+asyncpg://nobody:wrong@127.0.0.1:1/none")
    r = await auth_client.get(f"{API}/clinics")
    assert r.status_code == 503
    assert "wrong" not in r.text and "nobody" not in r.text


async def test_health(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["database"] is True
    assert "x-content-type-options" in r.headers
