"""The Manor in depth: Alfred's ledger, read from what the Estate keeps (decision 0155).

`sections(home, now, pick)` fills the seven sections of Alfred's in-depth page.
Everything is opened read-only:

    traces/*.jsonl            his turns, model calls, tool calls and memory checks
    traces/manifests/*.jsonl  the context each model call was sent
    usage.jsonl               his tokens, by model and turn
    routing.jsonl             the router's choice for each turn
    approvals.db              the write approvals and their verdicts, mode=ro
    inbox.db                  the inbox sorter's categories, mode=ro
    self/self.db              the lessons, mode=ro
    state.db                  facts, episodes and pending facts, mode=ro

Only lines tagged agent "alfred" are his: an untagged line is not counted.
Nothing here creates a file or a folder: a database is opened only when it is
already a file, and never through a store's own helper, which makes the store
as it opens it. A thing nothing records is None and gets a line in `gaps`.
With no turn of Alfred's in the traces every section is None.

Tokens are input less cached input plus output, the sum the other pages use.
A fact is held while its `valid_to` is empty: a fact that was superseded and
a fact that was forgotten are both closed that way, and only the first of
them points at a successor.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.config import Settings
from estate.ops import indepth_precinct, observability, pricing
from estate.runtime import agents, budget, inbox_sorter, model_router

SECTION_KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")

DAY = timedelta(days=1)
WEEK = 7                         # days a baseline and the handoffs cover
DAYS = 14                        # days the machinery covers
PICKS = 30                       # options in the picker
RECENT = 40                      # rows in the logbook and the approvals list
SHOWN = 10                       # superseded facts and lessons shown
ROUTES = ("quick", "standard", "deep")
DELEGATE = "delegate_task"       # the tool that hands a build to Fox

NO_STORE = "Alfred's traces hold no turn of his yet"
ALWAYS_GAPS = (
    "Vitals: claims against receipts are not recorded here, they are on Gordon's page",
    "How it works: time in each room per turn is not recorded",
    "How it works: latency to first word on a call is not recorded",
    ("What it learned: a consolidation run's own counts (candidates, merged, dropped) are not recorded, "
     "it writes no run log"),
    "What it learned: the self card before and after is not recorded",
    "Handoffs: the shadow ladder's unasked count is not recorded here",
    "Handoffs: Donna's and Gordon's handoffs from Alfred are not recorded as counts",
    "Rules: quiet hours are not recorded, the scheduler holds no such setting",
)
# (what was looked for, the line when it is not there)
SOURCE_GAPS = (
    ("usage", "Vitals: tokens and dollars are not recorded, there is no usage ledger"),
    ("routes", "What it did: routes, sticky and escalated are not recorded, there is no routing ledger"),
    ("mail", "What it did: the inbox by category is not recorded, there is no inbox store"),
    ("context", "How it works: the context table is not recorded for this turn, it has no context manifest"),
    ("memory", "What it learned: facts, episodes and pending facts are not recorded, there is no memory store"),
    ("lessons", "What it learned: lessons are not recorded, there is no self store"),
    ("cards", "Handoffs: approvals are not recorded, there is no approvals store"),
)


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
    """The rows of one query as dicts, or None when the file is missing or unreadable."""
    conn = read_only(path)
    if conn is None:
        return None
    try:
        with closing(conn):
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
    except sqlite3.Error:
        return None


def _lines(path: Path, holding: str = "") -> list[dict] | None:
    """The JSON objects of one .jsonl file, or None when it is not a readable file.
    With `holding`, only the lines that contain that text are parsed."""
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    out = []
    for line in lines:
        if holding and holding not in line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def _stamped(rows: list[dict] | None, column: str) -> list[dict] | None:
    """The rows that carry a readable time in `column`, each with it as `at`."""
    if rows is None:
        return None
    out = [{**r, "at": _parse(r.get(column))} for r in rows]
    return [r for r in out if r["at"] is not None]


def _usage(home: Path) -> list[dict] | None:
    """Alfred's usage ledger rows, a repeated turn row once, or None with no ledger."""
    rows = _stamped(_lines(home / "usage.jsonl"), "ts")
    if rows is None:
        return None
    out, seen = [], set()
    for rec in rows:
        if rec.get("agent") != agents.ALFRED:
            continue
        key = tuple(rec.get(k) for k in ("turn_id", "kind", "subagent", "in", "out"))
        if rec.get("turn_id") and key in seen:
            continue
        seen.add(key)
        out.append(rec)
    return out


def _trace(home: Path) -> list[dict]:
    """Alfred's trace events in the order written, each with its time as `at`."""
    events, _errors, _files = observability.read_events(home)
    # read_events shares its dicts between callers, so each is copied, never changed.
    return _stamped([e for e in events if e.get("agent") == agents.ALFRED], "ts") or []


def _routes(home: Path) -> dict[str, dict] | None:
    """The router's ledger row for each turn id, or None with no ledger."""
    rows = _lines(home / model_router.LEDGER)
    if rows is None:
        return None
    return {str(r["turn_id"]): r for r in rows if r.get("turn_id")}


def _manifest(home: Path, turn_id: str) -> dict | None:
    """The context manifest of the turn's first loop call, or None when none was written."""
    base = home / "traces" / "manifests"
    if not base.is_dir():
        return None
    for path in sorted(base.glob("*.jsonl"), reverse=True):
        calls = [m for m in _lines(path, turn_id) or []
                 if m.get("turn_id") == turn_id and m.get("agent") == agents.ALFRED
                 and m.get("kind") in budget.LOOP_KINDS]
        if calls:
            return min(calls, key=lambda m: _n(m.get("call_index")))
    return None


def _turns(events: list[dict], routes: dict[str, dict] | None) -> list[dict]:
    """Alfred's turns, oldest first, each with what the router chose for it."""
    out = []
    for turn in observability.group_turns(events):
        at = _parse(turn.get("ts"))
        if at is None or not turn["turn_id"]:
            continue
        end = _parse(turn.get("end_ts"))
        inside = turn["events"]
        row = (routes or {}).get(str(turn["turn_id"])) or {}
        out.append({
            "id": str(turn["turn_id"]), "at": at, "events": inside,
            "seconds": round((end - at).total_seconds(), 1) if end else None,
            "channel": next((e.get("channel") for e in inside if e.get("type") == "channel"), None),
            "route": row.get("size"), "model": row.get("used") or row.get("pick") or turn.get("model"),
            "escalated": bool(row.get("escalated")), "sticky": bool(row.get("sticky")),
            "tools": [e for e in inside if e.get("type") == "tool"],
            "you": turn["user_message"] or None, "alfred": turn.get("reply") or None,
            "finished": not turn.get("unfinished"),
        })
    return out


def _read(home: Path) -> dict:
    """Everything the page reads, each store None when it is not there."""
    events = _trace(home)
    routes = _routes(home)
    state, self_db = home / "state.db", home / "self" / "self.db"
    return {
        "routes": routes, "turns": _turns(events, routes), "usage": _usage(home),
        "tools": [e for e in events if e.get("type") == "tool"],
        "checks": [e for e in events if e.get("type") == "memory_injected"],
        "runs": [e for e in events if e.get("type") == "consolidation"],
        "cards": _stamped(_query(home / "approvals.db", "SELECT id, tool, status, created_at, decided_at "
                                 "FROM requests WHERE tool NOT IN ('merge_pr', 'pass_to_fox') "   # 0273: Fox's
                                 "ORDER BY id"), "created_at"),
        "mail": _stamped(_query(home / inbox_sorter.FILE, "SELECT category, sorted_at FROM sorted"),
                         "sorted_at"),
        "facts": _query(state, "SELECT id, content, COALESCE(learnt_at, created_at) AS learnt, valid_to, "
                        "superseded_by FROM facts ORDER BY id"),
        "episodes": _query(state, "SELECT created_at FROM episodes"),
        "pending": _query(state, "SELECT status, created_at, decided_at FROM pending_facts"),
        "lessons": _query(self_db, "SELECT text, status, created_at FROM lessons ORDER BY id DESC"),
    }


# ---- counting ----------------------------------------------------------------------------

def _within(rows: list[dict] | None, since: datetime, until: datetime) -> list[dict] | None:
    return None if rows is None else [r for r in rows if since < r["at"] <= until]


def _count(rows: list[dict] | None) -> int | None:
    return None if rows is None else len(rows)


def _used(rows: list[dict]) -> int:
    """Tokens of ledger rows: input less cached input, plus output."""
    return sum(_n(r.get("in")) - _n(r.get("cached")) + _n(r.get("out")) for r in rows)


def _dollars(rows: list[dict]) -> float | None:
    """The API-equivalent price of ledger rows, or None when any model has no list price."""
    total = 0.0
    for r in rows:
        model = str(r.get("model") or "")
        if pricing.list_price(model) is None:
            return None
        cached, written = _n(r.get("cached")), _n(r.get("cache_write"))
        total += pricing.api_equivalent(model, {
            "in": max(0, _n(r.get("in")) - cached - written), "out": _n(r.get("out")),
            "cache_read": cached, "cache_write": written})["usd"]
    return round(total, 4)


def _cache_hit(rows: list[dict]) -> float | None:
    return _percent(sum(_n(r.get("cached")) for r in rows), sum(_n(r.get("in")) for r in rows))


def _hits(checks: list[dict]) -> int:
    """The memory checks that put a fact or an episode in the prompt."""
    return sum(1 for e in checks if _n(e.get("facts")) + _n(e.get("episodes")) > 0)


def _failed(tools: list[dict]) -> int:
    return sum(1 for e in tools if e.get("ok") is False)


def _median_seconds(turns: list[dict]) -> float | None:
    took = [t["seconds"] for t in turns if t["seconds"] is not None]
    return round(statistics.median(took), 1) if took else None


def _open_at(spans: list[tuple], moment: datetime) -> int:
    """How many (began, closed) spans were open at `moment`: begun by then and not
    yet closed. A span whose start cannot be read is left out."""
    count = 0
    for began, closed in spans:
        start = _parse(began)
        if start is None or start > moment:
            continue
        if closed is not None and ((_parse(closed) or moment) <= moment):
            continue
        count += 1
    return count


def _day(at: datetime) -> str:
    return at.astimezone(UTC).date().isoformat()


def _by_day(rows: list[dict], days: list[str]) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {day: [] for day in days}
    for r in rows:
        if _day(r["at"]) in found:
            found[_day(r["at"])].append(r)
    return found


# ---- the sections ------------------------------------------------------------------------

def _tile(key: str, label: str, unit: str, measure, now: datetime, mean: bool = True) -> dict:
    """One vitals tile: `measure(since, until)` over the last 24 hours, and over the
    seven days before them as the baseline (a daily mean for a count, the same
    measure over the week for a rate or a median)."""
    base = measure(now - (WEEK + 1) * DAY, now - DAY)
    if mean and base is not None:
        base = round(base / WEEK, 2)
    return {"key": key, "label": label, "value": measure(now - DAY, now), "unit": unit, "baseline": base}


def _vitals(d: dict, now: datetime) -> dict:
    def over(name: str, value):
        def measure(since: datetime, until: datetime):
            rows = _within(d[name], since, until)
            return None if rows is None else value(rows)
        return measure

    escalated = over("turns", lambda rows: sum(1 for t in rows if t["escalated"]))
    return {"tiles": [
        _tile("turns", "Turns 24 h", "turns", over("turns", len), now),
        _tile("tool_calls", "Tool calls", "calls", over("tools", len), now),
        _tile("tool_fails", "Tool fails", "calls", over("tools", _failed), now),
        _tile("median_turn", "Median turn", "s", over("turns", _median_seconds), now, mean=False),
        _tile("escalated", "Escalated", "turns",
              escalated if d["routes"] is not None else lambda since, until: None, now),
        _tile("tokens", "Tokens", "tokens", over("usage", _used), now),
        _tile("cache_hit", "Cache hit", "%", over("usage", _cache_hit), now, mean=False),
        _tile("memory_hit", "Memory hit", "%",
              over("checks", lambda rows: _percent(_hits(rows), len(rows))), now, mean=False),
        _tile("dollars", "API dollars", "$", over("usage", _dollars), now),
        _tile("approvals", "Approvals", "cards", over("cards", len), now),
        _tile("mail_sorted", "Mail sorted", "mails", over("mail", len), now),
        # Gordon's claims are his page: never a number here.
        {"key": "claims_ok", "label": "Claims ok", "value": None, "unit": "%", "baseline": None},
    ]}


def _outcome(turn: dict) -> str:
    if not turn["finished"]:
        return "unfinished"
    return "tool failed" if _failed(turn["tools"]) else "replied"


def _turn_tokens(usage: list[dict] | None, turn_id: str) -> int | None:
    rows = [r for r in usage or [] if str(r.get("turn_id") or "") == turn_id]
    return _used(rows) if rows else None


def _did(d: dict, now: datetime) -> dict:
    turns = _within(d["turns"], now - DAY, now)
    routed = d["routes"] is not None
    by_channel = Counter(t["channel"] for t in turns)
    by_route = Counter(t["route"] for t in turns)
    mail = _within(d["mail"], now - DAY, now)
    by_category = Counter(m["category"] for m in mail or [])
    return {
        "from": _iso(now - DAY), "to": _iso(now),
        "channels": [{"channel": channel, "count": count} for channel, count
                     in sorted(by_channel.items(), key=lambda kv: (-kv[1], str(kv[0])))],
        "turns": [{"at": _iso(t["at"]), "channel": t["channel"],
                   "route": t["route"] if t["route"] in ROUTES else None,
                   "escalated": t["escalated"] if t["route"] in ROUTES else None} for t in turns],
        "routes": [{"route": r, "count": by_route[r]} for r in ROUTES] if routed else None,
        "escalated": sum(1 for t in turns if t["escalated"]) if routed else None,
        "sticky": sum(1 for t in turns if t["sticky"]) if routed else None,
        "logbook": [{"turn": t["id"], "at": _iso(t["at"]), "channel": t["channel"], "route": t["route"],
                     "tools": len(t["tools"]), "tokens": _turn_tokens(d["usage"], t["id"]),
                     "seconds": t["seconds"], "outcome": _outcome(t)}
                    for t in reversed(turns[-RECENT:])],
        "inbox": None if mail is None else [
            {"category": key, "label": label, "count": by_category[key]}
            for key, label in inbox_sorter.CATEGORIES.items()],
    }


def _context(manifest: dict | None) -> list[dict] | None:
    """The context table: tokens sent by kind of block, and how many of them were cached."""
    if manifest is None:
        return None
    found: dict[str, dict] = {}
    for block in manifest.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        source = str(block.get("type") or "")
        row = found.setdefault(source, {"source": source, "tokens": 0, "cached": 0})
        row["tokens"] += _n(block.get("tokens"))
        if block.get("in_cached_prefix"):
            row["cached"] += _n(block.get("tokens"))
    return list(found.values())


def _loop(turn: dict) -> list[dict]:
    """The turn's loop, a row for each tool call and for a model call that asked
    for none. A step that called several tools carries its tokens on its first
    row only, so the columns add up."""
    rows, step, fresh = [], 0, None
    for ev in turn["events"]:
        if ev.get("type") == "llm" and ev.get("kind") in budget.LOOP_KINDS:
            if fresh:
                rows.append(fresh)
            step += 1
            usage = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
            fresh = {"step": step, "in": _n(usage.get("in")), "cached": _n(usage.get("cached")),
                     "out": _n(usage.get("out")), "tool": None, "ms": None, "result": None}
        elif ev.get("type") == "tool":
            row = fresh or {"step": step or None, "in": None, "cached": None, "out": None}
            ms = ev.get("duration_ms")
            rows.append({**row, "tool": ev.get("tool"), "ms": _n(ms) if ms is not None else None,
                         "result": "failed" if ev.get("ok") is False else "ok"})
            fresh = None
    if fresh:
        rows.append(fresh)
    return rows


def _works(d: dict, turn: dict, manifest: dict | None) -> dict:
    loop = _loop(turn)
    calls = [r for r in loop if r["tool"] is not None]
    steps = [r for r in loop if r["in"] is not None]
    totals = {"in": sum(r["in"] for r in steps), "cached": sum(r["cached"] for r in steps),
              "out": sum(r["out"] for r in steps), "calls": len(calls),
              "failed": sum(1 for r in calls if r["result"] == "failed")}
    spent = [r for r in d["usage"] or [] if str(r.get("turn_id") or "") == turn["id"]]
    return {
        "turn": {"id": turn["id"], "at": _iso(turn["at"]), "channel": turn["channel"],
                 "seconds": turn["seconds"], "route": turn["route"], "model": turn["model"]},
        "said": {"you": turn["you"], "alfred": turn["alfred"]},
        "context": _context(manifest),
        "loop": loop,
        "totals": totals,
        "budget": {
            # the budget's own sum: the largest input of any step, plus every step's output
            "tokens": max(r["in"] for r in steps) + totals["out"] if steps else None,
            "tokens_limit": budget._env_int(budget.TOKENS_ENV, budget.DEFAULT_TOKENS),
            "seconds": turn["seconds"],
            "seconds_limit": budget._env_int(budget.SECONDS_ENV, budget.DEFAULT_SECONDS),
            "steps": len(steps), "steps_limit": Settings().max_iterations,
            "cached_pct": _percent(totals["cached"], totals["in"]),
            "dollars": _dollars(spent) if spent else None,
        },
    }


def _tool_rows(tools: list[dict]) -> list[dict]:
    found: dict[str, list[dict]] = {}
    for ev in tools:
        found.setdefault(str(ev.get("tool") or ""), []).append(ev)
    out = []
    for name, calls in found.items():
        took = [_n(e["duration_ms"]) for e in calls if e.get("duration_ms") is not None]
        out.append({"tool": name, "calls": len(calls), "fail": _failed(calls),
                    "p50_ms": _quantile(took, 0.5), "p95_ms": _quantile(took, 0.95)})
    return sorted(out, key=lambda r: (-r["calls"], r["tool"]))


def _model_rows(usage: list[dict]) -> list[dict]:
    found: dict[str, list[dict]] = {}
    for r in usage:
        found.setdefault(str(r.get("model") or ""), []).append(r)
    out = [{"model": model, "turns": len({r["turn_id"] for r in rows if r.get("turn_id")}),
            "tokens": _used(rows), "dollars": _dollars(rows)} for model, rows in found.items()]
    return sorted(out, key=lambda m: (-m["tokens"], m["model"]))


def _over_time(d: dict, now: datetime) -> dict:
    days = [_day(now - n * DAY) for n in range(DAYS - 1, -1, -1)]
    tools = [e for day in _by_day(d["tools"], days).values() for e in day]
    checks = _by_day(d["checks"], days)
    spent = None if d["usage"] is None else _by_day(d["usage"], days)
    return {
        "days": DAYS,
        "tools": _tool_rows(tools),
        "models": None if spent is None else _model_rows([r for day in spent.values() for r in day]),
        "cache": None if spent is None else [{"day": day, "pct": _cache_hit(spent[day])} for day in days],
        "dollars": None if spent is None else [{"day": day, "dollars": _dollars(spent[day])} for day in days],
        "memory": [{"day": day, "hits": _hits(checks[day]), "checks": len(checks[day])} for day in days],
    }


def _counted(key: str, label: str, rows: list[dict] | None, held, spans, moment: datetime) -> dict:
    """One memory count: how many rows `held` picks now, and how many of the
    (began, closed) `spans` were open a week ago. Both None with no store."""
    if rows is None:
        return {"key": key, "label": label, "value": None, "week_ago": None}
    return {"key": key, "label": label, "value": sum(1 for r in rows if held(r)),
            "week_ago": _open_at([spans(r) for r in rows], moment)}


def _superseded(facts: list[dict] | None) -> list[dict] | None:
    """The facts a newer fact replaced, newest first. A forgotten fact is closed
    with no successor, so it is not one of these."""
    if facts is None:
        return None
    by_id = {f["id"]: f for f in facts}
    out = [{"before": f["content"], "after": (by_id.get(f["superseded_by"]) or {}).get("content"),
            "at": _iso(_parse(f["valid_to"]))} for f in facts if f["superseded_by"] is not None]
    return sorted(out, key=lambda r: r["at"] or "", reverse=True)[:SHOWN]


def _learned(d: dict, now: datetime) -> dict:
    ago = now - WEEK * DAY
    lessons = d["lessons"]
    return {
        "counts": [
            # held means valid_to is empty: superseded and forgotten facts are both closed
            _counted("facts", "Facts held", d["facts"], lambda r: r["valid_to"] is None,
                     lambda r: (r["learnt"], r["valid_to"]), ago),
            _counted("episodes", "Episodes", d["episodes"], lambda r: True,
                     lambda r: (r["created_at"], None), ago),
            _counted("pending", "Facts waiting on you", d["pending"], lambda r: r["status"] == "waiting",
                     lambda r: (r["created_at"], r["decided_at"]), ago),
            _counted("lessons", "Lessons", lessons, lambda r: True, lambda r: (r["created_at"], None), ago),
        ],
        "superseded": _superseded(d["facts"]),
        "lessons": None if lessons is None else [
            {"text": r["text"], "status": r["status"]} for r in lessons[:SHOWN]],
    }


def _flow(key: str, label: str, to: str, count: int | None) -> dict:
    return {"key": key, "label": label, "from": agents.DISPLAY[agents.ALFRED], "to": to, "count": count}


def _handoffs(d: dict, now: datetime) -> dict:
    since = now - WEEK * DAY
    cards = _within(d["cards"], since, now)
    delegated = [e for e in _within(d["tools"], since, now) if e.get("tool") == DELEGATE]
    return {
        "days": WEEK,
        "flows": [
            _flow("approvals", "Writes sent for approval", "Mr Nair", _count(cards)),
            _flow("fox", "Builds handed to Fox", agents.DISPLAY[agents.FOX], len(delegated)),
            _flow("memory", "Consolidation runs", "Memory", len(_within(d["runs"], since, now))),
            # nothing records these two as counts
            _flow("donna", "Asked of Donna", agents.DISPLAY[agents.ORACLE], None),
            _flow("gordon", "Asked of Gordon", agents.DISPLAY[agents.GORDON], None),
        ],
        "approvals": None if cards is None else [
            {"id": c["id"], "tool": c["tool"], "verdict": c["status"], "minutes": _minutes(c)}
            for c in reversed(cards[-RECENT:])],
    }


def _minutes(card: dict) -> float | None:
    """Minutes from asked to decided, None while the card waits."""
    decided = _parse(card.get("decided_at"))
    return None if decided is None else round((decided - card["at"]).total_seconds() / 60, 1)


def _rules() -> dict:
    """The limits Alfred runs under, read from the code and the environment as they are now."""
    rules = [
        ("Steps a turn may take", Settings().max_iterations),
        ("Tokens a turn may spend", budget._env_int(budget.TOKENS_ENV, budget.DEFAULT_TOKENS)),
        ("Seconds a turn may run", budget._env_int(budget.SECONDS_ENV, budget.DEFAULT_SECONDS)),
        *((f"Model on the {route} route", model_router.model_name(model_router.TABLE[route]))
          for route in ROUTES),
        ("Minutes a stepped-up route sticks", model_router.STICKY_MINUTES),
        ("Failed tools before a step up", model_router.FAILED_TOOLS),
        ("Approval before a write", "every write"),
        ("Quiet hours", None),
    ]
    return {"rules": [{"label": label, "value": value} for label, value in rules]}


# ---- the page ----------------------------------------------------------------------------

def _empty(gap: str) -> dict:
    return {"sections": dict.fromkeys(SECTION_KEYS), "picker": {"unit": "turn", "options": [], "picked": None},
            "gaps": [gap, *ALWAYS_GAPS]}


def _label(turn: dict) -> str:
    at = turn["at"].astimezone(UTC).strftime("%d %b %H:%M")
    return f"{at}, {turn['channel']}" if turn["channel"] else at


def sections(home: Path, now: datetime | None = None, pick: str = "") -> dict:
    """The seven sections of Alfred's page, the turn picker and the gaps.

    `pick` is a turn id from the picker; anything else opens his latest turn."""
    home = Path(home)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    d = _read(home)
    if not d["turns"]:
        return _empty(NO_STORE)
    latest = list(reversed(d["turns"][-PICKS:]))
    chosen = next((t for t in latest if t["id"] == pick), latest[0])
    manifest = _manifest(home, chosen["id"])
    found = {"usage": d["usage"], "routes": d["routes"], "mail": d["mail"], "context": manifest,
             "memory": d["facts"], "lessons": d["lessons"], "cards": d["cards"]}
    out = {
        "vitals": _vitals(d, now),
        "did": _did(d, now),
        "works": _works(d, chosen, manifest),
        "over_time": _over_time(d, now),
        "learned": _learned(d, now),
        "handoffs": _handoffs(d, now),
        "rules": _rules(),
    }
    picker = {"unit": "turn", "picked": chosen["id"],
              "options": [{"id": t["id"], "label": _label(t)} for t in latest]}
    gaps = [*ALWAYS_GAPS, *(line for key, line in SOURCE_GAPS if found[key] is None)]
    return {"sections": out, "picker": picker, "gaps": gaps}
