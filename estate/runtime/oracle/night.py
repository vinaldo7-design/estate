"""The night run: plan, read, edit, file, inside a window and a budget (decision 0104).

    1. Plan    the standing brief, the requests due, the ledger: a list of
               reader tasks, one per desk that runs tonight
    2. Read    requests first (Mr Nair's, then deadlines, then age), each
               within its asker's share; then the desks' readers in parallel
               and the sport feed, read by code
    3. Edit    drop what the ledger holds unchanged; one editor over every
               desk's findings; at most five for the brief, the rest shelved
    4. File    the brief, the desk files, ledger rows, and a `night` run row

Window: 01:00 to 05:30 on Alfred's clock (the Mac's local time). Budget:
ORACLE_NIGHT_TOKENS, default ten percent of ESTATE_DAILY_TOKENS (two million
when that is unset). The run checks the budget before every stage and stops
at the cap, or once today's tokens pass the daily limit, and files what it
has, marked `capped`.

`start_if_due` is the scheduler's check: once a night, inside the window, it
starts the run in a thread under oracle_lock and returns at once, so the
scheduler's other checks keep their clock.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path

from estate.runtime.oracle import desk as one
from estate.runtime.oracle import desks, editor, feedback, profile, requests, store, turns
from estate.runtime.oracle import findings as fnd

log = logging.getLogger(__name__)

WINDOW = (time(1, 0), time(5, 30))
ENV = "ORACLE_NIGHT_TOKENS"
SHARE_OF_DAILY = 0.10
FALLBACK_TOKENS = 2_000_000


@dataclass
class Night:
    day: str
    run_id: int
    budget: int
    spent: int = 0
    status: str = "done"
    desks: dict[str, str] = field(default_factory=dict)        # desk -> ran, empty, capped, off
    requests: dict[int, str] = field(default_factory=dict)      # request id -> its status
    briefed: list[editor.Item] = field(default_factory=list)
    shelved: list[editor.Item] = field(default_factory=list)
    recurrence: dict[str, str] = field(default_factory=dict)   # finding key -> the brief's words

    @property
    def capped(self) -> bool:
        return self.spent >= self.budget


def budget(env: Mapping[str, str] = os.environ) -> int:
    raw = (env.get(ENV) or "").replace("_", "").replace(",", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    from estate.ops.pricing import daily_limit  # noqa: PLC0415

    limit = daily_limit(env)
    return int(limit * SHARE_OF_DAILY) if limit else FALLBACK_TOKENS


def in_window(now: datetime) -> bool:
    return WINDOW[0] <= now.time() <= WINDOW[1]


def ran_tonight(home: Path, day: str) -> bool:
    return bool(store.rows(home, "SELECT id FROM runs WHERE kind = 'night' AND desk = ?", (day,)))


def _over_daily(home: Path, env: Mapping[str, str]) -> bool:
    try:
        from estate.ops.pricing import daily_limit, daily_tokens  # noqa: PLC0415

        limit = daily_limit(env)
        return bool(limit) and daily_tokens(home, env=env)["used"] >= limit
    except Exception:   # the meter cannot be read: the night budget still holds
        return False


def run(home: Path, now: datetime | None = None, *, runner: turns.Runner = turns.plan,
        get: desks.Fetch = desks.fetch, env: Mapping[str, str] = os.environ,
        spend_cap: int | None = None, over_daily=None) -> Night:
    """One night run. Every stage checks the budget first; a capped run files
    what it has. Returns what happened, for the nudge and the evals."""
    now = now or datetime.now().astimezone()
    over_daily = over_daily or (lambda: _over_daily(home, env))
    day = now.date().isoformat()
    night = Night(day, one.start(home, "night", day), spend_cap if spend_cap is not None else budget(env))

    def stop() -> bool:
        if night.capped or over_daily():
            night.status = "capped"
            return True
        return False

    try:
        # 2a. requests: Mr Nair's first, each other asker within his share
        spent_by: dict[str, int] = {}
        for req in requests.due(home, now):
            if stop():
                break
            cap = requests.share(req["asker"], night.budget)
            if cap is not None and spent_by.get(req["asker"], 0) >= cap:
                requests.out_of_budget(home, req["id"])
                night.requests[req["id"]] = "out_of_budget"
                continue
            done = one.run_request(home, req, runner)
            spent_by[req["asker"]] = spent_by.get(req["asker"], 0) + done["tokens"]
            night.spent += done["tokens"]
            night.requests[req["id"]] = done["status"]

        # 1 and 2b. plan the desks and read them
        tonight = desks.active(home, now)
        night.desks = {d.name: "off" for d in desks.DESKS}
        fox_q = [r["question"] for r in requests.due(home, now) if r["asker"] == "fox"]
        found: list[fnd.Finding] = []
        tasks = []
        for d in tonight:
            if d.feeds:
                try:
                    got = desks.feed_findings(d, get, now.date())
                except Exception as exc:   # a dead feed is an empty desk, said so
                    log.warning("the %s feed failed: %s", d.name, exc)
                    got = []
                found += got
                night.desks[d.name] = "ran" if got else "empty"
            else:
                tasks.append(desks.task(home, d, fox_q))
        if tasks and not stop():
            got, used = one.read_all(home, tasks, runner)
            night.spent += used
            found += got
            for t in tasks:
                night.desks[t.desk] = "ran" if any(f.desk == t.desk for f in got) else "empty"
        else:
            for t in tasks:
                night.desks[t.desk] = "capped"

        # 3. edit: one story found by two desks (a sport headline in the world
        # feed) reaches the editor once, from the first desk that found it
        once: dict[str, fnd.Finding] = {}
        for f in found:
            once.setdefault(f.key, f)
        found, dropped = editor.fresh(list(once.values()), one.ledger(home))
        scored: list[editor.Item] = []
        if found and not stop():
            scored, used = editor.edit(home, profile.standing_brief(home), found, one.headlines(home), runner,
                                       taste=feedback.taste_note(home, now))
            night.spent += used
        elif found:
            # capped before the editor: the findings are kept on the shelf, unscored
            scored = []
            one.file(home, night.run_id, day, [], [editor.Item(f, 0, f.claim[:editor.HEADLINE_MAX], "",
                                                                "single source", "", False) for f in found], [])
        night.briefed, night.shelved = editor.pick(scored, caps=feedback.caps(home, now))

        # 4. file
        one.file(home, night.run_id, day, night.briefed, night.shelved, dropped)
        from estate.runtime.oracle import patterns  # noqa: PLC0415 -- decision 0107

        night.recurrence = {it.finding.key: patterns.note(patterns.recurrence(home, it.topic, now.date()))
                            for it in night.briefed}
        write_brief(home, night)
        if now.weekday() == 6:   # Sunday night: the week's digest, by code
            patterns.digest(home, now.date())
        from estate.runtime.oracle import handoff  # noqa: PLC0415

        handoff.propose_from_night(home, night.run_id)   # decision 0105: Fox's desk
        if night.status != "capped" and not night.briefed:
            night.status = "empty"
    except Exception as exc:
        one.finish(home, night.run_id, "failed", night.spent, f"{type(exc).__name__}: {exc}")
        raise
    note = ", ".join(f"{k} {v}" for k, v in night.desks.items())
    one.finish(home, night.run_id, night.status, night.spent,
               f"{len(night.briefed)} briefed; {note}; {len(night.requests)} requests")
    return night


def write_brief(home: Path, night: Night) -> Path:
    """briefs/<day>.md: the brief, then each desk's state, then the night's tokens."""
    body = one.markdown(night.day, "Donna's brief", night.briefed, night.recurrence)
    from estate.runtime.oracle import wildcards  # noqa: PLC0415

    body += wildcards.brief_section(home, night.requests)
    body += "\n## Desks\n\n" + "\n".join(f"- {k}: {v}" for k, v in night.desks.items())
    body += f"\n\nTokens: {night.spent:,} of {night.budget:,}" + (" (capped)" if night.status == "capped" else "") + "\n"
    target = store.path(home, f"briefs/{night.day}.md", writing=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target


def start_if_due(home: Path, now: datetime, *, runner: turns.Runner = turns.plan,
                 background: bool = True) -> bool:
    """The scheduler's check: start tonight's run once, inside the window, when
    her lane is free. Returns True when a run was started."""
    from estate.runtime.oracle import lane  # noqa: PLC0415

    now = now if now.tzinfo else now.astimezone()
    day = now.date().isoformat()
    if not in_window(now) or ran_tonight(home, day):
        return False
    if not lane.oracle_lock.acquire(blocking=False):
        return False

    def go():
        try:
            run(home, now, runner=runner)
        except Exception:
            log.exception("Donna's night run failed")
        finally:
            lane.oracle_lock.release()

    if background:
        threading.Thread(target=go, name="oracle-night", daemon=True).start()
    else:
        go()
    return True


def filed(home: Path, now: datetime) -> dict | None:
    """Tonight's finished run, as a nudge's day and text, or None."""
    day = (now if now.tzinfo else now.astimezone()).date().isoformat()
    rows = store.rows(home, "SELECT * FROM runs WHERE kind = 'night' AND desk = ? AND ended_at IS NOT NULL "
                            "ORDER BY id DESC LIMIT 1", (day,))
    if not rows or rows[0]["status"] == "failed":
        return None
    r = rows[0]
    n = len(store.rows(home, "SELECT id FROM brief_items WHERE run_id = ?", (r["id"],)))
    said = {"capped": " She stopped at her token cap and filed what she had.",
            "empty": " Every desk came back empty."}.get(r["status"], "")
    return {"day": day, "text": f"Donna filed tonight's brief: {n} item(s).{said} "
                                f"It is in {store.folder(home) / 'briefs' / (day + '.md')}."}
