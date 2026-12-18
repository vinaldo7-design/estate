"""The browser gateway's agent — one Alfred, shared by every tab.

The dashboard is a gateway like the CLI or Discord: it only moves text. But
unlike those it is multi-threaded (a stdlib ThreadingHTTPServer) and long-lived
across page refreshes, so it needs two things the other gateways don't:

  ONE agent, built lazily on the first chat and reused, behind `agent_lock` so
  turns run one at a time. Correct for a single-user local tool, and required:
  the SQLite connection is shared across worker threads.

  ONE chat thread per dashboard RUN, dated, resumed on restart. Never the
  eternal "default" session — a returning user should see their conversation,
  not an infinite scroll of every chat they have ever had. `maybe_rotate_session`
  handles the other half of that: come back after an idle gap and you get a new
  thread, with the old one one click away in History. (Live bug this fixes: a
  tester came back days later and their new message landed in a week-old
  32-message thread.)

This lives in its own module because two callers mutate the singleton —
dashboard.py builds it for a chat, settings_api rebuilds it when you switch
provider — and a module global can only be rebound by the module that owns it.
Import the MODULE, not the name: `browser_agent.current()` sees the swap,
`from browser_agent import _agent` freezes None forever.
"""

from __future__ import annotations

import gc
import os
import sqlite3
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from estate.config import load_settings
from estate.db import connect
from estate.runtime import yard
from estate.runtime.busy import FlaggedLock

# One shared agent for the browser gateway. Built lazily (first chat), reused
# across the threaded server's workers via a cross-thread connection + a lock
# so chats run one at a time — correct for a single-user local tool. While it
# is held a busy flag is on disk, so the restart supervisor waits (decision 0072).
_agent = None
agent_lock = FlaggedLock("turn")
# Decision 0075: Fox's own lane. His turns hold fox_lock, never agent_lock, so
# Alfred answers while Fox builds. Both raise a "turn" busy flag, so the
# restart supervisor waits for either. Take agent_lock before fox_lock when
# both are needed (rebuild does), never the other way round.
# Decision 0211: his lane is now yard.JOBS lanes, one per job. `locked()`
# still means "Fox is building"; `with fox_lock:` (a rebuild) waits for every
# job to finish and lets no new one start meanwhile.
fox_lock = yard.Lanes(yard.JOBS)
_fox_tracer = None


def fox_tracer(fresh: bool = False):
    """Fox's own Tracer: the same day files as Alfred's, behind the same write
    lock, but its turn and agent are his, so two lanes never mislabel each
    other's lines. `fresh` gives a job its own (decision 0211): a Tracer
    holds one turn at a time, and several jobs now run at once."""
    global _fox_tracer
    if fresh:
        from estate.ops.tracing import Tracer

        own = Tracer(load_settings())
        own.agent = "fox"
        return own
    if _fox_tracer is None:
        from estate.ops.tracing import Tracer

        _fox_tracer = Tracer(load_settings())
        _fox_tracer.agent = "fox"
    return _fox_tracer
_dashboard_session = None  # this dashboard run's chat thread (dated; stable across refreshes)


def dash_session() -> str:
    """The thread new dashboard chats belong to. Resolved once per process:
    RESUME the most recent recent dashboard thread (so a restart keeps the chat
    on screen), else start a fresh dated one. Never the eternal 'default'."""
    global _dashboard_session
    if _dashboard_session is None:
        try:
            conn = connect(load_settings().home)
            _dashboard_session = resume_or_new_session(conn)
            conn.close()
        except Exception:
            _dashboard_session = datetime.now().strftime("dashboard-%Y%m%d-%H%M%S")
    return _dashboard_session


def resume_or_new_session(conn) -> str:
    """Pick this run's thread: RESUME the most recent dashboard thread if its
    last message is still fresh (within the idle window), else start a new dated
    one. Without this, every server restart minted a brand-new empty thread and
    the visible chat 'vanished' (it was only parked under the old id). An idle
    gap still rotates — that's maybe_rotate_session's job once we're running."""
    idle_min = int(os.getenv("ESTATE_SESSION_IDLE_MINUTES", "60"))
    # Match by source, not id prefix: "+ New chat" makes 's-...' ids, so a
    # 'dashboard-%' filter would orphan those threads on restart. Every dashboard
    # message is tagged source='dashboard' — that's the reliable signal.
    row = conn.execute(
        "SELECT session_id, MAX(created_at) AS last_at FROM chat_log "
        "WHERE source='dashboard' GROUP BY session_id "
        "ORDER BY last_at DESC LIMIT 1"
    ).fetchone()
    if row and row["last_at"]:
        try:
            last = datetime.strptime(row["last_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            if idle_min <= 0 or (datetime.now(UTC) - last).total_seconds() <= idle_min * 60:
                return row["session_id"]
        except ValueError:
            pass
    return datetime.now().strftime("dashboard-%Y%m%d-%H%M%S")


def get_agent():
    global _agent, _dashboard_session
    _sweep_retired()   # decision 0249: a borrower of a retired connection may have let go
    if _agent is None:
        from estate.app import Alfred

        settings = load_settings()
        settings.ensure_home()
        conn = connect(settings.home, check_same_thread=False)
        _agent = Alfred(settings=settings, conn=conn)
        # A dashboard run resumes its last recent thread (so a restart/refresh
        # keeps the chat on screen), or starts fresh if that thread is idle.
        # Same id collect() reports, so the dock restores the right conversation.
        _dashboard_session = resume_or_new_session(conn)
        _agent.session.session_id = _dashboard_session
    return _agent


def maybe_rotate_session(agent) -> None:
    """A returning user should get a FRESH thread, not last week's. If the
    current session's newest message is older than ESTATE_SESSION_IDLE_MINUTES
    (default 60), rotate to a new dated session id — the old thread stays one
    click away in History. Live bug: a tester came back days later and their
    new chat landed in a week-old 32-message thread."""
    idle_min = int(os.getenv("ESTATE_SESSION_IDLE_MINUTES", "60"))
    if idle_min <= 0:
        return
    row = agent.conn.execute("SELECT MAX(created_at) FROM chat_log WHERE session_id=?",
                             (agent.session.session_id,)).fetchone()
    if not row or not row[0]:
        return
    try:  # sqlite datetime('now') is UTC "YYYY-MM-DD HH:MM:SS"
        last = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return
    if (datetime.now(UTC) - last).total_seconds() > idle_min * 60:
        agent.session.start_new(datetime.now().strftime("dashboard-%Y%m%d-%H%M%S"))


def current():
    """The shared agent, or None if nobody has chatted yet. Read-only peek —
    use this for status (collect, tools_info) so a page load never pays for
    building an agent nobody asked for."""
    return _agent


def rebuild() -> str | None:
    """Rebuild the shared agent from the CURRENT environment, so a provider or
    model switch is live on the next message. Returns an error string on
    failure — in which case the OLD agent is kept running, because a broken key
    should not also take away the working agent you already had.

    The global is rebound here rather than by the caller: this module owns it,
    and a `global` statement in someone else's file is how two writers end up
    disagreeing about which agent is live.

    Decision 0249: the new agent takes over the old one's connection, so a
    swap opens no file and closes none. A caller that took the old agent just
    before the swap (approval_verdict takes it one line before agent_lock)
    still holds an open connection, because it is the live one. Only a move
    of the home, which no settings switch makes, opens a fresh connection.
    Then the old one is retired: closed at once when nothing else holds it,
    else closed by the first sweep after its last borrower lets go, never
    under one (_sweep_retired)."""
    global _agent, _dashboard_session
    with agent_lock, fox_lock:   # a running Fox turn holds the old agent's client
        old = _agent
        conn = None
        opened = False
        try:
            from estate.app import Alfred

            settings = load_settings()
            settings.ensure_home()
            conn = _reusable_conn(old, settings.home)
            if conn is None:
                conn = connect(settings.home, check_same_thread=False)
                opened = True
            fresh = Alfred(settings=settings, conn=conn)
            # Carry the CONVERSATION across the swap. A settings change swaps the
            # brain, not the thread — but a brand-new Alfred starts on the eternal
            # 'default' session, so without this line switching provider silently
            # dumped you into a different chat and your history vanished from the
            # dock. Same resolution get_agent() uses, so both doors agree.
            fresh.session.session_id = (
                old.session.session_id if old is not None else resume_or_new_session(conn)
            )
            _dashboard_session = fresh.session.session_id
            _agent = fresh
        except (Exception, SystemExit) as exc:   # get_client raises SystemExit
            _agent = old
            if opened:
                conn.close()   # decision 0246: a failed rebuild kept its connection
            return str(exc)
    if old is not None:
        old.close()
        if opened and getattr(old, "conn", None) is not None:
            with _retired_lock:
                _retired.append(old.conn)   # a moved home: the old connection is no one's now
        del old   # rebuild's own hold must not count as a borrower's
    _sweep_retired()
    return None


# Decision 0249: connections a moved-home swap took off the old agent, waiting
# for their last borrower to let go before they are closed.
_retired: list = []
_retired_lock = threading.Lock()


def _holders(seq, i) -> int:
    """References to seq[i], counted the same way for every caller."""
    return sys.getrefcount(seq[i])


def _sweep_retired() -> int:
    """Close each retired connection that nothing but this list holds, and
    return how many. A count calibrated on a connection only a list holds stands
    for "no one else": a borrower's reference (an agent, a memory, a turn) adds
    one, so a connection still in use is never closed under it."""
    if not _retired:
        return 0
    closed = 0
    with _retired_lock:
        gc.collect()   # an old agent held only in its own cycles lets go here
        # A connection holds itself too (its statement cache), so calibrate on one.
        probe = [sqlite3.Connection(":memory:")]
        alone = _holders(probe, 0)
        probe.pop().close()
        i = 0
        while i < len(_retired):
            if _holders(_retired, i) <= alone:
                _retired.pop(i).close()
                closed += 1
            else:
                i += 1
    return closed


def _reusable_conn(old, home):
    """The old agent's connection, when it is open and on the same home
    (decision 0249); None when rebuild must open its own."""
    conn = getattr(old, "conn", None)
    if conn is None:
        return None
    try:   # the file it really has open, so a stale record can never mislead
        main = next(row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main")
        if Path(main).resolve() != (Path(home) / "state.db").resolve():
            return None
    except Exception:   # noqa: BLE001 -- closed, broken or in memory: open a fresh one
        return None
    return conn
