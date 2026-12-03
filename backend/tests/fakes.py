"""A scripted, in-memory fake of the Managed Agents surface used by the backend.

It mirrors the SDK calls we use (``beta.sessions.create/retrieve/update/delete``,
``beta.sessions.events.stream/send/list``, ``beta.agents.*`` and
``beta.environments.*``). A test supplies a ``responder`` that reacts to events
the backend sends, by pushing agent events onto the live stream.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

DROP = object()  # pushing this closes the current stream (simulated disconnect)

_ids = itertools.count(1)


def ev(type_: str, **fields: Any) -> SimpleNamespace:
    fields.setdefault("id", f"sevt_{next(_ids)}")
    return SimpleNamespace(type=type_, processed_at=None, **fields)


def text_blocks(text: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(type="text", text=text)]


def idle(reason: str) -> SimpleNamespace:
    return ev("session.status_idle", stop_reason=SimpleNamespace(type=reason))


def custom_tool_use(name: str, data: dict[str, Any]) -> SimpleNamespace:
    return ev("agent.custom_tool_use", name=name, input=data)


class FakeStream:
    def __init__(self, session: FakeRemoteSession) -> None:
        self.session = session
        self.queue: asyncio.Queue[Any] = asyncio.Queue()
        session.streams.append(self)

    async def __aenter__(self) -> FakeStream:
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self in self.session.streams:
            self.session.streams.remove(self)

    def __aiter__(self) -> FakeStream:
        return self

    async def __anext__(self) -> Any:
        item = await asyncio.wait_for(self.queue.get(), timeout=5)
        if item is DROP:
            raise StopAsyncIteration
        return item


class FakeRemoteSession:
    def __init__(self, sid: str, kwargs: dict[str, Any]) -> None:
        self.id = sid
        self.kwargs = kwargs
        self.status = "idle"
        self.history: list[Any] = []
        self.streams: list[FakeStream] = []
        self.sent: list[dict[str, Any]] = []
        self.list_cost_cents = "0"
        self.budget = kwargs.get("budget")

    def push(self, *events: Any, record: bool = True) -> None:
        for item in events:
            if item is not DROP:
                if record:
                    self.history.append(item)
                t = getattr(item, "type", "")
                if t == "session.status_idle":
                    self.status = "idle"
                elif t == "session.status_running":
                    self.status = "running"
                elif t == "session.status_terminated":
                    self.status = "terminated"
            for s in list(self.streams):
                s.queue.put_nowait(item)

    def as_model(self) -> SimpleNamespace:
        return SimpleNamespace(
            id=self.id,
            status=self.status,
            usage=SimpleNamespace(list_cost=SimpleNamespace(amount=self.list_cost_cents, currency="USD")),
            budget=self.budget,
        )


Responder = Callable[["FakeManagedAgents", FakeRemoteSession, dict[str, Any]], None]


class _Events:
    def __init__(self, root: FakeManagedAgents) -> None:
        self.root = root

    async def stream(self, session_id: str, **_: Any) -> FakeStream:
        self.root.stream_opens += 1
        if self.root.stream_errors:
            raise self.root.stream_errors.pop(0)
        return FakeStream(self.root.sessions[session_id])

    async def send(self, session_id: str, *, events: list[dict[str, Any]], **_: Any) -> SimpleNamespace:
        session = self.root.sessions[session_id]
        if not session.streams and self.root.require_stream_before_send:
            self.root.sent_without_stream += 1
        for event in events:
            session.sent.append(event)
            echo_fields = {k: v for k, v in event.items() if k not in ("type", "content")}
            if "content" in event:
                echo_fields["content"] = [SimpleNamespace(**b) for b in event["content"]]
            session.push(ev(event["type"], **echo_fields))
            if self.root.responder is not None:
                self.root.responder(self.root, session, event)
        return SimpleNamespace(data=[])

    def list(self, session_id: str, **_: Any) -> _AsyncList:
        return _AsyncList(list(self.root.sessions[session_id].history))


class _AsyncList:
    def __init__(self, items: list[Any]) -> None:
        self.items = items

    def __aiter__(self) -> Any:
        async def gen() -> Any:
            for item in self.items:
                yield item

        return gen()


class _Sessions:
    def __init__(self, root: FakeManagedAgents) -> None:
        self.root = root
        self.events = _Events(root)

    async def create(self, **kwargs: Any) -> SimpleNamespace:
        if self.root.create_error is not None:
            raise self.root.create_error
        sid = f"sesn_fake_{next(_ids)}"
        session = FakeRemoteSession(sid, kwargs)
        self.root.sessions[sid] = session
        self.root.created.append(kwargs)
        return session.as_model()

    async def retrieve(self, session_id: str, **_: Any) -> SimpleNamespace:
        return self.root.sessions[session_id].as_model()

    async def update(self, session_id: str, **kwargs: Any) -> SimpleNamespace:
        session = self.root.sessions[session_id]
        self.root.updates.append((session_id, kwargs))
        if "budget" in kwargs:
            session.budget = kwargs["budget"]
            if self.root.responder is not None:
                self.root.responder(self.root, session, {"type": "_budget_updated"})
        return session.as_model()

    async def delete(self, session_id: str, **_: Any) -> SimpleNamespace:
        self.root.deleted.append(session_id)
        self.root.sessions.pop(session_id, None)
        return SimpleNamespace(id=session_id, type="session_deleted")


class FakeManagedAgents:
    """Drop-in stand-in for ``AsyncAnthropic`` (only the parts we use)."""

    def __init__(self, responder: Responder | None = None) -> None:
        self.responder = responder
        self.sessions: dict[str, FakeRemoteSession] = {}
        self.created: list[dict[str, Any]] = []
        self.updates: list[tuple[str, dict[str, Any]]] = []
        self.deleted: list[str] = []
        self.create_error: BaseException | None = None
        self.stream_errors: list[BaseException] = []
        self.stream_opens = 0
        self.require_stream_before_send = True
        self.sent_without_stream = 0
        self.beta = SimpleNamespace(sessions=_Sessions(self))

    def only_session(self) -> FakeRemoteSession:
        assert len(self.sessions) == 1, f"expected 1 session, found {len(self.sessions)}"
        return next(iter(self.sessions.values()))


# --------------------------------------------------------------------------- sync fakes for provisioning


class FakeSyncResources:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.beta = SimpleNamespace(
            environments=SimpleNamespace(create=self._env_create, retrieve=self._env_retrieve),
            agents=SimpleNamespace(create=self._agent_create, update=self._agent_update),
        )

    def _env_create(self, **kw: Any) -> SimpleNamespace:
        self.calls.append(("environments.create", kw))
        return SimpleNamespace(id="env_new")

    def _env_retrieve(self, env_id: str, **kw: Any) -> SimpleNamespace:
        self.calls.append(("environments.retrieve", {"id": env_id}))
        return SimpleNamespace(id=env_id)

    def _agent_create(self, **kw: Any) -> SimpleNamespace:
        self.calls.append(("agents.create", kw))
        return SimpleNamespace(id="agent_new", version=1)

    def _agent_update(self, agent_id: str, **kw: Any) -> SimpleNamespace:
        self.calls.append(("agents.update", {"id": agent_id, **kw}))
        return SimpleNamespace(id=agent_id, version=2)
