"""The Precinct in depth: Gordon's charge sheet, read from what the Estate keeps (decision 0146).

`sections(home, now, pick)` fills the seven sections of Gordon's in-depth
page. Everything is opened read-only:

    gordon/gordon.db    his verdicts, opened with SQLite's mode=ro
    gordon/reports/     the names of the reports he filed
    gordon/scorecards/  the names of his scorecards
    approvals.db        the merge cards the review gate wrote on, mode=ro
    traces/*.jsonl      his turns and model calls
    usage.jsonl         his tokens

Nothing here creates a file or a folder: a database is opened only when it is
already a file, and never through Gordon's own store helpers, which make the
store as they open it. A thing nothing records is None and gets a line in
`gaps`. With no store, or a store with no verdict, every section is None.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import observability
from estate.runtime import agents, jobs, ship
from estate.runtime.gordon import profile, review, store

SECTION_KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")

DAY = timedelta(days=1)
WEEK = 7                         # days the vitals' averages cover
DAYS = 14                        # days the timelines and the machinery cover
BATCH = timedelta(minutes=10)    # one inspection's rows are written together (as page.py)
PICKS = 30                       # options in the picker
SHEET_ROWS = 6                   # newest rows of each duty in the charge sheet
DUTY_ROWS = 8                    # rows per duty card
REASONS = 5                      # cannot_tell reasons listed
CHANGED = 20                     # verdicts that changed, listed

LABELS = {
    "review": "Reviews",
    "eval": "Evals",
    "claim": "Claims",
    "drill": "Drills",
    "ladder": "Ladder",
    "citation": "Citations",
    "estate": "Estate inspections",
}
# The four duties beside reviews and inspections, with the decision that set each.
DUTIES = (("claim", "0113"), ("citation", "0116"), ("drill", "0115"), ("ladder", "0116"))

NO_STORE = "Gordon's store is not there yet"
NO_VERDICT = "Gordon's store holds no verdict yet"
ALWAYS_GAPS = (
    "How it works: the pack Gordon read for a review is not kept",
    "How it works: when the gate was set on a merge card is not kept; the card's opening time is shown",
    "Handoffs: what goes through Alfred to Mr Nair is not counted",
)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


# ---- reading, read-only ------------------------------------------------------------------

def read_only(path: Path) -> sqlite3.Connection | None:
    """A read-only connection to an existing database file, or None. Never creates it."""
    path = Path(path)
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _parse(value) -> datetime | None:
    """An ISO time as an aware UTC datetime, or None."""
    try:
        out = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    if out is not None and out.tzinfo is None:
        out = out.replace(tzinfo=UTC)
    return out


def _iso(at: datetime | None) -> str | None:
    return at.astimezone(UTC).isoformat(timespec="seconds") if at else None


def _verdicts(home: Path) -> list[dict] | None:
    """Every stored verdict, oldest first, or None when the store is missing or unreadable."""
    conn = read_only(store.folder(home) / store.DB)
    if conn is None:
        return None
    try:
        with closing(conn):
            rows = conn.execute("SELECT * FROM verdicts ORDER BY id").fetchall()
    except sqlite3.Error:
        return None
    out = []
    for row in rows:
        at = _parse(row["created_at"])
        if at is None:
            continue
        try:
            evidence = json.loads(row["evidence"] or "[]")
        except ValueError:
            evidence = []
        out.append({"id": int(row["id"]), "check": row["check"], "subject": row["subject"],
                    "item": row["item"], "verdict": row["verdict"], "evidence": evidence,
                    "reason": row["reason"] or "", "by": "code" if row["deterministic"] else "judge",
                    "at": at})
    return out


def _cards(home: Path) -> list[dict] | None:
    """The merge cards in approvals.db, oldest first, or None with no readable file."""
    conn = read_only(Path(home) / "approvals.db")
    if conn is None:
        return None
    try:
        with closing(conn):
            rows = conn.execute("SELECT id, args, status, created_at FROM requests WHERE tool = ? "
                                "ORDER BY id", (ship.MERGE_TOOL,)).fetchall()
    except sqlite3.Error:
        return None
    out = []
    for row in rows:
        try:
            args = json.loads(row["args"] or "{}")
        except ValueError:
            args = {}
        out.append({"id": int(row["id"]), "args": args if isinstance(args, dict) else {},
                    "status": row["status"], "at": _parse(row["created_at"])})
    return out


def _trace(home: Path) -> list[dict] | None:
    """Gordon's trace events, or None when there is no trace file."""
    events, _errors, files = observability.read_events(Path(home))
    if not files:
        return None
    return [e for e in events if e.get("agent") == agents.GORDON]


def _usage(home: Path, since: datetime, now: datetime) -> list[dict] | None:
    """Gordon's usage ledger rows in the window, a repeated row once, or None with no ledger."""
    path = Path(home) / "usage.jsonl"
    if not path.is_file():
        return None
    out, seen = [], set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _parse(rec.get("ts")) if isinstance(rec, dict) else None
            if at is None or not since < at <= now or rec.get("agent") != agents.GORDON:
                continue
            key = (rec.get("turn_id"), rec.get("in"), rec.get("out"))
            if rec.get("turn_id") and key in seen:
                continue
            seen.add(key)
            out.append(rec)
    return out


def _files(home: Path, sub: str) -> list[str] | None:
    """The file names in one of his folders, sorted, or None when the folder is missing."""
    base = store.folder(home) / sub
    if not base.is_dir():
        return None
    return sorted(p.name for p in base.iterdir() if p.is_file())


# ---- grouping ----------------------------------------------------------------------------

def _within(rows: list[dict], since: datetime, until: datetime) -> list[dict]:
    return [r for r in rows if since < r["at"] <= until]


def _runs(rows: list[dict]) -> list[list[dict]]:
    """Review runs, oldest first: one subject's rows up to and including its overall row."""
    waiting: dict[str, list[dict]] = {}
    out = []
    for r in rows:
        if r["check"] != "review":
            continue
        waiting.setdefault(r["subject"], []).append(r)
        if r["item"] == "overall":
            out.append(waiting.pop(r["subject"]))
    return out


def _batches(rows: list[dict]) -> list[list[dict]]:
    """Rows as sittings, oldest first: a gap over ten minutes starts a new one."""
    out: list[list[dict]] = []
    before = None
    for r in rows:
        if before is None or r["at"] - before > BATCH:
            out.append([])
        out[-1].append(r)
        before = r["at"]
    return out


def _inspections(rows: list[dict]) -> list[list[dict]]:
    return _batches([r for r in rows if r["check"] == "estate"])


def _worst(rows: list[dict]) -> str:
    verdicts = {r["verdict"] for r in rows}
    for verdict in (store.FAIL, store.CANNOT_TELL):
        if verdict in verdicts:
            return verdict
    return store.PASS


def _counts(rows: list[dict]) -> dict:
    found = Counter(r["verdict"] for r in rows)
    return {v: found.get(v, 0) for v in store.VERDICTS}


def _percent(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _gate_block(card: dict) -> bool:
    return card["args"].get("gate") == "block"


# ---- vitals ------------------------------------------------------------------------------

def _tile(key: str, label: str, unit: str, today, week, nights: int, *, rate: bool = False) -> dict:
    """One tile. A count's avg is the mean per earlier night; a rate's is the week's rate."""
    if today is None or week is None or nights < 1:
        return {"key": key, "label": label, "value": today, "unit": unit, "avg": None}
    avg = week if rate else round(week / nights, 1)
    return {"key": key, "label": label, "value": today, "unit": unit, "avg": avg}


def _vitals(rows, cards, trace, home: Path, now: datetime) -> dict:
    """Today so far (since midnight UTC) against the mean of the nights before it.

    A night is a calendar day, as in `_nights`. The mean divides by the nights the
    store has existed inside the week, not by seven: a store two days old has one
    earlier night, and with none the average is None (not recorded), never 0."""
    start = datetime.combine(now.date(), datetime.min.time(), tzinfo=UTC)
    before = start - timedelta(days=WEEK)
    nights = min(WEEK, (start.date() - rows[0]["at"].date()).days)
    day, week = _within(rows, start, now), _within(rows, before, start)
    tiles = [_tile("verdicts", "Verdicts", "verdicts", len(day), len(week), nights)]
    for verdict, label in ((store.PASS, "Pass"), (store.FAIL, "Fail"), (store.CANNOT_TELL, "Cannot tell")):
        tiles.append(_tile(verdict, label, "verdicts", _counts(day)[verdict], _counts(week)[verdict], nights))
    tiles.append(_tile("cannot_tell_rate", "Cannot tell rate", "%",
                       _percent(_counts(day)[store.CANNOT_TELL], len(day)),
                       _percent(_counts(week)[store.CANNOT_TELL], len(week)), nights, rate=True))
    tiles.append(_tile("by_code", "Decided by code", "%",
                       _percent(sum(r["by"] == "code" for r in day), len(day)),
                       _percent(sum(r["by"] == "code" for r in week), len(week)), nights, rate=True))
    tiles.append(_tile("reviews", "Reviews", "reviews", *_ends(_runs(rows), start, before, now), nights))
    tiles.append(_tile("blocks", "Gate blocks", "cards", *_card_blocks(cards, start, before, now), nights))
    for check, key, label in (("claim", "claims", "Claims"), ("drill", "drills", "Drills"),
                              ("citation", "citations", "Citations")):
        tiles.append(_tile(key, label, "verdicts", sum(r["check"] == check for r in day),
                           sum(r["check"] == check for r in week), nights))
    tiles.append(_tile("inspections", "Inspections", "inspections",
                       *_ends(_inspections(rows), start, before, now), nights))
    tiles.append(_tile("turns", "Turns", "turns", *_turns(trace, start, before, now), nights))
    tiles.append(_tile("tokens", "Tokens", "tokens", *_tokens(home, start, before, now), nights))
    return {"from": _iso(before), "to": _iso(now), "tiles": tiles}


def _ends(groups: list[list[dict]], start, before, now) -> tuple[int, int]:
    """How many groups ended in the last day, and in the week before."""
    ends = [g[-1]["at"] for g in groups]
    return sum(start < at <= now for at in ends), sum(before < at <= start for at in ends)


def _card_blocks(cards, start, before, now) -> tuple[int | None, int | None]:
    if cards is None:
        return None, None
    blocked = [c["at"] for c in cards if _gate_block(c) and c["at"] is not None]
    return sum(start < at <= now for at in blocked), sum(before < at <= start for at in blocked)


def _turns(trace, start, before, now) -> tuple[int | None, int | None]:
    if trace is None:
        return None, None
    began = [_parse(e.get("ts")) for e in trace if e.get("type") == "turn_start"]
    began = [at for at in began if at is not None]
    return sum(start < at <= now for at in began), sum(before < at <= start for at in began)


def _tokens(home: Path, start, before, now) -> tuple[int | None, int | None]:
    """Gordon's new tokens (input less cache reads, plus output) today and in the week before."""
    used = _usage(home, before, now)
    if used is None:
        return None, None
    spent = [(_parse(r.get("ts")), int(r.get("in") or 0) - int(r.get("cached") or 0) + int(r.get("out") or 0))
             for r in used]
    return sum(n for at, n in spent if at > start), sum(n for at, n in spent if at <= start)


# ---- what it did -------------------------------------------------------------------------

def _states(rows: list[dict], cards) -> dict[int, str | None]:
    """The state of each non-passing verdict, from what is recorded, by row id.

    overruled  Mr Nair approved a merge card for that PR although Gordon's gate blocked it
    closed     the same check, subject and item passed on a later row
    open       a fail or cannot_tell with no later pass
    None       a pass (nothing to track)"""
    overruled = {str(c["args"].get("pr")) for c in cards or []
                 if _gate_block(c) and c["status"] == "approved"}
    passed: dict[tuple, int] = {}
    for r in rows:
        if r["verdict"] == store.PASS:
            passed[(r["check"], r["subject"], r["item"])] = r["id"]
    out: dict[int, str | None] = {}
    for r in rows:
        match = re.fullmatch(r"PR (\d+)", r["subject"])
        if r["verdict"] == store.PASS:
            out[r["id"]] = None
        elif r["check"] == "review" and match and match.group(1) in overruled:
            out[r["id"]] = "overruled"
        elif passed.get((r["check"], r["subject"], r["item"]), 0) > r["id"]:
            out[r["id"]] = "closed"
        else:
            out[r["id"]] = "open"
    return out


def _sheet(rows: list[dict], cards) -> list[dict]:
    """The charge sheet: the newest SHEET_ROWS rows of each duty, newest first overall."""
    states = _states(rows, cards)
    picked = [r for check in store.CHECKS for r in [r for r in rows if r["check"] == check][-SHEET_ROWS:]]
    return [{"at": _iso(r["at"]), "check": r["check"], "label": LABELS.get(r["check"], r["check"]),
             "subject": r["subject"], "item": r["item"], "verdict": r["verdict"],
             "reason": r["reason"], "by": r["by"], "state": states[r["id"]]}
            for r in sorted(picked, key=lambda r: r["id"], reverse=True)]


def _did(rows: list[dict], cards, now: datetime) -> dict:
    since = now - timedelta(days=DAYS)
    shown = _within(rows, since, now)
    lanes = [{"check": check, "label": LABELS[check],
              "marks": [{"at": _iso(r["at"]), "verdict": r["verdict"]} for r in shown if r["check"] == check]}
             for check in store.CHECKS]
    return {"from": _iso(since), "to": _iso(now), "lanes": lanes, "recent": _sheet(rows, cards)}


# ---- the picker --------------------------------------------------------------------------

def _options(rows: list[dict]) -> list[dict]:
    """Reviews and inspections, newest first, at most PICKS, each with its rows."""
    found = []
    for run in _runs(rows):
        last = run[-1]
        found.append({"id": f"review-{last['id']}", "kind": "review", "rows": run, "at": last["at"],
                      "label": f"{last['subject']}: {last['verdict']} ({_iso(last['at'])})"})
    for batch in _inspections(rows):
        last = batch[-1]
        found.append({"id": f"estate-{last['id']}", "kind": "estate", "rows": batch, "at": last["at"],
                      "label": f"Inspection: {_worst(batch)} ({_iso(last['at'])})"})
    found.sort(key=lambda o: (o["at"], o["rows"][-1]["id"]), reverse=True)
    return found[:PICKS]


def _picked(options: list[dict], pick: str) -> dict | None:
    for option in options:
        if option["id"] == pick:
            return option
    return options[0] if options else None


# ---- how it works ------------------------------------------------------------------------

def _duty(rows: list[dict], check: str, decision: str, now: datetime) -> dict:
    """One duty card. `days` is the whole days since its last row, None with no row."""
    mine = [r for r in rows if r["check"] == check]
    last = mine[-1]["at"] if mine else None
    return {"check": check, "label": LABELS[check], "decision": decision, "last_at": _iso(last),
            "days": (now - last).days if last else None,
            "counts": _counts(mine),
            "rows": [{"at": _iso(r["at"]), "subject": r["subject"], "item": r["item"],
                      "verdict": r["verdict"], "reason": r["reason"]} for r in reversed(mine[-DUTY_ROWS:])]}


def _gate(cards, subject: str) -> dict | None:
    """The newest merge card for this PR that Gordon's gate wrote on, or None."""
    match = re.fullmatch(r"PR (\d+)", subject)
    if cards is None or match is None:
        return None
    pr = int(match.group(1))
    for card in reversed(cards):
        if str(card["args"].get("pr")) == str(pr) and card["args"].get("gate"):
            return {"gate": card["args"]["gate"], "review": card["args"].get("review"),
                    "status": card["status"], "at": _iso(card["at"])}
    return None


def _review_works(run: list[dict], cards) -> dict:
    overall = run[-1]
    lines = [r for r in run if r["item"].startswith("done ")]
    raised = {r["item"].removeprefix("flag "): r for r in run if r["item"].startswith("flag ")}
    match = re.fullmatch(r"PR (\d+)", overall["subject"])
    by_code = sum(r["by"] == "code" for r in lines)
    steps = [
        {"key": "pack", "label": "The pack", "detail": "the pack is not kept", "count": None},
        {"key": "code", "label": "Lines code decided", "detail": "by a bound test", "count": by_code},
        {"key": "judge", "label": "Lines left to the judge", "detail": "the model judged",
         "count": len(lines) - by_code},
        {"key": "flags", "label": "Flags raised", "detail": f"of {len(review.FLAGS)}", "count": len(raised)},
        {"key": "overall", "label": "Overall verdict", "detail": overall["verdict"], "count": 1},
    ]
    return {
        "kind": "review", "subject": overall["subject"],
        "pr": int(match.group(1)) if match else None,
        "at": _iso(overall["at"]), "overall": overall["verdict"], "reason": overall["reason"],
        "steps": steps,
        "lines": [{"n": _line_number(r["item"]), "verdict": r["verdict"], "reason": r["reason"],
                   "by": r["by"], "evidence": r["evidence"]} for r in lines],
        "flags": [{"name": name, "raised": name in raised,
                   "evidence": raised[name]["evidence"] if name in raised else [],
                   "reason": raised[name]["reason"] if name in raised else ""} for name in review.FLAGS],
        "gate": _gate(cards, overall["subject"]),
    }


def _line_number(item: str) -> int | None:
    tail = item.removeprefix("done ").strip()
    return int(tail) if tail.isdigit() else None


def _estate_works(batch: list[dict], home: Path) -> dict:
    last = batch[-1]
    failing = sum(r["verdict"] == store.FAIL for r in batch)
    report = f"estate-{last['at'].date().isoformat()}.md"
    reports = _files(home, "reports") or []
    return {
        "kind": "estate", "subject": "the Estate", "at": _iso(last["at"]), "overall": _worst(batch),
        "reason": f"{failing} of {len(batch)} segment(s) fail",
        "segments": [{"item": r["item"], "verdict": r["verdict"], "reason": r["reason"],
                      "evidence": r["evidence"]} for r in batch],
        "report": report if report in reports else None,
    }


def _works(option: dict | None, rows, cards, home: Path, now: datetime) -> dict | None:
    if option is None:
        return None
    if option["kind"] == "review":
        out = _review_works(option["rows"], cards)
    else:
        out = _estate_works(option["rows"], home)
    out["duties"] = [_duty(rows, check, decision, now) for check, decision in DUTIES]
    return out


# ---- machinery over time -----------------------------------------------------------------

def _tally(check: str, label: str, rows: list[dict], runs: int) -> dict:
    counts = _counts(rows)
    return {"check": check, "label": label, "runs": runs, "verdicts": len(rows), **counts,
            "cannot_tell_rate": _percent(counts[store.CANNOT_TELL], len(rows)),
            "by_code": _percent(sum(r["by"] == "code" for r in rows), len(rows))}


def _check_runs(check: str, shown: list[dict]) -> int:
    """Runs of one check: review runs for reviews, ten-minute sittings for the rest."""
    mine = [r for r in shown if r["check"] == check]
    return len(_runs(mine)) if check == "review" else len(_batches(mine))


def _nights(shown: list[dict], now: datetime) -> list[dict]:
    out = []
    for back in range(DAYS - 1, -1, -1):
        day = (now - timedelta(days=back)).date()
        counts = _counts([r for r in shown if r["at"].date() == day])
        out.append({"day": day.isoformat(), **counts})
    return out


def _reasons(shown: list[dict]) -> list[dict]:
    found = Counter(r["reason"] for r in shown if r["verdict"] == store.CANNOT_TELL and r["reason"])
    return [{"reason": reason, "count": n} for reason, n in found.most_common(REASONS)]


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def _model(trace, home: Path, since: datetime, now: datetime) -> dict | None:
    """His model calls from the trace and his tokens from the ledger, or None with neither."""
    calls = None
    if trace is not None:
        calls = [e for e in trace if e.get("type") == "llm"
                 and (at := _parse(e.get("ts"))) is not None and since < at <= now]
    used = _usage(home, since, now)
    if not calls and not used:
        return None
    calls = calls or []
    models = Counter(str(e.get("model") or "") for e in calls)
    ms = [float(e["ms"]) for e in calls if isinstance(e.get("ms"), int | float)]
    costs = [float(e["cost_usd"]) for e in calls if isinstance(e.get("cost_usd"), int | float)]
    tokens_in = sum(int(r.get("in") or 0) for r in used) if used is not None else None
    cached = sum(int(r.get("cached") or 0) for r in used) if used is not None else None
    return {
        "calls": len(calls) if trace is not None else None,
        "models": [{"model": m, "calls": n} for m, n in models.most_common()],
        "tokens_in": tokens_in,
        "tokens_out": sum(int(r.get("out") or 0) for r in used) if used is not None else None,
        "cached": cached,
        "cache_hit": _percent(cached, tokens_in) if tokens_in else None,
        "p50_ms": _quantile(ms, 0.5),
        "p95_ms": _quantile(ms, 0.95),
        "cost_usd": round(sum(costs), 6) if costs else None,
    }


def _over_time(rows, trace, home: Path, now: datetime) -> dict:
    since = now - timedelta(days=DAYS)
    shown = _within(rows, since, now)
    duties = [_tally(check, LABELS[check], [r for r in shown if r["check"] == check],
                     _check_runs(check, shown)) for check in store.CHECKS]
    total = _tally("all", "All checks", shown, sum(d["runs"] for d in duties))
    return {"days": DAYS, "duties": duties, "total": total, "nights": _nights(shown, now),
            "reasons": _reasons(shown), "model": _model(trace, home, since, now)}


# ---- what it learned, handoffs and rules -------------------------------------------------

def _changed(rows: list[dict]) -> list[dict]:
    """Each (check, subject, item) whose newest verdict differs from the one before."""
    history: dict[tuple, list[dict]] = {}
    for r in rows:
        history.setdefault((r["check"], r["subject"], r["item"]), []).append(r)
    out = []
    for (check, subject, item), seen in history.items():
        if len(seen) > 1 and seen[-1]["verdict"] != seen[-2]["verdict"]:
            out.append({"check": check, "subject": subject, "item": item, "was": seen[-2]["verdict"],
                        "now": seen[-1]["verdict"], "at": _iso(seen[-1]["at"]), "_id": seen[-1]["id"]})
    out.sort(key=lambda c: c["_id"], reverse=True)
    return [{k: v for k, v in c.items() if k != "_id"} for c in out[:CHANGED]]


def _learned(rows, home: Path) -> dict:
    reports = _files(home, "reports") or []
    scorecards = _files(home, "scorecards") or []
    return {"changed": _changed(rows),
            "reports": [{"name": n, "day": (m.group(0) if (m := DATE.search(n)) else None)} for n in reports],
            "scorecards": [{"name": n} for n in scorecards]}


def _handoffs(rows, cards, home: Path, now: datetime) -> dict:
    since = now - timedelta(days=DAYS)
    gated = None
    if cards is not None:
        gated = [c for c in cards if c["at"] is not None and since < c["at"] <= now and c["args"].get("gate")]
    reports = _files(home, "reports")
    return {"days": DAYS, "flows": [
        {"key": "merge_pass", "label": "Merge cards passed", "to": "Fox",
         "count": None if gated is None else sum(not _gate_block(c) for c in gated)},
        {"key": "merge_block", "label": "Merge cards blocked", "to": "Fox",
         "count": None if gated is None else sum(_gate_block(c) for c in gated)},
        {"key": "citations", "label": "Words to her score", "to": "Donna",
         "count": sum(r["check"] == "citation" for r in _within(rows, since, now))},
        {"key": "reports", "label": "Reports filed", "to": "the reports folder",
         "count": None if reports is None else len(reports)},
        {"key": "owner", "label": "Through Alfred", "to": "Mr Nair", "count": None},
    ]}


def _rules() -> dict:
    gordon = agents.PROFILES[agents.GORDON]
    return {"rules": [
        {"label": "Tools that read", "value": ", ".join(profile.READS)},
        {"label": "Tools that write", "value": ", ".join(profile.WRITES)},
        {"label": "Tools that ask Donna", "value": ", ".join(profile.ASKS)},
        {"label": "Verdicts", "value": ", ".join(store.VERDICTS)},
        {"label": "Checks", "value": ", ".join(store.CHECKS)},
        {"label": "Review flags", "value": ", ".join(review.FLAGS)},
        {"label": "Calls", "value": ", ".join(gordon.calls) if gordon.calls else "nobody"},
        {"label": "Persona cap", "value": f"{gordon.persona_tokens} tokens"},
        {"label": "Judge's model", "value": jobs.OPUS},
    ]}


# ---- the page ----------------------------------------------------------------------------

def _empty(gap: str) -> dict:
    return {"sections": dict.fromkeys(SECTION_KEYS), "picker": {"unit": "review", "options": [], "picked": None},
            "gaps": [gap, *ALWAYS_GAPS]}


# A vitals tile with no value, and the line that says why.
TILE_GAPS = (
    ("blocks", "Vitals: gate blocks are not recorded, there is no approvals.db"),
    ("turns", "Vitals: Gordon's turns are not recorded, there is no trace"),
    ("tokens", "Vitals: Gordon's tokens are not recorded, there is no usage ledger"),
)


def _gaps(sections: dict) -> list[str]:
    gaps = list(ALWAYS_GAPS)
    values = {t["key"]: t["value"] for t in sections["vitals"]["tiles"]}
    gaps += [line for key, line in TILE_GAPS if values[key] is None]
    if sections["over_time"]["model"] is None:
        gaps.append("Machinery over time: Gordon's model calls are not recorded")
    if sections["works"] is None:
        gaps.append("How it works: no review to pick")
    return gaps


def sections(home: Path | str, now: datetime | None = None, pick: str = "") -> dict:
    """Gordon's seven sections, the picker and the gaps (decision 0146). Read only."""
    home = Path(home)
    now = now or datetime.now(UTC)
    rows = _verdicts(home)
    if rows is None:
        return _empty(NO_STORE)
    if not rows:
        return _empty(NO_VERDICT)
    cards, trace = _cards(home), _trace(home)
    options = _options(rows)
    chosen = _picked(options, pick)
    out = {
        "vitals": _vitals(rows, cards, trace, home, now),
        "did": _did(rows, cards, now),
        "works": _works(chosen, rows, cards, home, now),
        "over_time": _over_time(rows, trace, home, now),
        "learned": _learned(rows, home),
        "handoffs": _handoffs(rows, cards, home, now),
        "rules": _rules(),
    }
    picker = {"unit": "review", "options": [{"id": o["id"], "label": o["label"]} for o in options],
              "picked": chosen["id"] if chosen else None}
    return {"sections": out, "picker": picker, "gaps": _gaps(out)}
