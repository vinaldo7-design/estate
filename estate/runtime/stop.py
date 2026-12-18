"""Stopping a running turn from the dashboard.

Each agent runs one turn at a time under its own lock (decision 0075: Alfred's
agent_lock, Fox's fox_lock), so each has its own stop request. The Stop button
posts to /api/chat/stop with the agent whose turn it shows, which calls
`request(agent)`; that agent's turn sees it and ends, and the other agent's
turn carries on. With no agent named, the request is Alfred's, as before:

  - on the Claude plan, plan_route.run_turn polls `requested()` and cancels the
    SDK query, which closes Claude Code's subprocess
  - on the API, the turn's observer calls `check()` on every event, and the
    TurnStopped it raises unwinds run_loop from the next model delta or tool

Fox can build several jobs at once (decision 0211), so each job also has its
own stop request: `request_job(job_id)` ends that job's turn only, and
`job_requested(job_id)` is also true while the Fox-wide request is set.

Either way the turn is kept, marked stopped, with whatever it wrote so far.
A new turn clears the request first, so a late click never stops the next one.

TurnStopped is a BaseException on purpose: run_loop and the tools catch
Exception to fall back or report, and a stop must pass through all of them.
"""

from __future__ import annotations

import threading

NOTE = "Stopped by you. Nothing after this point ran."

ALFRED, FOX, ORACLE, GORDON = "alfred", "fox", "oracle", "gordon"
_requests = {ALFRED: threading.Event(), FOX: threading.Event(), ORACLE: threading.Event(),
             GORDON: threading.Event()}
_requested = _requests[ALFRED]   # Alfred's; kept by name for older callers


class TurnStopped(BaseException):
    """The person pressed Stop."""


def _event(agent: str) -> threading.Event:
    return _requests.get(agent, _requests[ALFRED])


def request(agent: str = ALFRED) -> None:
    _event(agent).set()


def clear(agent: str = ALFRED) -> None:
    _event(agent).clear()


def requested(agent: str = ALFRED) -> bool:
    return _event(agent).is_set()


_job_requests: dict[int, threading.Event] = {}
_job_lock = threading.Lock()


def _job_event(job_id: int) -> threading.Event:
    with _job_lock:
        return _job_requests.setdefault(int(job_id), threading.Event())


def request_job(job_id: int) -> None:
    _job_event(job_id).set()


def clear_job(job_id: int) -> None:
    _job_event(job_id).clear()


def job_requested(job_id: int) -> bool:
    """True when this job's own request is set, or Fox's whole-agent one is."""
    return _job_event(job_id).is_set() or requested(FOX)


def check(agent: str = ALFRED) -> None:
    if _event(agent).is_set():
        raise TurnStopped


def wait(seconds: float, agent: str = ALFRED) -> None:
    """Sleep up to `seconds`, ending at once with TurnStopped if Stop is
    pressed meanwhile (a retry's backoff, estate/runtime/model_retry.py)."""
    if _event(agent).wait(max(seconds, 0)):
        raise TurnStopped


def reply(partial: str) -> str:
    """What a stopped turn says: what it had written, then the note."""
    partial = (partial or "").strip()
    return f"{partial}\n\n{NOTE}" if partial else NOTE


class _Messages:
    def __init__(self, inner) -> None:
        self._inner = inner

    def create(self, **kwargs):
        check()
        return self._inner.create(**kwargs)

    def __getattr__(self, name):
        attr = getattr(self._inner, name)   # stream, when the client has it
        if name != "stream":
            return attr

        def stream(**kwargs):
            check()
            return attr(**kwargs)
        return stream


class Guarded:
    """A model client that checks for a stop before every call, so a stop
    pressed while a tool runs never pays for one more model call."""

    def __init__(self, client) -> None:
        self._client = client
        self.messages = _Messages(client.messages)

    def __getattr__(self, name):
        return getattr(self._client, name)
