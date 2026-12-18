"""Reading the tea leaves: recurrence, and the Sunday digest (decision 0107).

Mr Nair asked her to "read the tea leaves". To her that means counting: one
mention is noise; the same subject from different sources in three weeks
running is a pattern, and she says which it is.

The editor labels each finding with a short topic (editor.topic_key). Here,
by code, `recurrence` counts the distinct weeks running (ISO weeks, ending
this one) and the distinct sites a topic has come from. `note` turns that
into the words the brief uses. The Sunday digest (`digest`) lists the week's
items by desk and the patterns standing that week, from her store alone, with
no model call.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from estate.runtime.oracle import store

PATTERN_WEEKS = 3


def _week(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return iso[0], iso[1]


def recurrence(home: Path, topic: str, today: date) -> dict:
    """{"weeks": weeks running ending this week, "sites": distinct sites, "mentions": all}."""
    if not topic:
        return {"weeks": 0, "sites": 0, "mentions": 0}
    rows = store.rows(home, "SELECT key, created_at FROM findings WHERE topic = ?", (topic,))
    weeks = {_week(datetime.fromisoformat(r["created_at"]).date()) for r in rows}
    run, day = 0, today
    while _week(day) in weeks:
        run += 1
        day -= timedelta(weeks=1)
    return {"weeks": run, "sites": len({r["key"].split("/")[0] for r in rows}), "mentions": len(rows)}


def note(rec: dict) -> str:
    """The brief's words for a recurrence."""
    if rec["weeks"] >= PATTERN_WEEKS and rec["sites"] >= 2:
        return (f"Week {rec['weeks']} running this has surfaced, from {rec['sites']} different sources. "
                "A pattern now.")
    if rec["mentions"] > 1:
        return f"Seen {rec['mentions']} times, from {rec['sites']} source(s). Not yet a pattern."
    return ""


def patterns(home: Path, today: date) -> list[tuple[str, dict]]:
    """Every topic that is a pattern this week, strongest first."""
    topics = {r["topic"] for r in store.rows(home, "SELECT DISTINCT topic FROM findings WHERE topic != ''")}
    found = [(t, recurrence(home, t, today)) for t in topics]
    found = [(t, r) for t, r in found if r["weeks"] >= PATTERN_WEEKS and r["sites"] >= 2]
    return sorted(found, key=lambda x: (-x[1]["weeks"], -x[1]["sites"], x[0]))


def digest(home: Path, today: date) -> Path:
    """digests/<year>-W<week>.md: the week's brief items by desk, and the patterns."""
    start = today - timedelta(days=today.weekday())
    items = store.rows(home, "SELECT * FROM brief_items WHERE day >= ? AND day <= ? ORDER BY desk, id",
                       (start.isoformat(), today.isoformat()))
    year, week = _week(today)
    lines = [f"# Donna's week, {year} week {week}", ""]
    if not items:
        lines.append("Nothing was briefed this week.")
    desk = None
    for i in items:
        if i["desk"] != desk:
            desk = i["desk"]
            lines += ["", f"## {desk}", ""]
        lines.append(f"- {i['day']}: {i['headline']}. Rests on: {i['rests_on']}.")
    found = patterns(home, today)
    lines += ["", "## Patterns", ""]
    lines += ([f"- {t}: {r['weeks']} weeks running, {r['sites']} sources, {r['mentions']} mentions."
               for t, r in found] or ["None this week. One mention is noise."])
    target = store.path(home, f"digests/{year}-W{week:02d}.md", writing=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
