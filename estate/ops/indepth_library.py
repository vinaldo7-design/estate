"""The Library in depth: Donna's night runs, read from what her store keeps (decision 0156).

`sections(home, now, pick)` fills the seven sections of the in-depth page of
Donna, the Estate's researcher. Everything is opened read-only:

    oracle/oracle.db      her runs, findings, brief items, ledger and requests, mode=ro
    oracle/briefs/*.md    the budget a night was given ("Tokens: x of y")
    traces/*.jsonl        the lines tagged agent "oracle"

Nothing here creates a file or a folder. The database is opened only when it
is already a file, with this module's own SQL and never through a helper of
her store, which makes the store as it opens it. A thing nothing records is
None and gets a line in `gaps`. With no night run every section is None.

The trace is counted flat. A night runs several readers at once on one tracer,
so the turn a trace line names is whichever reader started last, and the
starts and ends of their turns interleave. No line is ever given to a reader,
a task or a turn here, and no reader is called failed from the trace: the
lines of agent "oracle" whose time falls between a run's start and its end
are counted, and that is all. She holds her lock (lane.oracle_lock) for the
whole of a run, so no other run of hers can overlap it: the window is hers alone.

A private finding (its brief item has private = 1, or its desk is one her
editor marks private) leaves this module as its desk, its briefed headline and
the word private: never its claim, source, quote or topic. A log line's words
are made here from the line's kind and tool name, never from what it carried.
"""

from __future__ import annotations

import inspect
import json
import re
import sqlite3
import statistics
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import indepth_precinct
from estate.runtime import agents
from estate.runtime.oracle import desk as one
from estate.runtime.oracle import (
    desks,
    editor,
    feedback,
    handoff,
    night,
    page,
    patterns,
    profile,
    reader,
    requests,
    store,
    wildcards,
)

SECTION_KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")

DAY = timedelta(days=1)
SECOND = timedelta(seconds=1)
WEEK = 7                         # days the handoffs cover
BEFORE = 7                       # night runs a baseline is the mean of
NIGHTS = 14                      # night runs the machinery covers
PICKS = 30                       # options in the picker
RECENT = 40                      # rows in the logbook
SHOWN = 20                       # predictions shown
STATES = ("ran", "empty", "capped", "off")
SEARCH, READ_PAGE = profile.WEB  # the reader's two tools: a search and a page read
PRIVATE_DESKS = tuple(inspect.signature(editor.items).parameters["private_desks"].default)

NOTE = re.compile(r"(\d+) briefed; (.*); (\d+) requests", re.DOTALL)
TOKENS_LINE = re.compile(r"^Tokens: ([\d,]+) of ([\d,]+)", re.MULTILINE)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
LABELS = {"turn_start": "a turn began", "turn_end": "a turn ended", "llm": "a model call",
          "oracle_result": "a request's result was filed"}
# (key, label, unit) of the vitals between "finished" and "sourcing"
TILES = (("run_minutes", "Run time", "min"), ("tokens", "Tokens", "tokens"),
         ("pages", "Pages read", "pages"), ("searches", "Searches", "searches"),
         ("refusals", "Privacy refusals", "refusals"), ("reader_turns", "Turns begun", "turns"),
         ("findings", "Findings", "findings"), ("repeats", "Repeats dropped", "findings"),
         ("kept", "Kept for the brief", "items"), ("requests_filed", "Requests run", "requests"),
         ("cache_hit", "Cache hit", "%"), ("dollars", "Dollars", "$"))

NO_STORE = "Donna's store holds no night run yet"
ALWAYS_GAPS = (
    "Vitals: Gordon's sourcing verdicts are not recorded here, they are on his page",
    ("Vitals: reader turns are every turn she began inside the run's window, the editor's included; "
     "the trace does not say whose a turn was"),
    "How it works: readers run at once on one tracer, so the trace cannot say which reader made which call",
    "How it works: the search query of each task is not recorded",
    "How it works: the score's three parts are not recorded, only the total is kept",
    ("How it works: a refusal is recorded only when her privacy check held a call, and without its task; "
     "a call a reader's own guard turned away is not recorded"),
    "What it learned: a prediction's outcome is not recorded",
)
NO_WINDOW = "The picked run has not ended, so it has no window and its trace figures are not recorded"
NO_TRACE = ("No trace file covers the picked run, so its pages, searches, turns, tools, cache hit "
            "and dollars are not recorded")
NO_CACHED = "Cache hit is not recorded, the trace's model calls in the window carry no cached tokens"
NO_COST = "Dollars are not recorded, the trace's model calls in the window carry no cost"
NO_STAGES = ("What it did: stage times are not recorded for the picked run, no trace line in its window "
             "says which kind of turn began (reader or editor)")
NO_BUDGET = "What it did: the night's budget is not recorded, its brief file holds no tokens line"
NO_STATES = ("What it did: the desks' states and the plan's tasks are not recorded for this run, "
             "its note does not list them")
NO_TOPICS = "What it learned: topics and patterns are not recorded, the findings hold no topic"
NO_THUMBS = "What it learned: thumbs are not recorded, there is no feedback table"
NO_PREDICTIONS = "What it learned: predictions are not recorded, the ledger could not be read"


# ---- reading, read-only ------------------------------------------------------------------

read_only = indepth_precinct.read_only
_parse = indepth_precinct._parse
_iso = indepth_precinct._iso
_percent = indepth_precinct._percent
_quantile = indepth_precinct._quantile


def _n(value) -> int:
    """A count as an int, 0 for anything that is not a number."""
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _query(path: Path, sql: str, args: tuple = ()) -> list[dict] | None:
    """The rows of one query as dicts, or None when the file, a table or a column is missing."""
    conn = read_only(path)
    if conn is None:
        return None
    try:
        with closing(conn):
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
    except sqlite3.Error:
        return None


def _count(path: Path, sql: str, args: tuple = ()) -> int | None:
    """The one number of a COUNT query, or None when it could not be read."""
    rows = _query(path, sql, args)
    return _n(rows[0]["n"]) if rows else None


def _title(desk: str) -> str:
    return one.DESK_TITLES.get(desk, desk)


def _private(desk: str, marked) -> bool:
    """Decision 0156: the brief item says private, or the desk is one her editor marks private."""
    return bool(marked) or desk in PRIVATE_DESKS


def _load(home: Path) -> dict | None:
    """Her runs and the counts kept for each, or None with no night run."""
    path = store.folder(home) / store.DB
    nights = _query(path, "SELECT id, desk, status, tokens, note, started_at, ended_at FROM runs "
                          "WHERE kind = 'night' ORDER BY id DESC")
    if not nights:
        return None
    others = _query(path, "SELECT id, kind, desk, tokens, note, started_at, ended_at FROM runs "
                          "WHERE kind IN ('request', 'refusal') ORDER BY id") or []
    places: dict[int, Counter] = {}
    for r in _query(path, "SELECT run_id, place, COUNT(*) AS n FROM findings GROUP BY run_id, place") or []:
        places.setdefault(r["run_id"], Counter())[r["place"]] = _n(r["n"])
    kept = _query(path, "SELECT run_id, COUNT(*) AS n FROM brief_items GROUP BY run_id") or []
    return {"path": path, "nights": nights, "others": others, "places": places,
            "kept": {r["run_id"]: _n(r["n"]) for r in kept}}


def _trace(home: Path, since: datetime | None) -> tuple[list[tuple[datetime, dict]], set[str]]:
    """Her trace lines from the day before `since` on, oldest first, and the days that have a file."""
    first = (since - DAY).date().isoformat() if since else ""
    events, days = [], set()
    for path in sorted((Path(home) / "traces").glob("*.jsonl")):
        if path.stem < first:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as lines:
                kept = [line for line in lines if agents.ORACLE in line]
        except OSError:
            continue
        days.add(path.stem)
        for line in kept:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("agent") == agents.ORACLE:
                at = _parse(event.get("ts"))
                if at is not None:
                    events.append((at, event))
    events.sort(key=lambda pair: pair[0])
    return events, days


def _brief_budget(home: Path, day: str) -> int | None:
    """The budget a night's brief file says it was given, or None."""
    if not DATE.fullmatch(day or ""):
        return None
    path = store.folder(home) / "briefs" / f"{day}.md"
    if not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as brief:
            said = TOKENS_LINE.findall(brief.read())
    except OSError:
        return None
    return int(said[-1][1].replace(",", "")) if said and said[-1][1].replace(",", "") else None


# ---- one run's figures -------------------------------------------------------------------

def _window(run: dict) -> tuple[datetime, datetime] | None:
    """A run's start and end, or None while it has not ended."""
    start, end = _parse(run["started_at"]), _parse(run["ended_at"])
    return (start, end) if start and end and end >= start else None


def _in(at: datetime | None, window: tuple[datetime, datetime]) -> bool:
    """Her store keeps whole seconds, so the end's own second counts as inside."""
    return at is not None and window[0] <= at < window[1] + SECOND


def _minutes(window) -> float | None:
    return round((window[1] - window[0]).total_seconds() / 60, 1) if window else None


def _counted(trace, window) -> dict | None:
    """Her trace lines inside one window, counted flat: no line is given to a
    reader or a turn. None when the run has no window or no trace file covers it."""
    events, days = trace
    if window is None:
        return None
    near = {(at + step).date().isoformat() for at in window for step in (-DAY, timedelta(0), DAY)}
    if not near & days:
        return None
    mine = [(at, e) for at, e in events if _in(at, window)]
    calls = [e for _, e in mine if e.get("type") == "llm"]
    tools = [e for _, e in mine if e.get("type") == "tool"]
    used = [e["usage"] if isinstance(e.get("usage"), dict) else {} for e in calls]
    cached = [_n(u["cached"]) for u in used if "cached" in u]
    costs = [e["cost_usd"] for e in calls
             if isinstance(e.get("cost_usd"), (int, float)) and not isinstance(e["cost_usd"], bool)]
    models: Counter = Counter()
    for e, u in zip(calls, used, strict=True):
        models[str(e.get("model") or "not named")] += max(0, _n(u.get("in")) - _n(u.get("cached"))) + _n(u.get("out"))
    return {"events": mine, "tools": tools, "models": models,
            "tokens_in": sum(_n(u.get("in")) for u in used),
            "tokens_out": sum(_n(u.get("out")) for u in used),
            "cached": sum(cached) if cached else None,
            "dollars": round(sum(costs), 4) if costs else None,
            "pages": sum(1 for e in tools if e.get("tool") == READ_PAGE),
            "searches": sum(1 for e in tools if e.get("tool") == SEARCH),
            "reader_turns": sum(1 for _, e in mine if e.get("type") == "turn_start")}


def _figures(run: dict, db: dict, trace) -> dict:
    """What is kept for one night run: its row, its counts and its window of the trace."""
    window = _window(run)
    seen = _counted(trace, window)
    get = (seen or {}).get
    inside = [r for r in db["others"] if window and _in(_parse(r["started_at"]), window)]
    places = db["places"].get(run["id"], Counter())
    cached = get("cached")
    return {"run": run, "window": window, "seen": seen,
            "request_runs": [r for r in inside if r["kind"] == "request"],
            "refusal_rows": [r for r in inside if r["kind"] == "refusal"] if window else None,
            "run_minutes": _minutes(window), "tokens": _n(run["tokens"]),
            "pages": get("pages"), "searches": get("searches"), "reader_turns": get("reader_turns"),
            "refusals": sum(1 for r in inside if r["kind"] == "refusal") if window else None,
            "requests_filed": sum(1 for r in inside if r["kind"] == "request") if window else None,
            "findings": sum(places.values()), "repeats": places["dropped"],
            "kept": db["kept"].get(run["id"], 0), "shelf": places["shelf"],
            "cache_hit": _percent(cached, _n(get("tokens_in"))) if cached is not None else None,
            "dollars": get("dollars")}


def _note(run: dict) -> tuple[dict | None, int | None]:
    """(desk -> state, requests taken up) as a finished night's note says them, else (None, None)."""
    match = NOTE.fullmatch(run["note"] or "")
    if not match:
        return None, None
    states = {}
    for part in match.group(2).split(", "):
        name, _, state = part.partition(" ")
        if state in STATES:
            states[name] = state
    return states, int(match.group(3))


def _found(path: Path, run_id: int) -> list[dict]:
    """The run's findings, best first. A private one is stripped here, before anything else sees it."""
    rows = _query(path, "SELECT f.id, f.desk, f.claim, f.source_url, f.source_type, f.quote, f.published, "
                        "f.score, f.place, f.reason, b.id AS item, b.headline, b.private "
                        "FROM findings f LEFT JOIN brief_items b ON b.finding_id = f.id "
                        "WHERE f.run_id = ? ORDER BY f.score DESC, f.id, b.private DESC", (run_id,)) or []
    out, seen = [], set()
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        r["private"] = _private(r["desk"], r["private"])
        if r["private"]:
            r.update(claim=None, source_url=None, source_type=None, quote=None, published=None)
        out.append(r)
    return out


# ---- vitals ------------------------------------------------------------------------------

def _tile(key: str, label: str, unit: str, value, baseline) -> dict:
    return {"key": key, "label": label, "value": value, "unit": unit, "baseline": baseline}


def _vitals(figures: list[dict]) -> dict:
    """The latest night run against the mean of the night runs before it."""
    latest, before = figures[0], figures[1:]
    ended = latest["window"][1] if latest["window"] else None
    tiles = [_tile("finished", "Finished", "clock", _iso(ended), None)]
    for key, label, unit in TILES:
        past = [f[key] for f in before if f[key] is not None]
        tiles.append(_tile(key, label, unit, latest[key], round(statistics.fmean(past), 2) if past else None))
    tiles.append(_tile("sourcing", "Sourcing", "%", None, None))
    return {"tiles": tiles}


# ---- what it did -------------------------------------------------------------------------

def _stages(fig: dict) -> list[dict] | None:
    """The night's stages from what is kept, none of it written for the page: the run's own start and
    end, and the label each turn's `turn_start` line carries ("reader:<desk>", "editor"). Planning is
    the run's start to the first reader's; Reading, the first reader's start to the last turn's end
    before the editor; Editing, the editor's turn; Filing, from the last of those to the run's end.
    A stage whose bounds the records do not hold gets None, never a guess. Tokens are the model
    calls inside a stage's span (in minus cached, plus out), None for the two stages with no call."""
    seen, window = fig["seen"], fig["window"]
    if seen is None or window is None:
        return None
    marks = [(at, str(e.get("oracle") or "")) for at, e in seen["events"] if e.get("type") == "turn_start"]
    readers = [at for at, label in marks if label.startswith("reader:")]
    editors = [at for at, label in marks if label == "editor"]
    if not readers and not editors:
        return None
    ends = [at for at, e in seen["events"] if e.get("type") == "turn_end"]
    edit_from = editors[0] if editors else None
    cut = edit_from or window[1] + SECOND
    read_to = max((at for at in ends if readers and readers[0] <= at < cut), default=None)
    edit_to = min((at for at in ends if edit_from and at >= edit_from), default=None)
    last = edit_to or read_to or (readers[0] if readers else edit_from)
    spans = [("plan", "Planning", window[0], readers[0] if readers else edit_from, False),
             ("read", "Reading", readers[0] if readers else None, read_to if readers else None, True),
             ("edit", "Editing", edit_from, edit_to, True),
             ("file", "Filing", last if edit_to or read_to else None, window[1], False)]
    out = []
    for key, label, start, end, calls in spans:
        if start is None and end is None:
            continue
        took = _minutes((start, end)) if start and end and end >= start else None
        tokens = None
        if calls and start and end:
            tokens = sum(max(0, _n((u := e["usage"] if isinstance(e.get("usage"), dict) else {}).get("in"))
                             - _n(u.get("cached"))) + _n(u.get("out"))
                         for at, e in seen["events"] if e.get("type") == "llm" and start <= at <= end)
        out.append({"key": key, "label": label, "from": _iso(start), "to": _iso(end),
                    "minutes": took, "tokens": tokens})
    return out


def _stage_of(stages: list[dict] | None, at: datetime) -> str | None:
    """The label of the last stage that had begun by `at`, or None where no stage is known."""
    name = None
    for s in stages or []:
        begun = _parse(s["from"])
        if begun is not None and begun <= at:
            name = s["label"]
    return name

def _what(event: dict) -> str:
    """A log line's words, from its kind and tool name alone."""
    if event.get("type") != "tool":
        return LABELS.get(event.get("type"), "another trace line")
    tool = event.get("tool")
    name = tool if isinstance(tool, str) and NAME.fullmatch(tool) else "not named"
    return f"tool call: {name}" + (", failed" if event.get("ok") is False else "")


def _did(home: Path, db: dict, fig: dict, states: dict | None, gaps: list[str]) -> dict:
    run, seen = fig["run"], fig["seen"]
    budget = _brief_budget(home, run["desk"])
    if budget is None:
        gaps.append(NO_BUDGET)
    if states is None:
        gaps.append(NO_STATES)
    per_desk = [{r["desk"]: _n(r["n"]) for r in _query(
        db["path"], f"SELECT desk, COUNT(*) AS n FROM {table} WHERE run_id = ? GROUP BY desk", (run["id"],)) or []}
        for table in ("findings", "brief_items")]
    start, end = night.WINDOW
    stages = _stages(fig)
    if stages is None:
        gaps.append(NO_STAGES)
    log = None if seen is None else [{"at": _iso(at), "stage": _stage_of(stages, at), "what": _what(e)}
                                     for at, e in reversed(seen["events"][-RECENT:])]
    return {"run": {"id": str(run["id"]), "day": run["desk"], "status": run["status"],
                    "started": _iso(_parse(run["started_at"])), "ended": _iso(_parse(run["ended_at"])),
                    "minutes": fig["run_minutes"], "tokens": fig["tokens"], "budget": budget,
                    "budget_pct": _percent(fig["tokens"], budget) if budget else None,
                    "window": [f"{start:%H:%M}", f"{end:%H:%M}"], "briefed": fig["kept"],
                    "note": run["note"] or None},
            "stages": stages,
            "desks": [{"desk": d, "title": _title(d), "state": (states or {}).get(d),
                       "found": per_desk[0].get(d, 0), "kept": per_desk[1].get(d, 0)} for d in page.DESKS],
            "log": log}


# ---- how it works ------------------------------------------------------------------------

def _reader_desks(states: dict | None, wanted: tuple[str, ...]) -> list[str]:
    """The desks a reader was planned for: in the note with a wanted state, and not read from feeds."""
    return [d for d, state in (states or {}).items()
            if state in wanted and not (d in desks.BY_NAME and desks.BY_NAME[d].feeds)]


def _plan(db: dict, run: dict, states: dict | None, due: int | None) -> dict:
    path, started = db["path"], run["started_at"]
    planned = _reader_desks(states, ("ran", "empty", "capped"))
    return {"ledger_rows": _count(path, "SELECT COUNT(*) AS n FROM ledger WHERE first_briefed < ?", (started,)),
            "topics": _count(path, "SELECT COUNT(DISTINCT topic) AS n FROM findings "
                                   "WHERE topic != '' AND created_at < ?", (started,)),
            "requests_due": due,
            "tasks": None if states is None else [{"task": _title(d), "desk": d} for d in planned]}


def _readers(db: dict, fig: dict, states: dict | None, found: list[dict]) -> dict:
    """One row for each request run and each desk a reader worked, with only what her
    store keeps for it. Pages and searches are the window's totals: the trace cannot
    say which reader made which call, so no row carries them and none is called failed."""
    by_desk = Counter(f["desk"] for f in found)
    rows = []
    for r in fig["request_runs"]:
        number = "".join(ch for ch in str(r["desk"] or "") if ch.isdigit())
        rows.append({"task": f"request {number}".strip(), "desk": "request",
                     "started": _iso(_parse(r["started_at"])), "minutes": _minutes(_window(r)),
                     "searches": None, "pages": None,
                     "found": sum(db["places"].get(r["id"], Counter()).values()),
                     "tokens": _n(r["tokens"]), "refused": None})
    rows += [{"task": _title(d), "desk": d, "started": None, "minutes": None, "searches": None,
              "pages": None, "found": by_desk[d], "tokens": None, "refused": None}
             for d in _reader_desks(states, ("ran", "empty"))]
    return {"rows": rows,
            "total": {"tasks": len(rows), "searches": fig["searches"], "pages": fig["pages"],
                      "found": sum(r["found"] for r in rows), "tokens": fig["tokens"],
                      "minutes": fig["run_minutes"]},
            # a request's reader is run with no budget of its own (desk.run_request), so None
            "budget": {"desk": reader.MAX_WEB_CALLS, "request": None}}


def _scoring(found: list[dict], fig: dict) -> dict:
    rows = [{"n": n, "desk": f["desk"], "title": _title(f["desk"]),
             "claim": (f["headline"] or None) if f["private"] else f["claim"],
             "source_type": f["source_type"], "score": f["score"], "fate": f["place"],
             "item": f["item"], "private": f["private"], "reason": f["reason"] or None}
            for n, f in enumerate(found, 1)]
    return {"rows": rows, "parts": None,
            "counts": {"brief": fig["kept"], "shelf": fig["shelf"], "dropped": fig["repeats"]}}


def _finding(found: list[dict]) -> dict | None:
    """One finding to follow through the night: the best briefed one that is not private."""
    public = [f for f in found if not f["private"]]
    best = next((f for f in public if f["place"] == "brief"), public[0] if public else None)
    if best is None:
        return None
    return {"desk": best["desk"], "title": _title(best["desk"]), "claim": best["claim"],
            "source_url": best["source_url"], "source_type": best["source_type"],
            "quote": best["quote"], "published": best["published"]}


def _filed(home: Path, db: dict, fig: dict, found: list[dict]) -> dict:
    run, path = fig["run"], db["path"]
    briefed = [f for f in found if f["item"] is not None]
    brief = store.folder(home) / "briefs" / f"{run['desk']}.md"
    held = DATE.fullmatch(run["desk"] or "") and brief.is_file()
    return {"alfred": sum(1 for f in briefed if not f["private"]),
            "fox": None if not fig["window"] else _count(
                path, "SELECT COUNT(*) AS n FROM proposals WHERE created_at >= ? AND created_at <= ?",
                (run["started_at"], run["ended_at"])),
            "private": sum(1 for f in briefed if f["private"]),
            "ledger": _count(path, "SELECT COUNT(*) AS n FROM ledger WHERE item_id IN "
                                   "(SELECT id FROM brief_items WHERE run_id = ?)", (run["id"],)),
            "shelf": fig["shelf"],
            "brief_file": f"{store.FOLDER}/briefs/{run['desk']}.md" if held else None}


def _requests(path: Path) -> list[dict]:
    """The rows her own page shows: not cancelled, newest first, page.REQUESTS at most."""
    rows = _query(path, "SELECT id, asker, kind, question, status, tokens, updated_at FROM requests "
                        "WHERE status != 'cancelled' ORDER BY id DESC LIMIT ?", (page.REQUESTS,)) or []
    return [{"id": r["id"], "asker": {"vinay": "You"}.get(r["asker"], str(r["asker"] or "").capitalize()),
             "kind": r["kind"], "question": r["question"],
             "status": page.STATUS.get(r["status"], r["status"]), "tokens": _n(r["tokens"]),
             "at": _iso(_parse(r["updated_at"]))} for r in rows]


def _wildcards(path: Path, run: dict) -> dict | None:
    """Wild cards asked in the day before the run began, against her cap."""
    started = _parse(run["started_at"])
    sent = None if started is None else _count(
        path, "SELECT COUNT(*) AS n FROM requests WHERE why = ? AND created_at > ? AND created_at <= ?",
        (wildcards.WHY, _iso(started - DAY), _iso(started)))
    return None if sent is None else {"sent": sent, "cap": wildcards.PER_DAY}


def _works(home: Path, db: dict, fig: dict, note: tuple) -> dict:
    run, (states, due) = fig["run"], note
    found = _found(db["path"], run["id"])
    refusals = None if fig["refusal_rows"] is None else [
        {"at": _iso(_parse(r["started_at"])), "task": None, "reason": r["note"] or None}
        for r in fig["refusal_rows"]]
    return {"run": {"id": str(run["id"]), "day": run["desk"], "status": run["status"]},
            "plan": _plan(db, run, states, due),
            "readers": _readers(db, fig, states, found),
            "refusals": refusals,
            "finding": _finding(found),
            "scoring": _scoring(found, fig),
            "filed": _filed(home, db, fig, found),
            "requests": _requests(db["path"]),
            "wildcards": _wildcards(db["path"], run)}


# ---- over time ---------------------------------------------------------------------------

def _over_time(home: Path, figures: list[dict]) -> dict:
    """The last night runs, oldest first, and the trace of their windows together."""
    nights = []
    for f in reversed(figures):
        run = f["run"]
        budget = _brief_budget(home, run["desk"])
        nights.append({"id": str(run["id"]), "day": run["desk"], "status": run["status"],
                       "minutes": f["run_minutes"], "tokens": f["tokens"],
                       "budget_pct": _percent(f["tokens"], budget) if budget else None,
                       "findings": f["findings"], "kept": f["kept"],
                       "ended": _iso(f["window"][1]) if f["window"] else None})
    seen = [f["seen"] for f in figures if f["seen"] is not None]
    tools, models = None, None
    if seen:
        by_tool: dict[str, list[dict]] = {}
        for e in (e for s in seen for e in s["tools"]):
            tool = e.get("tool")
            by_tool.setdefault(tool if isinstance(tool, str) and NAME.fullmatch(tool) else "not named", []).append(e)
        tools = []
        for name, calls in sorted(by_tool.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            took = [e["duration_ms"] for e in calls if isinstance(e.get("duration_ms"), (int, float))]
            tools.append({"tool": name, "calls": len(calls),
                          "failed": sum(1 for e in calls if e.get("ok") is False),
                          "p50": _quantile(took, 0.5), "p95": _quantile(took, 0.95)})
        used = sum((s["models"] for s in seen), Counter())
        models = [{"model": m, "tokens": n, "share": _percent(n, sum(used.values()))}
                  for m, n in used.most_common()]
    cached = [s["cached"] for s in seen if s["cached"] is not None]
    costs = [s["dollars"] for s in seen if s["dollars"] is not None]
    return {"nights": nights, "stages": None, "tools": tools, "models": models,
            "cache_hit": _percent(sum(cached), sum(s["tokens_in"] for s in seen)) if cached else None,
            "dollars": round(sum(costs), 4) if costs else None,
            "share_of_daily": night.SHARE_OF_DAILY}


# ---- what it learned ---------------------------------------------------------------------

def _patterns(path: Path, now: datetime) -> list[dict] | None:
    """The topics that are a pattern this week, by her rule (patterns.py), strongest
    first. A topic any private finding carries is never shown: private by its brief
    item or by its desk. None when the findings hold no topic column."""
    rows = _query(path, "SELECT f.topic, f.desk, f.key, f.created_at, "
                        "(SELECT MAX(b.private) FROM brief_items b WHERE b.finding_id = f.id) AS private "
                        "FROM findings f WHERE f.topic != ''")
    if rows is None:
        return None
    hidden = {r["topic"] for r in rows if _private(r["desk"], r["private"])}
    by_topic: dict[str, list[dict]] = {}
    for r in rows:
        if r["topic"] not in hidden and (at := _parse(r["created_at"])) is not None:
            by_topic.setdefault(r["topic"], []).append({"key": r["key"] or "", "day": at.date()})
    out = []
    for topic, held in by_topic.items():
        weeks = {patterns._week(h["day"]) for h in held}
        running, day = 0, now.date()
        while patterns._week(day) in weeks:
            running += 1
            day -= timedelta(weeks=1)
        rec = {"weeks": running, "sites": len({h["key"].split("/")[0] for h in held}), "mentions": len(held)}
        if running >= patterns.PATTERN_WEEKS and rec["sites"] >= 2:
            this_week = sum(1 for h in held if patterns._week(h["day"]) == patterns._week(now.date()))
            out.append({"topic": topic, "weeks": running, "this_week": this_week,
                        "label": patterns.note(rec), "sites": rec["sites"]})
    out.sort(key=lambda p: (-p["weeks"], -p.pop("sites"), p["topic"]))
    return out


def _thumbs(path: Path, now: datetime) -> dict | None:
    """His thumbs that still steer her, by desk, or None with no feedback table."""
    since = feedback.since(now)
    rows = _query(path, "SELECT desk, verdict FROM feedback WHERE day >= ?", (since,))
    if rows is None:
        return None
    marks = Counter((r["desk"], r["verdict"]) for r in rows)
    return {"since": since, "desks": [{"desk": d, "title": _title(d), "up": marks[(d, feedback.UP)],
                                       "down": marks[(d, feedback.DOWN)]} for d in page.DESKS]}


def _predictions(path: Path) -> list[dict] | None:
    """The newest predictions in her ledger, a private item's left out. No outcome is kept."""
    rows = _query(path, "SELECT l.desk, l.prediction, l.first_briefed, l.check_by, "
                        "(SELECT b.private FROM brief_items b WHERE b.id = l.item_id) AS private "
                        "FROM ledger l WHERE COALESCE(l.prediction, '') != '' ORDER BY l.id DESC")
    if rows is None:
        return None
    return [{"prediction": r["prediction"], "made": _iso(_parse(r["first_briefed"])),
             "check_by": r["check_by"] or None, "outcome": None}
            for r in rows if not _private(r["desk"], r["private"])][:SHOWN]


def _learned(db: dict, fig: dict, now: datetime, gaps: list[str]) -> dict:
    run, path = fig["run"], db["path"]
    stores = []
    for key, label, sql in (
            ("ledger", "Ledger rows", "SELECT COUNT(*) AS n FROM ledger WHERE first_briefed"),
            ("shelf", "Findings on the shelf", "SELECT COUNT(*) AS n FROM findings WHERE place = 'shelf' AND created_at"),
            ("brief", "Brief items", "SELECT COUNT(*) AS n FROM brief_items WHERE created_at")):
        stores.append({"key": key, "label": label,
                       "before": _count(path, f"{sql} < ?", (run["started_at"],)),
                       "after": _count(path, f"{sql} <= ?", (run["ended_at"],)) if fig["window"] else None})
    out = {"stores": stores, "patterns": _patterns(path, now), "thumbs": _thumbs(path, now),
           "sourcing": None, "predictions": _predictions(path)}
    gaps += [line for key, line in (("patterns", NO_TOPICS), ("thumbs", NO_THUMBS),
                                    ("predictions", NO_PREDICTIONS)) if out[key] is None]
    return out


# ---- handoffs and rules ------------------------------------------------------------------

def _handoffs(path: Path, now: datetime) -> dict:
    """What came to her and what she sent on in the last week, counted from her store."""
    since = _iso(now - WEEK * DAY)
    asked = {r["asker"]: _n(r["n"]) for r in _query(
        path, "SELECT asker, COUNT(*) AS n FROM requests WHERE created_at >= ? GROUP BY asker", (since,)) or []}
    sent = {bool(r["private"]): _n(r["n"]) for r in _query(
        path, "SELECT private, COUNT(*) AS n FROM brief_items WHERE created_at >= ? GROUP BY private", (since,)) or []}
    came = [{"key": key, "label": f"Requests from {name}", "count": asked.get(key, 0)}
            for key, name in (("vinay", "Mr Nair"), ("alfred", "Alfred"), ("fox", "Fox"), ("gordon", "Gordon"))]
    came.append({"key": "thumbs", "label": "Thumbs on brief items", "count": _count(
        path, "SELECT COUNT(*) AS n FROM feedback WHERE created_at >= ?", (since,))})
    return {"in": came, "out": [
        {"key": "brief", "label": "Brief items", "to": "Alfred", "count": sent.get(False, 0)},
        {"key": "private", "label": "Private brief items", "to": "Mr Nair", "count": sent.get(True, 0)},
        {"key": "proposals", "label": "Proposals", "to": "Fox", "count": _count(
            path, "SELECT COUNT(*) AS n FROM proposals WHERE created_at >= ?", (since,))},
        {"key": "answers", "label": "Request results", "to": "the asker", "count": _count(
            path, "SELECT COUNT(*) AS n FROM requests WHERE COALESCE(result_ref, '') != '' "
                  "AND updated_at >= ?", (since,))}]}


def _rules() -> dict:
    """Her limits, read from her code as it stands."""
    start, end = night.WINDOW
    shares = ", ".join(f"{who} {share:.0%}" for who, share in requests.SHARES.items())
    rows = (
        ("window", "Night window", f"{start:%H:%M} to {end:%H:%M}", "night.WINDOW"),
        ("night_budget", "Tokens a night may spend", night.budget(), f"night.budget(), {night.ENV}"),
        ("share_of_daily", "Share of the daily budget when that is unset", night.SHARE_OF_DAILY,
         "night.SHARE_OF_DAILY"),
        ("readers_at_once", "Readers at once", one.READERS_AT_ONCE, "desk.READERS_AT_ONCE"),
        ("reader_calls", "Searches and page reads a reader has", reader.MAX_WEB_CALLS, "reader.MAX_WEB_CALLS"),
        ("reader_turns", "Model rounds a reader has", reader.MAX_ITERATIONS, "reader.MAX_ITERATIONS"),
        ("brief_cap", "Items in one night's brief", editor.CAP, "editor.CAP"),
        ("per_desk", "Items one desk may have in a brief", editor.PER_DESK, "editor.PER_DESK"),
        ("private_desks", "Desks that are always private", ", ".join(PRIVATE_DESKS), "editor.items"),
        ("pattern_weeks", "Weeks running that make a pattern", patterns.PATTERN_WEEKS, "patterns.PATTERN_WEEKS"),
        ("thumb_days", "Days a thumb steers her", feedback.DAYS, "feedback.DAYS"),
        ("wildcards", "Wild cards a day", wildcards.PER_DAY, "wildcards.PER_DAY"),
        ("request_shares", "Share of a night's budget for each asker", shares, "requests.SHARES"),
        ("now_tokens", "Token steps for a request answered now, a fifth kept for writing",
         " then ".join(f"{n:,}" for n in reader.STEPS), "reader.STEPS"),
        ("standing_hours", "Hours between runs of a standing request",
         round(requests.STANDING_EVERY.total_seconds() / 3600, 1), "requests.STANDING_EVERY"),
        ("readout_words", "Words in the spoken brief", handoff.READOUT_WORDS, "handoff.READOUT_WORDS"),
    )
    return {"rules": [{"key": k, "label": label, "value": value, "source": source}
                      for k, label, value, source in rows]}


# ---- the page ----------------------------------------------------------------------------

def _trace_gaps(fig: dict) -> list[str]:
    """The lines for what the picked run's window of the trace does not hold."""
    if fig["window"] is None:
        return [NO_WINDOW]
    if fig["seen"] is None:
        return [NO_TRACE]
    return [line for key, line in (("cached", NO_CACHED), ("dollars", NO_COST)) if fig["seen"][key] is None]


def sections(home: Path, now: datetime | None = None, pick: str = "") -> dict:
    """The seven sections of Donna's in-depth page, the picker and the gaps.
    `pick` is a night run's id; one that matches no option opens the latest."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    home = Path(home)
    db = _load(home)
    if db is None:
        return {"sections": dict.fromkeys(SECTION_KEYS),
                "picker": {"unit": "night run", "options": [], "picked": None},
                "gaps": [NO_STORE, *ALWAYS_GAPS]}
    options = db["nights"][:PICKS]
    picked = next((r for r in options if str(r["id"]) == str(pick)), options[0])
    recent = db["nights"][:NIGHTS]
    starts = [at for r in (*recent, picked) if (at := _parse(r["started_at"])) is not None]
    trace = _trace(home, min(starts) if starts else None)
    figures = [_figures(r, db, trace) for r in recent]
    fig = next((f for f in figures if f["run"]["id"] == picked["id"]), None) or _figures(picked, db, trace)
    gaps = _trace_gaps(fig)
    note = _note(picked)
    out = {"vitals": _vitals(figures[:BEFORE + 1]),
           "did": _did(home, db, fig, note[0], gaps),
           "works": _works(home, db, fig, note),
           "over_time": _over_time(home, figures),
           "learned": _learned(db, fig, now, gaps),
           "handoffs": _handoffs(db["path"], now),
           "rules": _rules()}
    return {"sections": out,
            "picker": {"unit": "night run", "picked": str(picked["id"]),
                       "options": [{"id": str(r["id"]), "label": f"{r['desk']}, {r['status']}"}
                                   for r in options]},
            "gaps": [*gaps, *ALWAYS_GAPS]}
