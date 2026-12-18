"""The Memory page's data: the stores, their entries and the picked entry (decision 0092).

The Estate's Memory tab lists Alfred's strongroom and Fox's reference room
store by store, the entries of the picked store, and the picked entry with its source.
Everything on it is read here, from what the house already keeps, and nothing
here writes:

    stores      each store's size, as the Graph page counts it (wiring._stores),
                and the facts set aside (state.db, pending_facts)
    kept        facts learnt on each of the last 14 local days (state.db)
    unused_30d  memory_health's number, or None when the columns it needs are
                not there
    events      the episodes on record, with the first and the last
    entries     the picked store's entries that match `q`, newest first
    entry       the picked entry with its original words, date and source
    sorting     the newest consolidation in today's trace
    sources     open facts by where they were said
    used_week   open facts used in the past 7 days
    needs       waiting facts and candidate lessons, for the owner's word

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. A database from before
a migration gives None for what it lacks, never a zero that reads as a real
count. Every database is opened read-only (command._ro), so reading this page
cannot create or change a file.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.memory.procedural.loader import SkillLoader
from estate.ops import command, memory_health, wiring
from estate.ops import observability as obs
from estate.runtime.selfmem import LESSON_MOVES, REPO

LABELS = {"who": "Who you are", "facts": "Facts", "events": "Events", "skills": "Skills",
          "lessons": "Lessons", "recipes": "Recipes", "decisions": "Decisions",
          "journal": "Journal", "aside": "Set aside"}
ALFRED_STORES = ("who", "facts", "events", "skills")
FOX_STORES = ("lessons", "recipes", "decisions", "journal")
STORES = (*ALFRED_STORES, *FOX_STORES, "aside")
DEFAULT_STORE = "facts"
ROWS_MAX = 200
TEXT_MAX = 4000
KEPT_DAYS = 14
WEEK_DAYS = 7
USED_MAX = 6
NOT_RECORDED = "not recorded"
OWNER_WORDS = "owner_words"
# The facts columns memory_health's unused_30d reads; without one, it is unknown.
UNUSED_NEEDS = frozenset({"valid_to", "last_used", "learnt_at", "created_at"})
# Rows are read newest first, so entries with the same time list newest first.
NEWEST = "ORDER BY id DESC"
CHOSEN = re.compile(r"^## Chosen[ \t]*$", re.MULTILINE)


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _table(path: Path, table: str, where: str = "", args: tuple = ()) -> list[dict] | None:
    """Every row of `table` as a dict, from a file opened read-only; None when
    the file or table is missing. SELECT * so a missing column is a missing
    key, which the callers read as unknown."""
    conn = command._ro(path)
    if conn is None:
        return None
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table} {where}", args).fetchall()]
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _columns(path: Path, table: str) -> set[str]:
    """The columns of `table`; empty when the file or table is missing."""
    rows = command._rows(path, f"PRAGMA table_info({table})")
    return {r[1] for r in rows or []}


def _blank(value):
    """A stored '' is a value never recorded: None."""
    return None if value == "" else value


def _stamp(value) -> float:
    """A stored time as seconds, for sorting; unreadable times sort last."""
    try:
        when = command._local(value)
    except (TypeError, ValueError):
        when = None
    return when.timestamp() if when else float("-inf")


def _learnt(fact: dict):
    return fact.get("learnt_at") or fact.get("created_at")


def _open(facts: list[dict]) -> list[dict]:
    """Open facts; every fact on a database older than the closing column."""
    return [f for f in facts if f.get("valid_to") is None]


def _jobs(value) -> list[int]:
    try:
        found = json.loads(value)
    except (TypeError, ValueError):
        return []
    return [int(j) for j in found if isinstance(j, int)] if isinstance(found, list) else []


def _row(store: str, key, title, text, when=None, uses=None, last_used=None) -> dict:
    return {"id": f"{store}:{key}", "title": title, "text": text,
            "uses": uses, "last_used": last_used, "when": when}


# ---------------------------------------------------------------------------
# Each store's entries, as (row, the raw record behind it)
# ---------------------------------------------------------------------------

def _facts_rows(facts: list[dict] | None) -> list[tuple[dict, dict]] | None:
    if facts is None:
        return None
    return [(_row("facts", f["id"], f.get("subject"), f.get("content"), _learnt(f),
                  f.get("used"), f.get("last_used")), f) for f in _open(facts)]


def _events_rows(state: Path) -> list[tuple[dict, dict]] | None:
    found = _table(state, "episodes", NEWEST)
    if found is None:
        return None
    return [(_row("events", e["id"],
                  f"{str(e.get('happened_at') or '')[:10]} {e.get('channel') or ''}".strip(),
                  e.get("summary"), e.get("happened_at")), e) for e in found]


def _skills_rows(home: Path) -> list[tuple[dict, dict]] | None:
    folder = home / "skills"
    if not folder.is_dir():
        return None
    return [(_row("skills", s.name, s.name, s.description), {}) for s in SkillLoader([folder]).skills]


def _who_rows(home: Path) -> list[tuple[dict, dict]] | None:
    path = home / wiring.PROFILE
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")[:TEXT_MAX]
    return [(_row("who", "profile", LABELS["who"], text), {})]


def _lessons_rows(own: Path) -> list[tuple[dict, dict]] | None:
    found = _table(own, "lessons", NEWEST)
    if found is None:
        return None
    return [(_row("lessons", r["id"], r.get("status"), r.get("text"), r.get("created_at")), r)
            for r in found]


def _recipes_rows(own: Path) -> list[tuple[dict, dict]] | None:
    found = _table(own, "skills", "WHERE status != '' " + NEWEST)
    if found is None:
        return None
    return [(_row("recipes", r["id"], r.get("name"), r.get("when_to_use"), r.get("created_at")), r)
            for r in found]


def _chosen(text: str) -> str:
    """The first paragraph under '## Chosen', or ''."""
    found = CHOSEN.search(text)
    if not found:
        return ""
    paragraph = text[found.end():].strip().split("\n\n", 1)[0]
    return "" if paragraph.startswith("#") else paragraph[:TEXT_MAX]


def _decision(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
    return _row("decisions", path.stem, title, _chosen(text))


def _decisions_rows(repo: Path) -> list[tuple[dict, dict]] | None:
    folder = repo / "docs" / "decisions"
    if not folder.is_dir():
        return None
    paths = sorted((p for p in folder.glob("[0-9]*.md") if p.is_file()), reverse=True)
    return [(_decision(p), {}) for p in paths]


def _journal_rows(repo: Path) -> list[tuple[dict, dict]] | None:
    folder = repo / "docs" / "journal"
    if not folder.is_dir():
        return None
    out = []
    for path in sorted((p for p in folder.glob("*.json") if p.is_file()), reverse=True):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue   # an entry that cannot be read is left out, not guessed
        if isinstance(entry, dict):
            out.append((_row("journal", path.stem, entry.get("asked"), entry.get("changed"),
                             entry.get("date")), {}))
    return out


def _aside_rows(waiting: list[dict] | None) -> list[tuple[dict, dict]] | None:
    if waiting is None:
        return None
    return [(_row("aside", p["id"], p.get("subject"), p.get("content"), p.get("created_at")), p)
            for p in waiting]


class _Home:
    """The home's stores, each read at most once for one answer."""

    def __init__(self, home: Path, repo: Path) -> None:
        self.home, self.repo = home, repo
        self.state, self.own = home / "state.db", home / "self" / "self.db"
        self.facts = command._safe(lambda: _table(self.state, "facts", NEWEST))
        self.waiting = command._safe(
            lambda: _table(self.state, "pending_facts", "WHERE status = 'waiting' " + NEWEST))
        self._read: dict[str, list | None] = {}

    def rows(self, store: str) -> list[tuple[dict, dict]] | None:
        if store not in self._read:
            readers = {"facts": lambda: _facts_rows(self.facts),
                       "events": lambda: _events_rows(self.state),
                       "skills": lambda: _skills_rows(self.home),
                       "who": lambda: _who_rows(self.home),
                       "lessons": lambda: _lessons_rows(self.own),
                       "recipes": lambda: _recipes_rows(self.own),
                       "decisions": lambda: _decisions_rows(self.repo),
                       "journal": lambda: _journal_rows(self.repo),
                       "aside": lambda: _aside_rows(self.waiting)}
            self._read[store] = command._safe(readers[store])
        return self._read[store]


# ---------------------------------------------------------------------------
# The panels
# ---------------------------------------------------------------------------

def _stores(home: Path, repo: Path, state: Path) -> dict:
    """Each store with its size, the Graph page's own counts (wiring._stores),
    so the two pages cannot disagree."""
    sizes = command._safe(lambda: wiring._stores(home, repo), {"alfred": {}, "fox": {}})
    aside = command._safe(lambda: command._count(
        state, "SELECT COUNT(*) FROM pending_facts WHERE status = 'waiting'"))
    return {"alfred": [{"key": k, "label": LABELS[k], "count": sizes["alfred"].get(k)}
                       for k in ALFRED_STORES],
            "fox": [{"key": k, "label": LABELS[k], "count": sizes["fox"].get(k)} for k in FOX_STORES],
            "aside": {"key": "aside", "label": LABELS["aside"], "count": aside}}


def _kept(facts: list[dict] | None, now: datetime) -> list[dict] | None:
    """Facts, open or closed, learnt on each of the last KEPT_DAYS local days."""
    if facts is None:
        return None
    if facts and all(_learnt(f) is None for f in facts):
        return None   # a table with no dates: unknown, not fourteen zeros
    today = now.astimezone().date()
    days = [today - timedelta(days=n) for n in range(KEPT_DAYS - 1, -1, -1)]
    counts = Counter(when.date() for f in facts if (when := command._local(_learnt(f))))
    return [{"day": d.isoformat(), "facts": counts.get(d, 0)} for d in days]


def _unused(home: Path, state: Path, now: datetime) -> int | None:
    """memory_health's number; None when state.db, its facts table or a column
    the number needs is missing, since memory_health reads that as zero."""
    if not state.is_file() or not UNUSED_NEEDS <= _columns(state, "facts"):
        return None
    return memory_health.memory_health(home, now)["unused_30d"]


def _events(state: Path) -> dict | None:
    rows = command._rows(state, "SELECT COUNT(*), MIN(happened_at), MAX(happened_at) FROM episodes")
    if not rows:
        return None
    count, first, last = rows[0]
    return {"count": int(count), "first": first, "last": last}


def _entries(rows: list[tuple[dict, dict]] | None, q: str) -> dict | None:
    """The rows that match `q` anywhere in their title or text, newest first."""
    if rows is None:
        return None
    needle = q.strip().lower()
    found = [r for r, _ in rows
             if not needle or needle in f"{r['title'] or ''}\n{r['text'] or ''}".lower()]
    found = sorted(found, key=lambda r: _stamp(r["when"]), reverse=True)
    return {"total": len(found), "rows": found[:ROWS_MAX]}


def _history(facts: list[dict], fact_id: int) -> list[dict]:
    """The versions a fact replaced, newest first (SqliteFactStore.history,
    read from the rows already read)."""
    out, current = [], fact_id
    for _ in range(50):
        before = [f for f in facts if f.get("superseded_by") == current]
        if not before:
            break
        old = max(before, key=lambda f: f["id"])
        out.append({"text": old.get("content"), "from": old.get("valid_from") or old.get("created_at"),
                    "to": old.get("valid_to")})
        current = old["id"]
    return out


def _lesson_can(status) -> list[str]:
    moves = LESSON_MOVES.get(status, ())
    return [verb for verb, move in (("confirm", "confirmed"), ("retire", "retired")) if move in moves]


def _detail(store: str, row: dict, raw: dict, facts: list[dict] | None) -> dict:
    """The picked entry with its original words, date and source; a field the
    store does not keep is None."""
    out = {"id": row["id"], "store": store, "title": row["title"], "text": row["text"],
           "quote": None, "said_at": None, "said_where": None, "said_by": None,
           "source": None, "learnt": None, "uses": row["uses"], "last_used": row["last_used"],
           "sure": None, "history": [], "jobs": [], "can": []}
    if store in ("facts", "aside"):
        out.update({k: _blank(raw.get(k)) for k in ("quote", "said_at", "said_where", "said_by")})
    if store == "facts":
        confirmed = raw.get("confirmed")
        out.update({"source": _blank(raw.get("source")), "learnt": _learnt(raw),
                    "sure": None if "confirmed" not in raw else {"confirmed": bool(confirmed)},
                    "history": _history(facts or [], raw["id"]), "can": ["edit", "forget"]})
    elif store == "aside":
        out.update({"source": _blank(raw.get("reason")), "learnt": raw.get("created_at"),
                    "can": ["keep", "reject"]})
    elif store == "lessons":
        source = _blank(raw.get("source"))
        out.update({"quote": _blank(raw.get("evidence")), "said_at": raw.get("created_at"),
                    "said_where": source, "said_by": "owner" if source == OWNER_WORDS else None,
                    "source": source, "learnt": raw.get("created_at"),
                    "sure": {"confidence": raw.get("confidence"), "status": raw.get("status")},
                    "jobs": _jobs(raw.get("jobs")), "can": _lesson_can(raw.get("status"))})
    elif store == "recipes":
        out.update({"quote": _blank(raw.get("evidence")), "learnt": raw.get("created_at"),
                    "jobs": _jobs(raw.get("jobs"))})
    return out


def _entry(house: _Home, store: str, entries: dict | None, entry: str | None) -> dict | None:
    """The entry `entry` names when it exists, in any store; else the first
    listed row; else None."""
    if entry and ":" in entry:
        named = entry.split(":", 1)[0]
        if named in STORES:
            for row, raw in house.rows(named) or []:
                if row["id"] == entry:
                    return _detail(named, row, raw, house.facts)
    if not entries or not entries["rows"]:
        return None
    first = entries["rows"][0]["id"]
    for row, raw in house.rows(store) or []:
        if row["id"] == first:
            return _detail(store, row, raw, house.facts)
    return None


def _sorting(today: list[dict] | None, state: Path) -> dict | None:
    """The newest consolidation in today's trace; None when none ran today."""
    runs = [ev for ev in today or [] if ev.get("type") == "consolidation"]
    if not runs:
        return None
    event = max(runs, key=lambda ev: _stamp(ev.get("ts")))
    proposed = event.get("proposed") if isinstance(event.get("proposed"), list) else None
    if proposed is not None:
        kept = sum(1 for p in proposed if p.get("verdict") == "kept")
        dropped = Counter(p.get("filter") or p.get("verdict") or "unknown"
                          for p in proposed if p.get("verdict") != "kept")
    else:
        kept, dropped = event.get("new_facts"), Counter()
    return {"ts": event.get("ts"), "exchanges": event.get("exchanges"),
            "proposed": len(proposed) if proposed is not None else None,
            "kept": kept,
            "dropped": [{"filter": name, "n": n}
                        for name, n in sorted(dropped.items(), key=lambda kv: (-kv[1], str(kv[0])))],
            "waiting_rows": command._safe(lambda: command._count(
                state, "SELECT COUNT(*) FROM chat_log WHERE consolidated = 0"))}


def _sources(facts: list[dict] | None) -> list[dict] | None:
    """Open facts by where they were said, most first."""
    if facts is None:
        return None
    counts = Counter(f.get("said_where") or NOT_RECORDED for f in _open(facts))
    return [{"where": where, "facts": n}
            for where, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def _used_week(facts: list[dict] | None, state: Path, now: datetime) -> list[dict] | None:
    """Open facts last used in the past WEEK_DAYS days, with their all-time
    count; None on a facts table that keeps no use count or use date."""
    if facts is None or not {"used", "last_used"} <= _columns(state, "facts"):
        return None
    since = (now - timedelta(days=WEEK_DAYS)).timestamp()
    found = [f for f in _open(facts) if (f.get("used") or 0) > 0 and _stamp(f.get("last_used")) >= since]
    found.sort(key=lambda f: (f["used"], _stamp(f["last_used"])), reverse=True)
    return [{"id": f"facts:{f['id']}", "title": f.get("subject"), "text": f.get("content"),
             "uses": f["used"], "last_used": f["last_used"]} for f in found[:USED_MAX]]


def _needs(house: _Home) -> list[dict] | None:
    """Waiting facts, then candidate lessons, oldest first in each."""
    lessons = command._safe(lambda: _table(house.own, "lessons", "WHERE status = 'candidate'"))
    if house.waiting is None and lessons is None:
        return None
    contents = {f["id"]: f.get("content") for f in house.facts or []}
    facts = sorted(house.waiting or [], key=lambda p: (_stamp(p.get("created_at")), p["id"]))
    out = [{"id": f"aside:{p['id']}", "kind": "fact", "title": p.get("subject"), "text": p.get("content"),
            "reason": _blank(p.get("reason")), "replaces": contents.get(p.get("contradicts")),
            "when": p.get("created_at")} for p in facts]
    for lesson in sorted(lessons or [], key=lambda r: (_stamp(r.get("created_at")), r["id"])):
        out.append({"id": f"lessons:{lesson['id']}", "kind": "lesson", "title": "Lesson",
                    "text": lesson.get("text"), "reason": _blank(lesson.get("evidence")),
                    "replaces": None, "when": lesson.get("created_at")})
    return out


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def payload(home: Path, *, store: str | None = None, q: str = "", entry: str | None = None,
            now: datetime | None = None, repo: Path | None = None) -> dict:
    """GET /api/memorybook: everything the Memory page draws. `store` is the
    store listed (an unknown one reads as facts), `q` the search over it,
    `entry` the picked entry and `repo` where decisions and the journal live."""
    home, repo = Path(home), Path(repo or REPO)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    store = store if store in STORES else DEFAULT_STORE
    q = q or ""
    house = _Home(home, repo)
    read = safe(lambda: obs.read_events(home))
    today = (safe(lambda: [ev for ev in read[0] if command._today(ev.get("ts"), now)])
             if read and read[2] else None)
    entries = safe(lambda: _entries(house.rows(store), q))
    return {
        "now": now.isoformat(timespec="seconds"),
        "stores": _stores(home, repo, house.state),
        "kept": safe(lambda: _kept(house.facts, now)),
        "unused_30d": safe(lambda: _unused(home, house.state, now)),
        "events": safe(lambda: _events(house.state)),
        "store": store,
        "q": q,
        "entries": entries,
        "entry": safe(lambda: _entry(house, store, entries, entry)),
        "sorting": safe(lambda: _sorting(today, house.state)),
        "sources": safe(lambda: _sources(house.facts)),
        "used_week": safe(lambda: _used_week(house.facts, house.state, now)),
        "needs": safe(lambda: _needs(house)),
    }
