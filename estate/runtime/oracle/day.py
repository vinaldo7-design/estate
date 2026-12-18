"""Donna by day: a "now" request is served as soon as her lane is free (decision 0160).

The scheduler looks every minute. When a "now" request is waiting and her lane
is free, one thread takes the lane and runs the oldest one (Mr Nair's first).

Two limits. Each request is read in budget steps (reader.STEPS: 60,000 tokens,
then 120,000, then 200,000 at most), a fifth of each kept back for writing up,
so a request that runs out of reading still files what it read. All of today's
"now" requests together may use ORACLE_DAY_TOKENS (default ten million), which
is separate from the night's ORACLE_NIGHT_TOKENS, and no step passes what is
left of it. Past it, a request is filed as out_of_budget with the reason.

A request whose run fails waits RETRY_AFTER, and after MAX_FAILURES is
cancelled with the reason, so a broken one cannot run every minute.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path

from estate.runtime.oracle import desk, lane, reader, requests, store, turns

log = logging.getLogger(__name__)

ENV = "ORACLE_DAY_TOKENS"
DEFAULT_TOKENS = 10_000_000
RETRY_AFTER = timedelta(hours=1)
MAX_FAILURES = 3


def budget(env: Mapping[str, str] = os.environ) -> int:
    raw = (env.get(ENV) or "").replace("_", "").replace(",", "").strip()
    return int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_TOKENS


def _runs(home: Path, request_id: int) -> list[dict]:
    """One request's runs, oldest first."""
    return store.rows(home, "SELECT * FROM runs WHERE kind = 'request' AND desk = ? ORDER BY id",
                      (f"request-{request_id}",))


def spent(home: Path, now: datetime) -> int:
    """The tokens today's runs of "now" requests have used, on the Mac's clock."""
    rows = store.rows(home, "SELECT runs.tokens, runs.started_at FROM runs JOIN requests "
                            "ON runs.desk = 'request-' || requests.id "
                            "WHERE runs.kind = 'request' AND requests.kind = 'now'")
    today = now.astimezone().date()
    return sum(r["tokens"] or 0 for r in rows
               if datetime.fromisoformat(r["started_at"]).astimezone().date() == today)


def _waiting(home: Path, now: datetime) -> list[dict]:
    """The "now" requests that may run, in the order of service."""
    def resting(row: dict) -> bool:
        runs = _runs(home, row["id"])
        return bool(runs) and runs[-1]["status"] == "failed" and (
            now - datetime.fromisoformat(runs[-1]["started_at"]) < RETRY_AFTER)

    return [r for r in requests.due(home, now, kinds=("now",)) if not resting(r)]


def serve(home: Path, req: dict, runner: turns.Runner = turns.plan,
          env: Mapping[str, str] = os.environ, now: datetime | None = None) -> dict:
    """Run one "now" request inside both limits. The caller holds her lane."""
    now = now or datetime.now().astimezone()
    total = budget(env)
    left = total - spent(home, now)
    if left <= 0:
        return requests.out_of_budget(
            home, req["id"], f"today's research budget of {total:,} tokens ({ENV}) is spent. Ask again tomorrow.")
    steps = tuple(dict.fromkeys(min(s, left) for s in reader.STEPS))   # what is left of the day caps each
    cap = steps[-1]

    try:
        done = desk.run_request(home, req, runner, steps)
    except Exception as exc:
        failures = sum(r["status"] == "failed" for r in _runs(home, req["id"]))
        if failures >= MAX_FAILURES:
            requests.drop(home, req["id"], f"its run failed {failures} times, last with {type(exc).__name__}.")
        raise
    runs = _runs(home, req["id"])
    if runs and runs[-1]["status"] == "empty" and runs[-1]["tokens"] >= int(cap * reader.READ_SHARE):
        return requests.out_of_budget(home, req["id"], f"it was stopped at its ceiling of {cap:,} tokens "
                                                       "with nothing found. Ask a narrower question.")
    return done


def start_if_due(home: Path, now: datetime, *, runner: turns.Runner = turns.plan,
                 background: bool = True, env: Mapping[str, str] = os.environ) -> bool:
    """The scheduler's check: serve one waiting "now" request when her lane is
    free. Returns True when one was taken up."""
    now = now if now.tzinfo else now.astimezone()
    if not _waiting(home, now) or not lane.oracle_lock.acquire(blocking=False):
        return False

    def go():
        try:
            # read again under the lock: someone may have just served it
            if waiting := _waiting(home, now):
                serve(home, waiting[0], runner, env, now)
        except Exception:
            log.exception("a daytime research request failed")
        finally:
            lane.oracle_lock.release()

    if background:
        threading.Thread(target=go, name="oracle-day", daemon=True).start()
    else:
        go()
    return True
