"""The permission ladder's score: what ran, or would have run, without asking (decision 0116).

The ladder (estate/runtime/ladder.py) turns on at LADDER_ON, 15 Dec 2026,
10:00 SGT. Until then Gordon writes a shadow report: every in-tray request
grouped by the rung its class sits on now, so Mr Nair sees what would have
run unasked (earned), been drafted (draft) or refused (read, off), and which
of those he later declined or edited. After it, an audit: what did run
unasked (status earned or allowed), and any he declined or edited in the
same class since.

Each class gets a recommendation with the counts behind it:

    promote   on ask, not capped, and its clean run of approvals meets the
              ladder's own bar (PROMOTE_AFTER approvals over PROMOTE_DAYS days)
    demote    above ask, and he declined or edited something in it
    hold      anything else

Gordon never changes a rung: this module reads approvals.db and ladder.json
read-only and writes only his verdict rows and report. Mr Nair decides.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import approvals, ladder, redraft
from estate.runtime.gordon import lane, store
from estate.runtime.gordon.profile import _query

LADDER_ON = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)   # 10:00 SGT
SHADOW, AUDIT = "shadow", "audit"
PROMOTE, DEMOTE, HOLD = "promote", "demote", "hold"
DISAGREED = ("declined", "edited")
RAN_UNASKED = approvals.RAN_UNASKED       # earned, allowed


def _when(text) -> datetime | None:
    try:
        when = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return when.replace(tzinfo=UTC) if when is not None and when.tzinfo is None else when


def requests(home: Path) -> list[dict] | None:
    """Every in-tray request, read-only, oldest first, with its class. None
    when there is no in-tray yet."""
    rows = _query(Path(home) / approvals.FILE,
                  "SELECT id, tool, args, status, reason, created_at, decided_at FROM requests ORDER BY id")
    if rows is None:
        return None
    rows = [r for r in rows if not redraft.withdrawn(r)]   # a redraft is not his verdict (0250)
    for row in rows:
        try:
            args = json.loads(row["args"] or "{}")
        except ValueError:
            args = {}
        row["klass"] = ladder.klass_of(row["tool"], args if isinstance(args, dict) else {})
        row["when"] = _when(row["decided_at"] or row["created_at"])
    return rows


def streak(rows: list[dict], klass: str, since: str | None) -> dict:
    """Clean approvals in a row since the last decline or edit, as ladder.streaks
    counts them, from rows already read."""
    count, first, last = 0, None, None
    verdicts = sorted((r for r in rows if r["klass"] == klass and r["status"] in ladder.VERDICTS
                       and r["when"] is not None), key=lambda r: (r["when"], r["id"]))
    start = _when(since) if since else None
    for row in verdicts:
        if start and row["when"] < start:
            continue
        if row["status"] != "approved":
            count, first, last = 0, None, None
            continue
        count, first, last = count + 1, first or row["when"], row["when"]
    days = round((last - first).total_seconds() / 86400, 1) if first else 0.0
    return {"count": count, "days": days}


def score(home: Path, now: datetime | None = None) -> dict:
    """The shadow report or the audit, per class, with a recommendation."""
    now = now or datetime.now(UTC)
    mode = SHADOW if now < LADDER_ON else AUDIT
    rows = requests(home)
    if rows is None:
        return {"mode": mode, "classes": {}, "missing": True}
    saved = ladder.load(home)       # reads ladder.json; never writes it
    out = {}
    for klass in ladder.CLASSES:
        mine = [r for r in rows if r["klass"] == klass]
        if not mine:
            continue
        rung = ladder.rung(home, klass)
        disagreed = [r["id"] for r in mine if r["status"] in DISAGREED]
        unasked = [r["id"] for r in mine if r["status"] in RAN_UNASKED]
        # shadow: what its rung would have done; audit: what ran unasked
        would = {ladder.EARNED: "run unasked", ladder.DRAFT: "been drafted",
                 ladder.READ: "been refused", ladder.OFF: "been refused"}.get(rung)
        s = streak(rows, klass, saved["since"].get(klass))
        if rung in (ladder.EARNED, ladder.DRAFT) and disagreed:
            advice = DEMOTE
        elif (rung == ladder.ASK and not ladder.capped(klass) and s["count"] >= ladder.PROMOTE_AFTER
              and s["days"] >= ladder.PROMOTE_DAYS):
            advice = PROMOTE
        else:
            advice = HOLD
        out[klass] = {"rung": rung, "requests": len(mine), "would": would,
                      "affected": [r["id"] for r in mine] if would else [],
                      "ran_unasked": unasked, "disagreed": disagreed, "streak": s,
                      "capped": ladder.capped(klass), "advice": advice}
    return {"mode": mode, "classes": out, "missing": False}


def report_text(day: str, result: dict) -> str:
    head = f"# Permission ladder, {result['mode']} report, {day}\n"
    if result["missing"]:
        return head + "\nNo in-tray yet, so nothing to score.\n"
    if not result["classes"]:
        return head + "\nThe in-tray holds no write with a class.\n"
    lines = [head]
    for klass, c in sorted(result["classes"].items(), key=lambda kv: kv[1]["advice"] != DEMOTE):
        label = ladder.CLASSES[klass][0]
        if result["mode"] == SHADOW:
            what = (f"{len(c['affected'])} would have {c['would']}" if c["would"]
                    else "all would have asked, as now")
        else:
            what = f"{len(c['ran_unasked'])} ran unasked"
        lines.append(f"- {label} (rung {c['rung']}): {c['requests']} requests, {what}; "
                     f"{len(c['disagreed'])} declined or edited; clean run {c['streak']['count']} "
                     f"over {c['streak']['days']} days. Recommendation: {c['advice']}.")
    lines.append("\nGordon changes no rung. Mr Nair decides.")
    return "\n".join(lines) + "\n"


def run(home: Path, now: datetime | None = None) -> dict:
    """Score the ladder, record one verdict row per class (check "ladder"),
    and write reports/ladder-<day>.md. A demote is a fail; hold or promote
    is a pass; a class with no data is not recorded."""
    home, now = Path(home), now or datetime.now(UTC)
    result, day = score(home, now), now.date().isoformat()
    with lane.gordon_lock:
        for klass, c in result["classes"].items():
            verdict = store.FAIL if c["advice"] == DEMOTE else store.PASS
            reason = (f"{c['advice'].capitalize()}: {len(c['disagreed'])} declined or edited, "
                      f"{len(c['ran_unasked'])} ran unasked, clean run {c['streak']['count']}.")
            store.record(home, "ladder", klass, verdict, item=f"{result['mode']}: {c['advice']}",
                         evidence=[f"in-tray request {i}" for i in c["disagreed"] or c["ran_unasked"]],
                         reason=reason, deterministic=True)
        path = store.path(home, f"reports/ladder-{day}.md", writing=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report_text(day, result), encoding="utf-8")
    return {**result, "report": path}
