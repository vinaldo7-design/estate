"""A moved-home swap closes the old agent's connection, never under a borrower.

Decision 0249, Gordon's third check of PR 201: `browser_agent.rebuild()` must
close the old agent's connection once the new agent is in place. On a
same-home swap the new agent takes the old connection over, so there is no
second one. On a moved home the old one is retired and closed as soon as
nothing but the retired list holds it: at once when no one borrowed the old
agent, else at the first sweep after the borrower lets go.

Offline: Alfred is a fake that only keeps its connection.
"""

from __future__ import annotations

import sqlite3
import weakref
from typing import ClassVar

import pytest


class _FakeAlfred:
    def __init__(self, settings, conn):
        self.conn = conn

        class _Session:
            session_id = "default"

        self.session = _Session()

    def close(self):
        pass


class _Tracked(sqlite3.Connection):
    """A connection that notes its own close(), so a test can tell an explicit
    close from one freed by refcounting, without holding it open itself."""
    closed: ClassVar[set] = set()

    def close(self):
        _Tracked.closed.add(self.serial)
        super().close()


@pytest.fixture
def swaps(monkeypatch, tmp_path):
    """The browser agent with a fake Alfred, homed in tmp_path/a, and weak
    references to every connection opened from here on."""
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "a"))
    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.delenv("ESTATE_BASE_URL", raising=False)
    monkeypatch.delenv("ESTATE_EPISODIC_STORE", raising=False)
    import estate.app
    from estate.ops import browser_agent

    monkeypatch.setattr(estate.app, "Alfred", _FakeAlfred)
    monkeypatch.setattr(browser_agent, "_agent", None)
    monkeypatch.setattr(browser_agent, "_retired", [])
    monkeypatch.setattr(_Tracked, "closed", set())
    made: list = []
    real = sqlite3.connect

    def spy(*args, **kwargs):
        kwargs.setdefault("factory", _Tracked)
        conn = real(*args, **kwargs)
        conn.serial = len(made)
        made.append(weakref.ref(conn))
        return conn

    monkeypatch.setattr(sqlite3, "connect", spy)
    yield browser_agent, made
    live = browser_agent.current()
    if live is not None:
        live.conn.close()


def test_a_rebuild_on_a_moved_home_closes_the_old_connection(swaps, monkeypatch, tmp_path):
    browser_agent, made = swaps
    assert browser_agent.rebuild() is None
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "b"))
    assert browser_agent.rebuild() is None   # nothing else holds the old agent
    assert len(made) == 2 and _Tracked.closed == {0}   # the old one closed, the live one open
    assert browser_agent._retired == []
    assert browser_agent.current().conn.execute("SELECT 1").fetchone()[0] == 1


def test_a_moved_home_connection_waits_for_its_borrower_then_closes(swaps, monkeypatch, tmp_path):
    """approval_verdict takes the agent before agent_lock: a swap in that gap
    must leave the borrower a working connection, and close it once he goes."""
    browser_agent, _ = swaps
    assert browser_agent.rebuild() is None
    held = browser_agent.current()            # the verdict's get_agent()
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "b"))
    assert browser_agent.rebuild() is None   # a swap lands in the gap
    assert 0 not in _Tracked.closed
    assert held.conn.execute("SELECT 1").fetchone()[0] == 1   # never closed under him
    browser_agent.get_agent()                 # a sweep while he still holds it
    assert 0 not in _Tracked.closed
    del held                                  # the verdict returns
    browser_agent.get_agent()                 # the next sweep closes it
    assert _Tracked.closed == {0} and browser_agent._retired == []


def test_a_same_home_swap_keeps_one_connection_open(swaps):
    """No second connection exists to close: the new agent holds the old one."""
    browser_agent, made = swaps
    assert browser_agent.rebuild() is None
    first = browser_agent.current().conn
    assert browser_agent.rebuild() is None
    assert browser_agent.current().conn is first
    assert len(made) == 1 and _Tracked.closed == set() and browser_agent._retired == []
