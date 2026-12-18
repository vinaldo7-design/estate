"""The Wing in depth: Fox's drawing set, read from what the Estate keeps (decision 0154).

`sections(home, now, pick)` fills the seven sections of Fox's in-depth page.
Everything is opened read-only:

    state.db            his jobs and their slices, opened with SQLite's mode=ro
    usage.jsonl         his tokens, by model
    traces/*.jsonl      his model calls and the tool calls that failed
    approvals.db        the merge cards, mode=ro
    gordon/gordon.db    Gordon's review verdicts on his PRs, mode=ro
    self/self.db        the recipes (skills rows with a ladder status), mode=ro
    agents/fox/audits/  the names of the overnight audit reports

Nothing here creates a file or a folder: a database is opened only when it is
already a file, and never through the job board's or self-memory's own helpers,
which make the store as they open it. A thing nothing records is None and gets
a line in `gaps`. With no job board, or one with no job of Fox's, every section
is None.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import indepth_precinct, observability, pricing
from estate.runtime import agents, audit, job_spend, jobs, pool, tree

SECTION_KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")

DAY = timedelta(days=1)
DAYS = 14                        # days the timelines and the machinery cover
PICKS = 30                       # options in the picker
RECENT = 40                      # rows in "what it did"

WAITING = (jobs.DRAFTED, jobs.NEEDS_YOU, jobs.AWAITING_MR)   # statuses that wait on Mr Nair
STAGES = ("plan", "build", "review", "scouts", "summaries")

NO_STORE = "Fox's job board is not there yet"
NO_JOB = "Fox's job board holds no job yet"
ALWAYS_GAPS = (
    "What it did: time in each status is not recorded, only started, updated and ended times are kept",
    "Machinery over time: the builder pool's use over time is not recorded",
    "Machinery over time: tests added and the suite's growth are not recorded",
    "Machinery over time: flaky tests are not recorded",
    "How it works: the smoke check is not recorded",
    "How it works: release notes are not recorded",
    "How it works: the Drafting room's plan tokens are not recorded apart from the job's",
    "Vitals: auto roll backs are not recorded as a count",
    "Vitals: builders now is not recorded, a slice is written only after its build",
    "Handoffs: Donna's requests from Fox are not recorded",
    "Handoffs: when a job was sent back is not recorded, only how often it was reopened in all",
)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


# ---- reading, read-only ------------------------------------------------------------------

read_only = indepth_precinct.read_only
_parse = indepth_precinct._parse
_iso = indepth_precinct._iso
_percent = indepth_precinct._percent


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


def _json_list(value) -> list:
    try:
        out = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return out if isinstance(out, list) else []


def _jobs(home: Path) -> list[dict] | None:
    """Fox's jobs, oldest first, or None with no readable board."""
    return _query(home / "state.db", "SELECT * FROM jobs WHERE agent = ? ORDER BY id", (agents.FOX,))


def _slices(home: Path, mine: list[dict]) -> list[dict] | None:
    """The slices of those jobs, oldest first, or None with no readable slices table."""
    ids = {j["id"] for j in mine}
    rows = _query(home / "state.db", "SELECT * FROM slices ORDER BY id")
    return None if rows is None else [r for r in rows if r["job_id"] in ids]


def _usage(home: Path) -> list[dict] | None:
    """Fox's usage ledger rows, a repeated turn row once, or None with no ledger."""
    path = home / "usage.jsonl"
    if not path.is_file():
        return None
    out, seen = [], set()
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict) or rec.get("agent") != agents.FOX:
            continue
        at = _parse(rec.get("ts"))
        if at is None:
            continue
        key = tuple(rec.get(k) for k in ("turn_id", "kind", "subagent", "in", "out"))
        if rec.get("turn_id") and key in seen:
            continue
        seen.add(key)
        out.append({**rec, "at": at})
    return out


def _trace(home: Path) -> list[dict] | None:
    """Fox's trace events, or None when there is no trace file."""
    events, _errors, files = observability.read_events(home)
    if not files:
        return None
    return [e for e in events if e.get("agent") == agents.FOX]


def _cards(home: Path) -> list[dict] | None:
    """The merge cards in approvals.db, oldest first, or None with no readable file."""
    return indepth_precinct._cards(home)


def _reviews(home: Path) -> list[dict] | None:
    """Gordon's overall review verdicts, oldest first, or None with no readable store."""
    rows = indepth_precinct._verdicts(home)
    if rows is None:
        return None
    return [r for r in rows if r["check"] == "review" and r["item"] == "overall"]


def _recipes(home: Path) -> list[dict] | None:
    """The skills rows with a ladder status, by name, or None with no readable store."""
    return _query(home / "self" / "self.db",
                  "SELECT id, name, status, stale FROM skills WHERE status != '' ORDER BY name")


def _audits(home: Path) -> list[str] | None:
    base = home.joinpath(*audit.FOLDER)
    if not base.is_dir():
        return None
    return sorted(p.name for p in base.glob("*.md") if p.is_file())


# ---- counting ----------------------------------------------------------------------------

def _recent(at: datetime | None, since: datetime, now: datetime) -> bool:
    return at is not None and since < at <= now


def _slice_at(s: dict) -> datetime | None:
    """When a slice finished; an older row has only the time it was written."""
    return _parse(s.get("ended_at")) or _parse(s.get("created_at"))


def _tokens(row: dict) -> int | None:
    """Tokens used by a job or slice row (cached input apart), or None when not recorded."""
    if row.get("tokens_in") is None or row.get("tokens_out") is None:
        return None
    return job_spend.used({"in": row["tokens_in"], "out": row["tokens_out"],
                           "cached": row.get("tokens_cached")})


def _used(rows: list[dict]) -> int:
    return sum(job_spend.used({"in": int(r.get("in") or 0), "out": int(r.get("out") or 0),
                               "cached": int(r.get("cached") or 0)}) for r in rows)


def _dollars(rows: list[dict]) -> float | None:
    """The API-equivalent price of ledger rows, or None when any model has no list price."""
    total = 0.0
    for r in rows:
        model = str(r.get("model") or "")
        if pricing.list_price(model) is None:
            return None
        cached = int(r.get("cached") or 0)
        written = int(r.get("cache_write") or 0)
        total += pricing.api_equivalent(model, {
            "in": max(0, int(r.get("in") or 0) - cached - written), "out": int(r.get("out") or 0),
            "cache_read": cached, "cache_write": written})["usd"]
    return round(total, 4)


def _label(status: str) -> str:
    return jobs.WORDS.get(status, status)


def _stage(row: dict) -> str:
    """The stage a ledger row belongs to, from its kind and the worker that wrote it."""
    worker = str(row.get("subagent") or "")
    if worker.startswith("writer:"):
        return "review" if worker.endswith("-review") else "build"
    return {"subagent": "scouts", "compact": "summaries"}.get(row.get("kind"), "plan")


def _event_stage(event: dict) -> str:
    worker = str(event.get("worker") or "")
    if not worker:
        return "plan"
    return "review" if worker.endswith("-review") else "build"


# ---- vitals ------------------------------------------------------------------------------

def _tile(key: str, label: str, value, unit: str) -> dict:
    return {"key": key, "label": label, "value": value, "unit": unit}


def _vitals(mine, slices, usage, recipes, now: datetime) -> dict:
    since = now - DAY
    known = slices is not None       # no slices table: the slice tiles are not recorded
    slices = slices or []
    moved = [j for j in mine if _recent(_parse(j.get("updated_at")), since, now)]
    live = [j for j in mine if j["status"] == jobs.LIVE
            and _recent(_parse(j.get("ended_at") or j.get("updated_at")), since, now)]
    built = [s for s in slices if _recent(_slice_at(s), since, now)]
    judged = [s for s in slices if s.get("verdict")
              and _recent(_slice_at(s), now - timedelta(days=DAYS), now)]
    first = sum(s["verdict"] == tree.MERGED and not s.get("step_ups") for s in judged)
    tokens = dollars = hit = None
    if usage is not None:
        day = [r for r in usage if _recent(r["at"], since, now)]
        tokens, dollars = _used(day), _dollars(day)
        hit = _percent(sum(int(r.get("cached") or 0) for r in day), sum(int(r.get("in") or 0) for r in day))
    return {"tiles": [
        _tile("moved", "Jobs moved 24 h", len(moved), "jobs"),
        _tile("live", "Went live 24 h", len(live), "jobs"),
        _tile("waiting", "Waiting on you", sum(j["status"] in WAITING for j in mine), "jobs"),
        _tile("slices", "Slices built 24 h", len(built) if known else None, "slices"),
        _tile("first_time", "First-time pass", _percent(first, len(judged)), "%"),
        _tile("step_ups", "Step-ups 24 h",
              sum(int(s.get("step_ups") or 0) for s in built) if known else None, "step-ups"),
        _tile("rollbacks", "Auto roll backs", None, "jobs"),
        _tile("build_time", "Build time 24 h",
              round(sum(float(s.get("minutes") or 0) for s in built), 1) if known else None, "min"),
        _tile("tokens", "Tokens 24 h", tokens, "tokens"),
        _tile("dollars", "API-equivalent dollars 24 h", dollars, "USD"),
        _tile("cache_hit", "Cache hit 24 h", hit, "%"),
        _tile("builders", "Builders now", None, "builders"),
        _tile("tests_added", "Tests added 24 h", None, "tests"),
        _tile("proven", "Recipes proven",
              None if recipes is None else sum(r["status"] == "proven" for r in recipes), "recipes"),
    ]}


# ---- what it did -------------------------------------------------------------------------

def _statuses(shown: list[dict]) -> list[dict]:
    """The share of the shown jobs now in each status. Time in a status is not kept."""
    out = []
    for status in jobs.WORDS:
        count = sum(j["status"] == status for j in shown)
        if count:
            out.append({"status": status, "share": _percent(count, len(shown)), "entered": None,
                        "total_min": None, "median_min": None})
    return out


TITLE_MAX = 80
_PREAMBLE = re.compile(r"^names since the estate rename", re.IGNORECASE)
_JOB_LABEL = re.compile(r"^\s*job\s*#?\d+\s*[:.)-]\s*", re.IGNORECASE)


def _brief_title(brief: str | None) -> str | None:
    """The first sentence of a brief's first real line, at most TITLE_MAX characters.

    Briefs open with a standing "Names since the Estate rename" note, which names nothing, so
    paragraphs that start that way are skipped, and so is a leading "Job 12:" label."""
    for line in (brief or "").splitlines():
        line = _JOB_LABEL.sub("", " ".join(line.split()))
        if not line or _PREAMBLE.match(line):
            continue
        line = re.split(r"(?<=[.!?])\s", line, maxsplit=1)[0].rstrip(".")
        return line if len(line) <= TITLE_MAX else line[:TITLE_MAX - 3].rstrip() + "..."
    return None


def _title(job: dict, cards: list[dict] | None) -> str | None:
    """A job's name: its merge card's PR title, else the title it was made
    with (decision 0218), else the first line of its brief, else None."""
    for card in reversed(cards or []):
        if card["id"] == job.get("card") or (not job.get("card") and (
                card["args"].get("job") == job["id"]
                or (job.get("pr") is not None and str(card["args"].get("pr")) == str(job["pr"])))):
            text = " ".join(str(card["args"].get("title") or "").split())
            if text:
                return text if len(text) <= TITLE_MAX else text[:TITLE_MAX - 3].rstrip() + "..."
    return job.get("title") or _brief_title(job.get("brief"))


def _did(mine: list[dict], now: datetime, cards: list[dict] | None = None) -> dict:
    since = now - timedelta(days=DAYS)
    shown = [j for j in mine if _recent(_parse(j.get("updated_at")), since, now)]
    lanes = [{"job": j["id"], "label": f"J{j['id']}", "status": j["status"],
              "title": _title(j, cards),
              "start": _iso(_parse(j.get("started_at")) or _parse(j.get("created_at"))),
              "end": _iso(_parse(j.get("ended_at"))), "by": j.get("model") or None}
             for j in reversed(shown)]
    latest = sorted(shown, key=lambda j: (_parse(j.get("updated_at")), j["id"]), reverse=True)[:RECENT]
    moves = [{"at": _iso(_parse(j.get("updated_at"))), "job": j["id"], "move": _label(j["status"]),
              "why": j.get("reason") or None} for j in latest]
    return {"from": _iso(since), "to": _iso(now), "lanes": lanes, "moves": moves,
            "statuses": _statuses(shown)}


# ---- how it works ------------------------------------------------------------------------

def _rungs(model: str, step_ups: int) -> list[str]:
    """The models one slice was tried on, lowest first: it climbed `step_ups` rungs to `model`."""
    if not model:
        return []
    if model not in tree.LADDER:
        return [model]
    top = tree.LADDER.index(model)
    return [tree.NAMES.get(m, m) for m in tree.LADDER[max(0, top - step_ups):top + 1]]


def _slice_used(home: Path, s: dict) -> int | None:
    """A slice's tokens: its own columns, else what the ledger holds for its builder."""
    own = _tokens(s)
    if own is not None or not (s.get("started_at") and s.get("ended_at")):
        return own
    found = job_spend.slice_tokens(home, s["name"], s["started_at"], s["ended_at"])
    return job_spend.used(found) if found else None


def _slice(home: Path, s: dict) -> dict:
    step_ups = int(s.get("step_ups") or 0)
    return {"name": s["name"], "files": _json_list(s.get("files")), "done": s.get("done") or None,
            "test": s.get("test") or None, "model": s.get("model") or None,
            "rungs": _rungs(s.get("model") or "", step_ups), "steps": int(s.get("steps") or 0),
            "minutes": s.get("minutes"), "step_ups": step_ups, "verdict": s.get("verdict") or None,
            "reason": s.get("reason") or None, "tokens": _slice_used(home, s),
            "started_at": _iso(_parse(s.get("started_at"))), "ended_at": _iso(_parse(s.get("ended_at")))}


def _job(job: dict) -> dict:
    return {"id": job["id"], "title": job.get("title") or None, "brief": job["brief"],
            "status": job["status"], "label": _label(job["status"]),
            "model": job.get("model") or None, "steps": job.get("steps"), "attempts": job.get("attempts"),
            "reopens": job.get("reopens"), "pr": job.get("pr"), "reason": job.get("reason") or None,
            "tokens": _tokens(job), "created_at": _iso(_parse(job.get("created_at"))),
            "started_at": _iso(_parse(job.get("started_at"))), "ended_at": _iso(_parse(job.get("ended_at")))}


def _recipe(job: dict, recipes: list[dict] | None) -> dict | None:
    for r in recipes or []:
        if r["id"] == job.get("recipe_id"):
            return {"name": r["name"], "status": r["status"], "stale": r["stale"] or None,
                    "followed": job.get("followed") or None}
    return None


def _card(job: dict, cards: list[dict] | None) -> dict | None:
    """The job's merge card: the one it names, else the newest for its job id or PR."""
    for card in reversed(cards or []):
        named = card["id"] == job.get("card")
        if not job.get("card"):
            named = card["args"].get("job") == job["id"] or (
                job.get("pr") is not None and str(card["args"].get("pr")) == str(job["pr"]))
        if named:
            return {"status": card["status"], "at": _iso(card["at"]), "pr": card["args"].get("pr")}
    return None


def _review(pr, reviews: list[dict] | None) -> dict | None:
    if pr is None:
        return None
    for r in reversed(reviews or []):
        if r["subject"] == f"PR {pr}":
            return {"verdict": r["verdict"], "reason": r["reason"], "at": _iso(r["at"])}
    return None


def _ship(job: dict, card: dict | None, review: dict | None) -> list[dict]:
    """The way to live, step by step. `state` and `at` are None where nothing records them."""
    live = job["status"] == jobs.LIVE
    restart = _iso(_parse(job.get("restart_at")))
    return [
        {"step": "Pull request", "state": f"PR {job['pr']}" if job.get("pr") is not None else None, "at": None},
        {"step": "Review", "state": review["verdict"] if review else None,
         "at": review["at"] if review else None},
        {"step": "Your ship", "state": card["status"] if card else None, "at": card["at"] if card else None},
        {"step": "Merge", "state": "merged" if job.get("merge_commit") else None, "at": None},
        {"step": "Restart", "state": "restarted" if restart else None, "at": restart},
        {"step": "Smoke check", "state": None, "at": None},
        {"step": "Live", "state": "live" if live else None,
         "at": _iso(_parse(job.get("ended_at"))) if live else None},
    ]


def _spend(home: Path, job: dict, mine: list[dict], usage: list[dict] | None) -> list[dict]:
    """The job's ledger tokens by stage and model: Fox's turns for it, and its builders' rows."""
    if usage is None:
        return []
    turns = {e.get("turn_id") for e in _trace(home) or []
             if e.get("type") == "turn_start" and e.get("job") == job["id"]} - {None, ""}
    windows = []
    for s in mine:
        start, end = _parse(s.get("started_at")), _parse(s.get("ended_at"))
        if start and end:
            windows.append(({f"writer:{s['name']}", f"writer:{s['name']}-review"}, start, end))
    found: dict[tuple, list[dict]] = {}
    for r in usage:
        built = any(r.get("subagent") in names and start <= r["at"] <= end for names, start, end in windows)
        if built or r.get("turn_id") in turns:
            found.setdefault((_stage(r), str(r.get("model") or "")), []).append(r)
    return [{"stage": stage, "model": model, "tokens": _used(rows), "dollars": _dollars(rows)}
            for (stage, model), rows in sorted(found.items(), key=lambda kv: (STAGES.index(kv[0][0]), kv[0][1]))]


def _works(home: Path, job: dict, slices, usage, cards, reviews, recipes) -> dict:
    mine = [s for s in slices if s["job_id"] == job["id"]]
    card = _card(job, cards)
    review = _review(job.get("pr"), reviews)
    return {"job": _job(job), "slices": [_slice(home, s) for s in mine], "recipe": _recipe(job, recipes),
            "review": review, "card": card, "ship": _ship(job, card, review),
            "spend": _spend(home, job, mine, usage)}


# ---- machinery over time -----------------------------------------------------------------

def _stages(usage, trace, since: datetime, now: datetime) -> list[dict]:
    """Each stage's tokens from the ledger, its model calls and failed tool calls from the trace."""
    spent = [r for r in usage or [] if _recent(r["at"], since, now)]
    events = [e for e in trace or [] if _recent(_parse(e.get("ts")), since, now)]
    out = []
    for stage in STAGES:
        traced = trace is not None and stage in ("plan", "build", "review")
        mine = [e for e in events if _event_stage(e) == stage]
        out.append({
            "stage": stage,
            "tokens": None if usage is None else _used([r for r in spent if _stage(r) == stage]),
            "calls": sum(e.get("type") == "llm" for e in mine) if traced else None,
            "failures": sum(e.get("type") == "tool" and e.get("ok") is False for e in mine) if traced else None,
        })
    return out


def _models(usage, since: datetime, now: datetime) -> list[dict]:
    found: dict[str, list[dict]] = {}
    for r in usage or []:
        if _recent(r["at"], since, now):
            found.setdefault(str(r.get("model") or ""), []).append(r)
    out = [{"model": model, "tokens": _used(rows),
            "cached": sum(int(r.get("cached") or 0) for r in rows), "dollars": _dollars(rows)}
           for model, rows in found.items()]
    return sorted(out, key=lambda m: (-m["tokens"], m["model"]))


def _over_time(slices, usage, trace, now: datetime) -> dict:
    since = now - timedelta(days=DAYS)
    shown = [s for s in slices if _recent(_slice_at(s), since, now)]
    rungs = []
    for model in tree.LADDER:
        mine = [s for s in shown if s.get("model") == model]
        rungs.append({"model": tree.NAMES.get(model, model), "slices": len(mine),
                      "merged": sum(s.get("verdict") == tree.MERGED for s in mine),
                      "back": sum(s.get("verdict") == tree.BACK for s in mine)})
    return {"days": DAYS, "stages": _stages(usage, trace, since, now),
            "models": _models(usage, since, now), "rungs": rungs}


# ---- what it learned, handoffs and rules -------------------------------------------------

def _learned(recipes, audits) -> dict:
    return {"recipes": [{"name": r["name"], "status": r["status"], "stale": r["stale"] or None}
                        for r in recipes or []],
            "audits": [{"name": n, "day": (m.group(0) if (m := DATE.search(n)) else None)}
                       for n in audits or []]}


def _handoffs(mine, cards, reviews, now: datetime) -> dict:
    since = now - timedelta(days=DAYS)
    numbers = {f"PR {j['pr']}" for j in mine if j.get("pr") is not None}
    ids = {j["id"] for j in mine}
    carded = None if cards is None else sum(
        _recent(c["at"], since, now) and any(c["args"].get("job") == i for i in ids) for c in cards)
    reviewed = None if reviews is None else sum(
        _recent(r["at"], since, now) and r["subject"] in numbers for r in reviews)
    new = sum(_recent(_parse(j.get("created_at")), since, now) for j in mine)
    sent_back = None                 # only a lifetime reopen count is kept, not when (ALWAYS_GAPS)
    return {"days": DAYS, "flows": [
        {"key": "jobs", "label": "Jobs taken on", "from": "Mr Nair", "to": "Fox", "count": new},
        {"key": "cards", "label": "Merge cards raised", "from": "Fox", "to": "Mr Nair", "count": carded},
        {"key": "reviews", "label": "Reviews of his PRs", "from": "Gordon", "to": "Fox", "count": reviewed},
        {"key": "sent_back", "label": "Jobs sent back", "from": "Gordon", "to": "Fox", "count": sent_back},
        {"key": "donna", "label": "Requests from Fox", "from": "Fox", "to": "Donna", "count": None},
    ]}


def _rules() -> dict:
    return {"rules": [
        {"label": "Job statuses", "value": ", ".join(jobs.WORDS.values())},
        {"label": "Model ladder", "value": ", ".join(tree.NAMES[m] for m in tree.LADDER)},
        {"label": "Slice sizes",
         "value": ", ".join(f"{size}: {tree.NAMES[m]}" for size, m in tree.SIZES.items())},
        {"label": "Slice reviewer", "value": tree.NAMES[tree.REVIEW_MODEL]},
        {"label": "Builders at once", "value": str(pool.WORKERS)},
    ]}


# ---- the page ----------------------------------------------------------------------------

def _empty(gap: str) -> dict:
    return {"sections": dict.fromkeys(SECTION_KEYS), "picker": {"unit": "job", "options": [], "picked": None},
            "gaps": [gap, *ALWAYS_GAPS]}


# A source that is missing, and the line that says what it leaves out.
SOURCE_GAPS = (
    ("slices", "Vitals: slices are not recorded, the job board has no slices table"),
    ("usage", "Vitals: Fox's tokens are not recorded, there is no usage ledger"),
    ("trace", "Machinery over time: Fox's calls and failures are not recorded, there is no trace"),
    ("cards", "How it works: merge cards are not recorded, there is no approvals.db"),
    ("reviews", "How it works: reviews are not recorded, there is no Gordon store"),
    ("recipes", "What it learned: recipes are not recorded, there is no self-memory"),
    ("audits", "What it learned: no audit report is recorded"),
)


def sections(home: Path | str, now: datetime | None = None, pick: str = "") -> dict:
    """Fox's seven sections, the picker and the gaps (decision 0154). Read only."""
    home = Path(home)
    now = now or datetime.now(UTC)
    mine = _jobs(home)
    if mine is None:
        return _empty(NO_STORE)
    if not mine:
        return _empty(NO_JOB)
    table = _slices(home, mine)
    slices = table or []
    found = {"slices": table, "usage": _usage(home), "trace": _trace(home), "cards": _cards(home),
             "reviews": _reviews(home), "recipes": _recipes(home), "audits": _audits(home)}
    usage, cards, reviews, recipes = (found[k] for k in ("usage", "cards", "reviews", "recipes"))
    options = list(reversed(mine))[:PICKS]
    chosen = next((j for j in options if str(j["id"]) == pick), options[0])
    out = {
        "vitals": _vitals(mine, table, usage, recipes, now),
        "did": _did(mine, now, cards),
        "works": _works(home, chosen, slices, usage, cards, reviews, recipes),
        "over_time": _over_time(slices, usage, found["trace"], now),
        "learned": _learned(recipes, found["audits"]),
        "handoffs": _handoffs(mine, cards, reviews, now),
        "rules": _rules(),
    }
    picker = {"unit": "job",
              "options": [{"id": str(j["id"]), "label": f"Job {j['id']}, {_label(j['status']).lower()}"}
                          for j in options],
              "picked": str(chosen["id"])}
    gaps = [*ALWAYS_GAPS, *(line for key, line in SOURCE_GAPS if found[key] is None)]
    return {"sections": out, "picker": picker, "gaps": gaps}
