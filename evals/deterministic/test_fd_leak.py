"""The dashboard's hot paths give back every file descriptor they open (decisions 0246 and 0249).

On 2026-12-14 the dashboard died of "Too many open files" after about eleven
hours. Each test runs one path many times with the garbage collector off, so
a connection left to refcounting or a cycle shows up as growth, and asserts
the open count stays within a small constant.

Decision 0249 adds the paths decision 0246 did not drive: a rebuild that
swaps the agent, a call turn and a typed turn over the real SSE handler, a
browser that drops the stream partway, and a Fox job in its lane. All offline,
with fake agents.
"""

from __future__ import annotations

import gc
import http.server
import json
import resource
import socket
import sqlite3
import threading
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import ClassVar

import pytest

from estate.ops import fds

ROUNDS = 30
SLACK = 6   # lazily opened files (a log, a cache) are allowed once, not per round


def _isolated_home(monkeypatch, tmp_path):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.delenv("ESTATE_BASE_URL", raising=False)
    monkeypatch.delenv("ESTATE_EPISODIC_STORE", raising=False)
    from estate.ops import browser_agent
    monkeypatch.setattr(browser_agent, "_agent", None)
    monkeypatch.setattr(browser_agent, "_retired", [])


def _spy_connections(monkeypatch) -> list:
    """Hold every sqlite connection opened from here on. Refcounting would free
    a connection nobody closed and hide the leak; held here, it stays open."""
    opened: list = []
    real = sqlite3.connect

    def spy(*args, **kwargs):
        conn = real(*args, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", spy)
    return opened


def _is_open(conn) -> bool:
    try:
        _ = conn.total_changes   # raises on a closed connection
        return True
    except sqlite3.ProgrammingError:
        return False


def _close_conn(agent) -> None:
    """Tidy up an agent's connection at the end of a test."""
    conn = getattr(agent, "conn", None)
    if conn is not None:
        conn.close()


def _left_open(opened: list) -> int:
    return sum(1 for conn in opened if _is_open(conn))


def _growth(fn, rounds: int = ROUNDS) -> int:
    fn()   # warm-up: first-time imports, schema, caches
    gc.collect()
    before = fds.count()
    gc.disable()
    try:
        for _ in range(rounds):
            fn()
    finally:
        gc.enable()
    return fds.count() - before


def test_the_count_sees_a_file_opened_and_closed(tmp_path):
    before = fds.count()
    with open(tmp_path / "f", "w") as handle:
        assert fds.count() == before + 1
        handle.write("x")
    assert fds.count() == before


def test_check_warns_past_its_share_of_the_soft_limit(monkeypatch):
    warned = []
    monkeypatch.setattr(fds.log, "warning", lambda msg, *args: warned.append(msg % args))
    monkeypatch.setattr(fds, "soft_limit", lambda: 1000)
    quiet = fds.check(warn_at=1.1)
    loud = fds.check(warn_at=0.0)
    assert quiet["open"] > 0 and quiet["soft"] == 1000
    assert 0 < loud["share"] < 1
    assert len(warned) == 1 and "open file descriptors" in warned[0]


def test_raise_limit_lifts_the_soft_limit_and_never_lowers_it():
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft == resource.RLIM_INFINITY:
        pytest.skip("no finite soft limit to raise")
    want = 4096 if hard == resource.RLIM_INFINITY else min(hard, 4096)
    after = fds.raise_limit()
    assert after >= max(soft, want)
    assert fds.raise_limit(target=16) == after   # a lower target never lowers it


class _FakeRlimit:
    """A stand-in for the resource module, so the test runs the same on every
    machine whatever its real limit is."""

    RLIMIT_NOFILE = resource.RLIMIT_NOFILE
    RLIM_INFINITY = resource.RLIM_INFINITY

    def __init__(self, soft, hard):
        self.limits = (soft, hard)
        self.set_calls = 0

    def getrlimit(self, _which):
        return self.limits

    def setrlimit(self, _which, limits):
        self.set_calls += 1
        self.limits = limits


@pytest.mark.parametrize(("soft", "hard", "after"), [
    (256, resource.RLIM_INFINITY, 4096),   # lifted to the target
    (256, 1024, 1024),                     # lifted only as far as the hard limit
    (8192, 10240, 8192),                   # already above: left alone
])
def test_raise_limit_on_a_fake_limit_lifts_it_and_never_lowers_it(monkeypatch, soft, hard, after):
    fake = _FakeRlimit(soft, hard)
    monkeypatch.setattr(fds, "resource", fake)
    assert fds.raise_limit() == after
    assert fds.raise_limit(target=16) == after   # a lower target never lowers it


def test_raise_limit_leaves_an_unlimited_soft_limit_alone(monkeypatch):
    fake = _FakeRlimit(resource.RLIM_INFINITY, resource.RLIM_INFINITY)
    monkeypatch.setattr(fds, "resource", fake)
    assert fds.raise_limit() is None   # unlimited reads as no finite limit
    assert fake.set_calls == 0


def test_the_studio_reads_carry_the_open_count(tmp_path):
    from estate.ops import command

    reads = command.studio(tmp_path, datetime.now(UTC), None)
    assert reads["fds"]["open"] > 0


def test_collect_closes_its_connection(monkeypatch, tmp_path):
    _isolated_home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    assert _growth(dashboard.collect, rounds=10) <= SLACK
    opened = _spy_connections(monkeypatch)
    dashboard.collect()
    assert opened and _left_open(opened) == 0


def test_the_chat_reads_close_their_connections(monkeypatch, tmp_path):
    _isolated_home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    opened = _spy_connections(monkeypatch)

    def reads():
        dashboard.chat_state()
        dashboard.session_action({"action": "list"})
        dashboard.session_action({"action": "history", "id": "default"})
        dashboard.tools_info()
        dashboard.run_query({"sql": "SELECT 1"})
        dashboard.memory_action({"action": "confirm_fact", "id": 1})

    assert _growth(reads) <= SLACK
    assert opened and _left_open(opened) == 0


def test_a_probe_answered_with_an_error_closes_its_socket():
    from estate import services

    class NotFound(http.server.BaseHTTPRequestHandler):
        def do_GET(self):   # noqa: N802 -- the stdlib's name
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NotFound)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/docs"
    try:
        assert services.is_up(url) is True
        assert _growth(lambda: services.is_up(url)) <= SLACK
    finally:
        server.shutdown()
        server.server_close()


# ---- the agent swap (decision 0249) ----------------------------------------------

class _FakeAlfred:
    fail = False

    def __init__(self, settings, conn):
        if _FakeAlfred.fail:
            raise RuntimeError("bad key")
        self.conn = conn

        class _Session:
            session_id = "default"

        self.session = _Session()

    def close(self):
        pass


def _fake_rebuilds(monkeypatch, tmp_path):
    _isolated_home(monkeypatch, tmp_path)
    import estate.app

    monkeypatch.setattr(estate.app, "Alfred", _FakeAlfred)
    monkeypatch.setattr(_FakeAlfred, "fail", False)


def test_a_failed_rebuild_closes_its_connection_and_keeps_the_old_agent(monkeypatch, tmp_path):
    _fake_rebuilds(monkeypatch, tmp_path)
    from estate.ops import browser_agent

    monkeypatch.setattr(_FakeAlfred, "fail", True)
    opened = _spy_connections(monkeypatch)
    assert _growth(browser_agent.rebuild) <= SLACK   # no agent yet: each try opens its own
    assert opened and _left_open(opened) == 0
    assert browser_agent.current() is None

    monkeypatch.setattr(_FakeAlfred, "fail", False)
    assert browser_agent.rebuild() is None
    kept = browser_agent.current()
    monkeypatch.setattr(_FakeAlfred, "fail", True)
    assert browser_agent.rebuild() == "bad key"
    assert browser_agent.current() is kept and _is_open(kept.conn)   # its connection is not the failed one's to close
    _close_conn(kept)


def test_a_rebuild_hands_the_old_connection_on_and_leaves_one_open(monkeypatch, tmp_path):
    _fake_rebuilds(monkeypatch, tmp_path)
    from estate.ops import browser_agent

    opened = _spy_connections(monkeypatch)
    assert browser_agent.rebuild() is None
    first = browser_agent.current()
    assert browser_agent.rebuild() is None
    assert browser_agent.current() is not first
    assert browser_agent.current().conn is first.conn
    assert _growth(browser_agent.rebuild) <= SLACK
    live = browser_agent.current()
    assert len(opened) == 1 and _left_open(opened) == 1 and _is_open(live.conn)
    _close_conn(live)


def test_the_real_alfred_close_leaves_the_handed_on_connection_open(tmp_path):
    """rebuild calls old.close() after handing old.conn to the new agent. The
    fake's close() does nothing, so this checks the real one: it stops MCP
    servers and never touches the connection the live agent now holds."""
    from estate.app import Alfred
    from estate.db import connect

    conn = connect(tmp_path, check_same_thread=False)
    bridge = SimpleNamespace(closed=False)
    bridge.close = lambda: setattr(bridge, "closed", True)
    Alfred.close(SimpleNamespace(mcp_bridge=bridge, conn=conn))
    assert bridge.closed and _is_open(conn)
    conn.close()


def test_a_verdict_that_took_the_agent_before_a_swap_still_reads(monkeypatch, tmp_path):
    """approval_verdict calls get_agent() one line before agent_lock. A swap
    that lands between them must not leave it on a closed connection."""
    _fake_rebuilds(monkeypatch, tmp_path)
    from estate.ops import browser_agent

    assert browser_agent.rebuild() is None
    taken = browser_agent.current()          # the verdict's get_agent()
    assert browser_agent.rebuild() is None   # a swap lands in the gap
    assert browser_agent.agent_lock.acquire(blocking=False)
    try:
        assert taken.conn.execute("SELECT 1").fetchone()[0] == 1
    finally:
        browser_agent.agent_lock.release()
    _close_conn(browser_agent.current())


def test_a_rebuild_on_a_moved_home_waits_for_its_borrower(monkeypatch, tmp_path):
    """The old connection is retired, never closed while `first` (a borrower)
    still holds it. test_swap_close.py shows it closes once he lets go."""
    _fake_rebuilds(monkeypatch, tmp_path / "a")
    from estate.ops import browser_agent

    assert browser_agent.rebuild() is None
    first = browser_agent.current()
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "b"))
    assert browser_agent.rebuild() is None
    assert browser_agent.current().conn is not first.conn
    assert _is_open(first.conn)   # a borrower still holds it: never closed under one
    _close_conn(first)
    _close_conn(browser_agent.current())


@pytest.mark.parametrize("lane", ["turn", "fox"])
def test_a_rebuild_waits_for_a_running_turn(monkeypatch, tmp_path, lane):
    _fake_rebuilds(monkeypatch, tmp_path)
    from estate.ops import browser_agent

    assert browser_agent.rebuild() is None
    first = browser_agent.current()
    if lane == "turn":
        browser_agent.agent_lock.acquire()
    else:
        assert browser_agent.fox_lock.take(9001)   # a Fox job is building
    try:   # a turn is running on the old agent
        swap = threading.Thread(target=browser_agent.rebuild)
        swap.start()
        time.sleep(0.2)
        assert swap.is_alive() and browser_agent.current() is first
    finally:
        if lane == "turn":
            browser_agent.agent_lock.release()
        else:
            browser_agent.fox_lock.give_back(9001)
    swap.join(timeout=5)
    assert not swap.is_alive()
    assert browser_agent.current() is not first and _is_open(first.conn)
    _close_conn(browser_agent.current())


# ---- the call and the SSE stream (decision 0249) ---------------------------------

class _FakeAgent:
    """Answers a turn in a few streamed tokens. `hold` makes it wait for the
    browser to go before it streams, so the writes meet a closed socket."""

    settings = SimpleNamespace(provider="anthropic", model="m", small_model="s")
    hold: threading.Event | None = None
    spoken: ClassVar[list] = []

    def respond(self, message, observer=None, **kw):
        _FakeAgent.spoken.append(kw.get("spoken", False))
        if _FakeAgent.hold is not None:
            _FakeAgent.hold.wait(timeout=5)
        for word in ("one ", "two ", "three"):
            observer("token", {"text": word})
        return SimpleNamespace(reply="one two three", tool_calls=[], iterations=1,
                               read_first=[], used=[], receipt=None)


def _fake_turns(monkeypatch, tmp_path):
    _isolated_home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    agent = _FakeAgent()
    monkeypatch.setattr(dashboard, "get_agent", lambda: agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(dashboard, "_switched", lambda agent: False)
    monkeypatch.setattr(_FakeAgent, "hold", None)
    monkeypatch.setattr(_FakeAgent, "spoken", [])
    return dashboard


def _serve(dashboard):
    """The dashboard's own Handler on a free port, and a semaphore released
    each time a request has been handled and its socket given back."""
    handled = threading.Semaphore(0)

    class Counted(dashboard.Handler):
        def finish(self):
            try:
                super().finish()
            finally:
                handled.release()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Counted)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handled


def _post_stream(port: int, payload: dict) -> socket.socket:
    body = json.dumps(payload).encode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /api/chat/stream HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Content-Type: application/json\r\n"
                 + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
    return sock


def _read_all(sock: socket.socket) -> bytes:
    got = b""
    while chunk := sock.recv(65536):
        got += chunk
    return got


def test_a_call_turn_over_the_stream_gives_back_its_files(monkeypatch, tmp_path):
    dashboard = _fake_turns(monkeypatch, tmp_path)
    opened = _spy_connections(monkeypatch)
    server, handled = _serve(dashboard)
    port = server.server_address[1]
    said: list = []
    n = iter(range(1000))

    def call():
        with _post_stream(port, {"message": f"hello {next(n)}", "channel": "voice"}) as sock:
            said.append(_read_all(sock))
        assert handled.acquire(timeout=5)

    try:
        assert _growth(call) <= SLACK
    finally:
        server.shutdown()
        server.server_close()
    assert _FakeAgent.spoken and all(_FakeAgent.spoken)   # each went as a call turn
    assert all(b'"done"' in reply and b"one two three" in reply for reply in said)
    assert _left_open(opened) == 0


def test_a_browser_that_drops_the_stream_partway_leaks_nothing(monkeypatch, tmp_path):
    dashboard = _fake_turns(monkeypatch, tmp_path)
    opened = _spy_connections(monkeypatch)
    server, handled = _serve(dashboard)
    port = server.server_address[1]
    n = iter(range(1000))

    def drop():
        _FakeAgent.hold = threading.Event()
        sock = _post_stream(port, {"message": f"hello {next(n)}"})
        first = sock.recv(65536)   # the headers and the turn's first event
        sock.close()               # the browser navigates away
        _FakeAgent.hold.set()      # only now does the reply stream
        assert first.startswith(b"HTTP/1.")
        assert handled.acquire(timeout=5)

    try:
        assert _growth(drop, rounds=15) <= SLACK
    finally:
        server.shutdown()
        server.server_close()
    from estate.ops import browser_agent
    assert not browser_agent.agent_lock.locked()   # the turn finished and let go
    assert _left_open(opened) == 0


def test_a_turn_whose_emit_raises_still_lets_go_of_the_agent(monkeypatch, tmp_path):
    dashboard = _fake_turns(monkeypatch, tmp_path)
    from estate.ops import browser_agent

    n = iter(range(1000))

    def broken(kind, ev):
        if kind == "token":
            raise BrokenPipeError("gone")

    def turn():
        with pytest.raises(BrokenPipeError):
            dashboard.chat_stream(f"hello {next(n)}", broken, source="voice", spoken=True)

    assert _growth(turn) <= SLACK
    assert not browser_agent.agent_lock.locked()


# ---- Fox's job lanes (decision 0249) --------------------------------------------

def test_a_fox_job_in_its_lane_gives_back_its_connection_and_lane(monkeypatch, tmp_path):
    from estate.ops import dashboard
    from estate.runtime import jobs, yard

    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard, "fox_lock", yard.Lanes(yard.JOBS, home=lambda: tmp_path))
    monkeypatch.setattr(dashboard, "_fox_next", list)
    built: list = []

    def build(conn, settings, job_id, message, emit, source, session_id=""):
        built.append(job_id)
        jobs.move(conn, job_id, jobs.FAILED, reason="a fake build")   # out of the way of the next
        emit("done", {"reply": "built", "agent": "fox", "job": job_id})
        return jobs.get(conn, job_id)

    monkeypatch.setattr(dashboard, "_fox_build", build)
    opened = _spy_connections(monkeypatch)
    assert _growth(lambda: dashboard._fox_turn("Fox, build it", lambda kind, ev: None,
                                               "dashboard")) <= SLACK
    assert len(built) == ROUNDS + 1
    assert dashboard.fox_lock.held() == []
    assert opened and _left_open(opened) == 0
