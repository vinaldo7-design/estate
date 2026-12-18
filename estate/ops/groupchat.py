"""The group chat: what the agents said to each other today (decision 0158, item 3).

The Command page's channel is one stream. The owner's own lines come from
the trace's turns (command.channel); the lines here are the agents' messages
to each other, each read from a store the house already keeps:

    handoffs   Alfred passing a build to Fox, accepted or refused
               (<home>/logs/handoffs.jsonl, estate/runtime/brief.py)
    trace      the pass_to_fox and forward tool events, where no hand-off
               row covers the turn
    jobs       Fox's reports on his jobs (state.db, table jobs), Fox to you
    gordon     Gordon's overall review verdict on a PR (gordon/gordon.db),
               Gordon to Fox
    donna      Donna's brief to Alfred, her proposals to Fox, and the
               requests Alfred, Fox or Gordon put to her, with her answer
               (oracle/oracle.db)

Nothing here writes, and nothing is invented: a line says only what the
record holds. SQLite files are opened read-only, so a missing store is
never created. Each source is read on its own, and one that fails drops
only its own lines. A private brief item is counted, never shown.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import command
from estate.runtime import brief
from estate.runtime.gordon import store as gordon_store
from estate.runtime.oracle import store as oracle_store

AGENTS = ("alfred", "fox", "oracle", "gordon")
ASKERS = ("alfred", "fox", "gordon")      # an agent asking Donna; the owner's asks are his own
TEXT_MAX = command.SIDE_MAX


def _utc(value) -> str | None:
    """Any recorded time as an aware UTC ISO string, or None."""
    when = command._local(value)
    return when.astimezone(UTC).isoformat(timespec="seconds") if when else None


def _line(line_id: str, ts, frm: str, to: str, text: str, source: str) -> dict:
    return {"id": line_id, "ts": _utc(ts), "from": frm, "to": to,
            "text": command._short(command.chat_text(text), TEXT_MAX, one_line=True),
            "why": None, "model": None, "model_tag": None, "side": True, "approval": None,
            "source": source}


def _handoff_rows(home: Path) -> list[dict]:
    path = Path(home) / "logs" / brief.LOG
    if not path.is_file():
        return []
    rows = []
    for text in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _handoffs(rows: list[dict]) -> list[dict]:
    out = []
    for n, row in enumerate(rows):
        frm, to = row.get("caller"), row.get("callee")
        if frm not in AGENTS or to not in AGENTS:
            continue
        if row.get("accepted"):
            text = f"Passed a build: job {row.get('job')}" if row.get("job") is not None \
                else "Passed a build"
        else:
            text = f"Pass refused: {row.get('why')}" if row.get("why") else "Pass refused"
        out.append(_line(f"handoff:{n}", row.get("ts"), frm, to, text, "handoffs"))
    return out


def _sparks(turns: dict, covered: set[str]) -> list[dict]:
    """The trace's pass_to_fox and forward calls; a pass_to_fox whose turn
    already has a hand-off row is shown once, by that row."""
    out = []
    for turn_id, turn in turns.items():
        for n, ev in enumerate(turn["events"]):
            tool = ev.get("tool")
            if ev.get("type") != "tool" or tool not in command.SPARK_TOOLS:
                continue
            if tool == "pass_to_fox" and str(ev.get("turn_id") or turn_id) in covered:
                continue
            frm, to = command.SPARK_TOOLS[tool]
            out.append(_line(f"{turn_id}:{ev.get('call_id') or n}", ev.get("ts"), frm, to,
                             str(ev.get("output") or ""), "trace"))
    return out


def _changed(report: dict) -> str:
    changed = report.get("changed")
    if isinstance(changed, list):
        return "; ".join(str(c) for c in changed)
    if isinstance(changed, dict):
        return "; ".join(f"{k}: {v}" for k, v in changed.items())
    return str(changed or "")


def _reports(home: Path) -> list[dict]:
    rows = command._rows(Path(home) / "state.db",
                         "SELECT id, pr, report, updated_at, ended_at FROM jobs "
                         "WHERE agent = 'fox' AND report != ''") or []
    out = []
    for job_id, pr, report, updated, ended in rows:
        try:
            parsed = json.loads(report)
        except ValueError:
            parsed = None
        text = f"Report on job {job_id}" + (f" (PR {pr})" if pr else "")
        changed = _changed(parsed) if isinstance(parsed, dict) else ""
        if changed:
            text += f": {changed}"
        out.append(_line(f"job:{job_id}", ended or updated, "fox", "you", text, "jobs"))
    return out


def _verdicts(home: Path) -> list[dict]:
    path = Path(home) / gordon_store.FOLDER / gordon_store.DB
    rows = command._rows(path, 'SELECT id, subject, verdict, reason, created_at FROM verdicts '
                               'WHERE "check" = \'review\' AND item = \'overall\'') or []
    out = []
    for verdict_id, subject, verdict, reason, created in rows:
        text = f"{subject}: {verdict}." + (f" {str(reason).rstrip('.')}." if reason else "")
        out.append(_line(f"gordon:{verdict_id}", created, "gordon", "fox", text, "gordon"))
    return out


def _brief(path: Path, now: datetime) -> list[dict]:
    """One line a day: Donna's brief to Alfred, private items only counted."""
    rows = command._rows(path, "SELECT day, headline, private, created_at FROM brief_items "
                               "ORDER BY id") or []
    days: dict[str, dict] = {}
    for day, headline, private, created in rows:
        if not command._today(created, now):
            continue
        entry = days.setdefault(day, {"public": [], "private": 0, "ts": created})
        entry["ts"] = max(entry["ts"], created)
        if private:
            entry["private"] += 1
        else:
            entry["public"].append(str(headline))
    out = []
    for day, entry in days.items():
        count = len(entry["public"]) + entry["private"]
        text = f"Brief for {day}: {count} item{'' if count == 1 else 's'}"
        if entry["public"]:
            text += ": " + "; ".join(entry["public"])
        if entry["private"]:
            text += f" ({entry['private']} private held back)"
        out.append(_line(f"brief:{day}", entry["ts"], "oracle", "alfred", text, "donna"))
    return out


def _proposals(path: Path) -> list[dict]:
    rows = command._rows(path, "SELECT id, idea, created_at FROM proposals") or []
    return [_line(f"proposal:{pid}", created, "oracle", "fox", f"Proposal {pid}: {idea}", "donna")
            for pid, idea, created in rows]


def _requests(path: Path, now: datetime) -> list[dict]:
    rows = command._rows(path, "SELECT id, asker, question, result_ref, created_at, "
                               "updated_at, last_run_at FROM requests") or []
    out = []
    for rid, asker, question, result, created, updated, ran in rows:
        if asker not in ASKERS:
            continue
        if command._today(created, now):
            out.append(_line(f"request:{rid}", created, asker, "oracle", str(question), "donna"))
        if result:
            out.append(_line(f"answer:{rid}", ran or updated, "oracle", asker,
                             f"Answered request {rid}", "donna"))
    return out


def _donna(home: Path, now: datetime) -> list[dict]:
    path = Path(home) / oracle_store.FOLDER / oracle_store.DB
    return _brief(path, now) + _proposals(path) + _requests(path, now)


def _safe(read: Callable[[], list[dict]]) -> list[dict]:
    """One source's lines; a source that fails gives none."""
    try:
        return read()
    except Exception:
        return []


def lines(home: Path, turns: dict, now: datetime) -> list[dict]:
    """Today's agent-to-agent lines from every recorded source, oldest first."""
    home = Path(home)
    rows = _safe(lambda: _handoff_rows(home))
    covered = {str(r.get("turn_id")) for r in rows if r.get("turn_id")}
    found = (_safe(lambda: _handoffs(rows)) + _safe(lambda: _sparks(turns, covered))
             + _safe(lambda: _reports(home)) + _safe(lambda: _verdicts(home))
             + _safe(lambda: _donna(home, now)))
    today = [ln for ln in found if ln["ts"] and command._today(ln["ts"], now)]
    return sorted(today, key=lambda ln: ln["ts"])
