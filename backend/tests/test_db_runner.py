"""Session runner scenarios against the scripted fake Managed Agents API (PostgreSQL)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.broadcaster import broadcaster
from app.agents.runner_registry import registry
from app.agents.session_runner import ResearchRunner
from app.core.config import get_settings
from app.db.session import session_scope
from app.models import (
    AgentSession,
    DentalClinic,
    ProjectStatus,
    ResearchEvent,
    ResearchProject,
    SessionStatus,
)
from app.services import research_control
from tests.conftest import wait_for
from tests.fakes import (
    DROP,
    FakeManagedAgents,
    FakeRemoteSession,
    custom_tool_use,
    ev,
    idle,
    text_blocks,
)
from tests.payloads import clinic_payload

PROGRESS = {"stage": "discovering", "message": "Searching for clinics"}
FINISH = {"summary": "Saved 1 clinic."}


def tool_name_for(session: FakeRemoteSession, use_id: str) -> str:
    for item in session.history:
        if getattr(item, "id", None) == use_id and getattr(item, "type", "") == "agent.custom_tool_use":
            return item.name
    raise AssertionError(f"no custom tool use {use_id}")


def happy_responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
    t = event["type"]
    if t == "user.message":
        s.push(
            ev("session.status_running"),
            ev("agent.message", content=text_blocks("Starting research.")),
            ev("agent.tool_use", name="web_search", input={"query": "dentists London"}, evaluated_permission="allow"),
            ev("agent.tool_result", tool_use_id="x", is_error=False, content=text_blocks("results")),
            custom_tool_use("report_progress", PROGRESS),
            idle("requires_action"),
        )
    elif t == "user.custom_tool_result":
        name = tool_name_for(s, event["custom_tool_use_id"])
        if name == "report_progress":
            s.push(ev("session.status_running"), custom_tool_use("save_clinic_research", clinic_payload()), idle("requires_action"))
        elif name == "save_clinic_research":
            s.push(ev("session.status_running"), custom_tool_use("finish_research", FINISH), idle("requires_action"))
        elif name == "finish_research":
            s.push(ev("session.status_running"), ev("agent.message", content=text_blocks("Done.")), idle("end_turn"))


async def _project(db: AsyncSession, target: int = 1) -> ResearchProject:
    p = ResearchProject(name="t", location="London, UK", country="United Kingdom", city="London",
                        target_count=target, status=ProjectStatus.STARTING, preferred_services=[])
    db.add(p)
    await db.commit()
    return p


def _runner(fake: FakeManagedAgents, project_id: int) -> ResearchRunner:
    return ResearchRunner(project_id, client=fake, settings=get_settings(), broadcaster=broadcaster,
                          reconnect_base_delay=0.01)


async def _status(project_id: int) -> ProjectStatus:
    async with session_scope() as s:
        p = await s.get(ResearchProject, project_id)
        assert p is not None
        return p.status


async def _project_row(project_id: int) -> ResearchProject:
    async with session_scope() as s:
        p = await s.get(ResearchProject, project_id)
        assert p is not None
        return p


async def _count(model, **where: Any) -> int:  # type: ignore[no-untyped-def]
    async with session_scope() as s:
        stmt = select(func.count()).select_from(model)
        for k, v in where.items():
            stmt = stmt.where(getattr(model, k) == v)
        return (await s.execute(stmt)).scalar_one()


def _results(s: FakeRemoteSession) -> list[dict[str, Any]]:
    return [e for e in s.sent if e["type"] == "user.custom_tool_result"]


# ----------------------------------------------------------------------------- happy path


async def test_full_session_happy_path(db: AsyncSession) -> None:
    fake = FakeManagedAgents(happy_responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()

    # Session created with agent, environment, budget and metadata, and no secrets.
    created = fake.created[0]
    assert created["agent"] == "agent_test"
    assert created["environment_id"] == "env_test"
    assert created["budget"] == {"type": "limit", "max_list_cost": {"amount": "1000", "currency": "USD"}}
    assert created["metadata"]["project_id"] == str(project.id)
    assert "test-key-not-real" not in str(created)

    session = fake.only_session()
    # Stream-first: the kickoff was sent while a stream was open.
    assert fake.sent_without_stream == 0
    assert session.sent[0]["type"] == "user.message"
    # Every custom tool call was answered without error.
    results = _results(session)
    assert len(results) == 3 and not any(r["is_error"] for r in results)

    p = await _project_row(project.id)
    assert p.status == ProjectStatus.COMPLETED
    assert p.agent_session_id == session.id
    assert await _count(DentalClinic, project_id=project.id) == 1
    assert await _count(AgentSession, status=SessionStatus.COMPLETED) == 1
    async with session_scope() as s:
        types = (await s.execute(select(ResearchEvent.event_type).order_by(ResearchEvent.id))).scalars().all()
    assert "app.session_created" in types and "app.clinic_saved" in types and "agent.tool_use" in types
    assert types[-1] == "app.run_completed"


async def test_invalid_agent_output_is_rejected_then_corrected(db: AsyncSession) -> None:
    attempts = {"n": 0}

    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            bad = clinic_payload(website="javascript:alert(1)", phone="not a phone")
            s.push(ev("session.status_running"), custom_tool_use("save_clinic_research", bad), idle("requires_action"))
        elif event["type"] == "user.custom_tool_result":
            attempts["n"] += 1
            if event["is_error"]:
                s.push(custom_tool_use("save_clinic_research", clinic_payload()), idle("requires_action"))
            else:
                s.push(idle("end_turn"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()

    results = _results(fake.only_session())
    assert results[0]["is_error"] is True
    msg = results[0]["content"][0]["text"]
    assert "website" in msg and "phone" in msg and "javascript" not in msg.split("Invalid URL")[0]
    assert results[1]["is_error"] is False
    assert await _count(DentalClinic) == 1
    assert await _status(project.id) == ProjectStatus.COMPLETED


async def test_unknown_custom_tool_returns_error(db: AsyncSession) -> None:
    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(custom_tool_use("delete_everything", {}), idle("requires_action"))
        elif event["type"] == "user.custom_tool_result":
            s.push(idle("end_turn"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    assert _results(fake.only_session())[0]["is_error"] is True


async def test_permission_ask_is_denied(db: AsyncSession) -> None:
    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(ev("agent.tool_use", name="web_fetch", input={"url": "https://x.co.uk"}, evaluated_permission="ask"),
                   idle("requires_action"))
        elif event["type"] == "user.tool_confirmation":
            s.push(idle("end_turn"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    confirmations = [e for e in fake.only_session().sent if e["type"] == "user.tool_confirmation"]
    assert len(confirmations) == 1 and confirmations[0]["result"] == "deny"


# ----------------------------------------------------------------------------- failure modes


async def test_session_creation_failure_marks_failed_and_redacts(db: AsyncSession) -> None:
    fake = FakeManagedAgents(happy_responder)
    fake.create_error = RuntimeError("upstream said sk-ant-api03-" + "Z" * 40)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    p = await _project_row(project.id)
    assert p.status == ProjectStatus.FAILED
    assert p.error_message and "ZZZZ" not in p.error_message and "[REDACTED]" in p.error_message


async def test_retries_exhausted_marks_failed_with_error(db: AsyncSession) -> None:
    from types import SimpleNamespace

    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            err = SimpleNamespace(type="model_overloaded_error", message="Model overloaded",
                                  retry_status=SimpleNamespace(type="exhausted"))
            s.push(ev("session.error", error=err), idle("retries_exhausted"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    p = await _project_row(project.id)
    assert p.status == ProjectStatus.FAILED
    assert p.error_message == "Model overloaded"
    assert await _count(AgentSession, status=SessionStatus.FAILED) == 1


async def test_refusal_marks_failed(db: AsyncSession) -> None:
    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(idle("refusal"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    assert await _status(project.id) == ProjectStatus.FAILED


async def test_terminated_session_completes(db: AsyncSession) -> None:
    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(ev("session.status_terminated"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()
    assert await _status(project.id) == ProjectStatus.COMPLETED
    assert await _count(AgentSession, status=SessionStatus.TERMINATED) == 1


async def test_repeated_stream_failures_mark_failed(db: AsyncSession) -> None:
    fake = FakeManagedAgents(happy_responder)
    project = await _project(db)
    runner = _runner(fake, project.id)
    fake.stream_errors = [ConnectionResetError("reset")] * 10
    await runner.start_new_session()
    p = await _project_row(project.id)
    assert p.status == ProjectStatus.FAILED
    assert "Resume" in (p.error_message or "")
    assert fake.stream_opens == get_settings().stream_max_reconnects + 1


# ----------------------------------------------------------------------------- reconnect / resume


async def test_reconnect_replays_history_and_answers_pending_tool(db: AsyncSession) -> None:
    state = {"dropped": False}

    def responder(fake: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(ev("session.status_running"), ev("agent.message", content=text_blocks("Working")))
            # Connection drops, and the tool call is emitted while we are disconnected.
            s.push(DROP)
            state["dropped"] = True
            s.push(custom_tool_use("save_clinic_research", clinic_payload()), idle("requires_action"))
        elif event["type"] == "user.custom_tool_result":
            s.push(ev("session.status_running"), idle("end_turn"))

    fake = FakeManagedAgents(responder)
    project = await _project(db)
    await _runner(fake, project.id).start_new_session()

    assert state["dropped"] and fake.stream_opens >= 2
    session = fake.only_session()
    assert len(_results(session)) == 1  # answered exactly once after the replay
    assert await _count(DentalClinic) == 1
    assert await _status(project.id) == ProjectStatus.COMPLETED
    # Events are de-duplicated by Anthropic event ID.
    async with session_scope() as s:
        ids = (await s.execute(select(ResearchEvent.anthropic_event_id).where(ResearchEvent.anthropic_event_id.isnot(None)))).scalars().all()
    assert len(ids) == len(set(ids))


async def test_transient_stream_error_reconnects(db: AsyncSession) -> None:
    fake = FakeManagedAgents(happy_responder)
    project = await _project(db)
    runner = _runner(fake, project.id)
    original_stream = fake.beta.sessions.events.stream
    calls = {"n": 0}

    async def flaky_stream(session_id: str, **kw: Any):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 2:
            raise ConnectionResetError("network blip")
        return await original_stream(session_id, **kw)

    fake.beta.sessions.events.stream = flaky_stream  # type: ignore[method-assign]

    # Drop the first stream right after kickoff so a reconnect is needed.
    def responder(f: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(DROP)
            s.push(custom_tool_use("finish_research", FINISH), idle("requires_action"))
        elif event["type"] == "user.custom_tool_result":
            s.push(idle("end_turn"))

    fake.responder = responder
    await runner.start_new_session()
    assert calls["n"] >= 3
    assert await _status(project.id) == ProjectStatus.COMPLETED


async def test_attach_after_restart_settles_pending_tool(db: AsyncSession) -> None:
    """Backend restarted while a custom tool call was pending (session would deadlock)."""
    fake = FakeManagedAgents()
    project = await _project(db)
    session_model = await fake.beta.sessions.create(agent="agent_test", environment_id="env_test")
    remote = fake.sessions[session_model.id]
    remote.push(ev("session.status_running"), custom_tool_use("save_clinic_research", clinic_payload()), idle("requires_action"))
    async with session_scope() as s:
        s.add(AgentSession(research_project_id=project.id, managed_agent_session_id=remote.id, status=SessionStatus.RUNNING))
        p = await s.get(ResearchProject, project.id)
        p.status = ProjectStatus.RUNNING
        p.agent_session_id = remote.id

    def responder(f: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.custom_tool_result":
            s.push(ev("session.status_running"), idle("end_turn"))

    fake.responder = responder
    await _runner(fake, project.id).attach()
    assert len(_results(remote)) == 1
    assert await _count(DentalClinic) == 1
    assert await _status(project.id) == ProjectStatus.COMPLETED


async def test_attach_to_already_finished_session_finalizes(db: AsyncSession) -> None:
    fake = FakeManagedAgents()
    project = await _project(db)
    session_model = await fake.beta.sessions.create(agent="agent_test", environment_id="env_test")
    remote = fake.sessions[session_model.id]
    remote.push(ev("session.status_running"), idle("end_turn"))
    async with session_scope() as s:
        s.add(AgentSession(research_project_id=project.id, managed_agent_session_id=remote.id, status=SessionStatus.RUNNING))
    await _runner(fake, project.id).attach()
    assert await _status(project.id) == ProjectStatus.COMPLETED
    assert fake.stream_opens == 1


# ----------------------------------------------------------------------------- control service (stop / resume / delete)


async def test_stop_interrupts_and_marks_stopped(db: AsyncSession, use_fake_runner: FakeManagedAgents) -> None:
    fake = use_fake_runner

    def responder(f: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.push(ev("session.status_running"), ev("agent.tool_use", name="web_search", input={"query": "q"}, evaluated_permission="allow"))
        elif event["type"] == "user.interrupt":
            s.push(idle("end_turn"))  # an interrupted turn also ends with end_turn

    fake.responder = responder
    project = await _project(db)
    project.status = ProjectStatus.DRAFT
    await db.commit()
    settings = get_settings()

    async with session_scope() as s:
        p = await s.get(ResearchProject, project.id)
        await research_control.start_research(s, p, settings, registry)
    await wait_for(lambda: _is(project.id, ProjectStatus.RUNNING))
    await wait_for(lambda: _has_events(project.id, "agent.tool_use"))

    async with session_scope() as s:
        p = await s.get(ResearchProject, project.id)
        await research_control.stop_research(s, p, settings, registry)
    await wait_for(lambda: _is(project.id, ProjectStatus.STOPPED))
    assert any(e["type"] == "user.interrupt" for e in fake.only_session().sent)
    assert await _count(AgentSession, status=SessionStatus.INTERRUPTED) == 1


async def test_budget_pause_then_resume_raises_budget(db: AsyncSession, use_fake_runner: FakeManagedAgents) -> None:
    fake = use_fake_runner

    def responder(f: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            s.list_cost_cents = "1003"
            s.push(ev("session.status_running"), idle("budget_reached"))
        elif event["type"] == "_budget_updated":
            s.push(ev("session.status_running"), idle("end_turn"))

    fake.responder = responder
    project = await _project(db)
    project.status = ProjectStatus.DRAFT
    await db.commit()
    settings = get_settings()
    async with session_scope() as s:
        await research_control.start_research(s, await s.get(ResearchProject, project.id), settings, registry)
    await wait_for(lambda: _is(project.id, ProjectStatus.PAUSED))
    await wait_for(lambda: _runner_done(project.id))

    async with session_scope() as s:
        action = await research_control.resume_research(s, await s.get(ResearchProject, project.id), settings, registry)
    assert "budget" in action.lower()
    sid, kwargs = fake.updates[-1]
    assert kwargs["budget"]["max_list_cost"]["amount"] == str(1003 + 1000)
    await wait_for(lambda: _is(project.id, ProjectStatus.COMPLETED))


async def test_resume_after_early_end_sends_continue(db: AsyncSession, use_fake_runner: FakeManagedAgents) -> None:
    fake = use_fake_runner
    count = {"messages": 0}

    def responder(f: FakeManagedAgents, s: FakeRemoteSession, event: dict[str, Any]) -> None:
        if event["type"] == "user.message":
            count["messages"] += 1
            s.push(ev("session.status_running"), idle("end_turn"))

    fake.responder = responder
    project = await _project(db, target=3)
    project.status = ProjectStatus.DRAFT
    await db.commit()
    settings = get_settings()
    async with session_scope() as s:
        await research_control.start_research(s, await s.get(ResearchProject, project.id), settings, registry)
    await wait_for(lambda: _is(project.id, ProjectStatus.COMPLETED))
    p = await _project_row(project.id)
    assert "0 of 3" in (p.current_task or "")
    await wait_for(lambda: _runner_done(project.id))

    async with session_scope() as s:
        await research_control.resume_research(s, await s.get(ResearchProject, project.id), settings, registry)
    await wait_for(lambda: _count_is(count, 2))
    messages = [e for e in fake.only_session().sent if e["type"] == "user.message"]
    assert "Resuming" in messages[-1]["content"][0]["text"]
    await wait_for(lambda: _is(project.id, ProjectStatus.COMPLETED))


async def test_delete_session(db: AsyncSession, use_fake_runner: FakeManagedAgents) -> None:
    fake = use_fake_runner
    fake.responder = lambda f, s, e: s.push(idle("end_turn")) if e["type"] == "user.message" else None
    project = await _project(db)
    project.status = ProjectStatus.DRAFT
    await db.commit()
    settings = get_settings()
    async with session_scope() as s:
        await research_control.start_research(s, await s.get(ResearchProject, project.id), settings, registry)
    await wait_for(lambda: _is(project.id, ProjectStatus.COMPLETED))
    await wait_for(lambda: _runner_done(project.id))
    sid = (await _project_row(project.id)).agent_session_id
    async with session_scope() as s:
        await research_control.delete_session(s, await s.get(ResearchProject, project.id), settings, registry)
    assert fake.deleted == [sid]
    assert await _count(AgentSession, status=SessionStatus.DELETED) == 1
    assert (await _project_row(project.id)).agent_session_id is None


# ----------------------------------------------------------------------------- helpers


async def _is(project_id: int, status: ProjectStatus) -> bool:
    return await _status(project_id) == status


async def _has_events(project_id: int, event_type: str) -> bool:
    return await _count(ResearchEvent, project_id=project_id, event_type=event_type) > 0


async def _runner_done(project_id: int) -> bool:
    return not registry.is_active(project_id)


async def _count_is(counter: dict[str, int], n: int) -> bool:
    return counter["messages"] >= n
