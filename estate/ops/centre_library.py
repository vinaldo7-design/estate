"""The Library's command centre: Donna's workbench, read from her store (decision 0205).

`build(home, query)` adds to the shell's frame (estate/ops/centre.py) the line
under her name and the four tabs of the workbench beside her chat:

    brief      this morning's brief, best first, each item with its sources,
               the quote she kept, and Gordon's sourcing verdict on it
    requests   every request filed with her, with its status and who asked
    shelf      what she read and kept off the brief, newest first
    patterns   topics that keep coming back, split into patterns (three weeks
               running from two sites or more) and ones she is watching

`?item=<id>` opens one brief item in full. Everything is read from
`oracle/oracle.db` and `gordon/gordon.db` opened read-only; nothing here
creates a file. A value the store does not hold is None and the page draws
"not recorded". The brief and the requests come from her phone page's data
(`oracle.page.data`), so the two pages can never disagree.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from estate.ops.indepth_precinct import read_only
from estate.runtime.gordon import store as gordon_store
from estate.runtime.oracle import page, patterns, store

SHELF = 40                  # shelf rows listed
WATCH_WEEKS = 8             # weeks the pattern chart covers
TABS = (("brief", "Brief"), ("requests", "Requests"), ("shelf", "Shelf"), ("patterns", "Patterns"))


def _db(home: Path) -> sqlite3.Connection | None:
    return read_only(store.folder(home) / store.DB)


def _rows(conn: sqlite3.Connection | None, sql: str, args: tuple = ()) -> list[dict] | None:
    if conn is None:
        return None
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    except sqlite3.Error:     # an older store without the column: not recorded
        return None


def _sourcing(home: Path) -> dict[int, dict]:
    """Gordon's newest sourcing verdict per brief item id, read-only."""
    conn = read_only(gordon_store.folder(home) / gordon_store.DB)
    if conn is None:
        return {}
    with closing(conn):
        rows = _rows(conn, 'SELECT subject, item, verdict, created_at FROM verdicts '
                           'WHERE "check" = ? ORDER BY id', ("citation",)) or []
    out = {}
    for r in rows:
        head, _, n = r["subject"].rpartition(" ")
        if head == "brief item" and n.isdigit():
            out[int(n)] = {"verdict": r["verdict"], "word": r["item"].replace("_", " "), "at": r["created_at"]}
    return out


def _sources(conn, item_ids: list[int]) -> dict[int, list[dict]]:
    """Each brief item's sources: its finding's link, type, quote and date, then any other links filed."""
    if not item_ids:
        return {}
    marks = ",".join("?" * len(item_ids))
    rows = _rows(conn, f"SELECT b.id, b.sources, f.source_url, f.source_type, f.quote, f.published "
                       f"FROM brief_items b LEFT JOIN findings f ON f.id = b.finding_id WHERE b.id IN ({marks})",
                 tuple(item_ids)) or []
    out: dict[int, list[dict]] = {}
    for r in rows:
        first = ({"url": r["source_url"], "type": r["source_type"] or None, "quote": r["quote"] or None,
                  "published": r["published"] or None} if r["source_url"] else None)
        try:
            links = [u for u in json.loads(r["sources"] or "[]") if isinstance(u, str)]
        except ValueError:
            links = []
        out[r["id"]] = ([first] if first else []) + [
            {"url": u, "type": None, "quote": None, "published": None}
            for u in links if not first or u != first["url"]]
    return out


def _brief(home: Path, conn, d: dict, pick: int | None) -> dict | None:
    if not d.get("filed"):
        return None
    run = d.get("run") or {}
    verdicts = _sourcing(home)
    sources = _sources(conn, [i["item"] for i in d.get("brief", [])])
    items = [{**i, "sources": sources.get(i["item"], []), "sourcing": verdicts.get(i["item"])}
             for i in d.get("brief", [])]
    opened = next((i["item"] for i in items if i["item"] == pick), None)
    return {"day": d.get("day") or None, "filed": run.get("ended"), "status": run.get("status"),
            "read": run.get("read"), "kept": run.get("kept"), "tokens": run.get("tokens"),
            "budget": run.get("budget"), "items": items, "opened": opened}


def _requests(conn) -> dict | None:
    rows = _rows(conn, "SELECT id, asker, question, kind, status, clarify, reason, result_ref, created_at, "
                       "updated_at FROM requests WHERE status != 'cancelled' ORDER BY id DESC LIMIT 60")
    if rows is None:
        return None
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    # a refusal shows its reason, never his words (wall 5): the question is withheld
    out = [{"id": r["id"], "asker": {"vinay": "You"}.get(r["asker"], r["asker"].capitalize()),
            "question": None if r["status"] == "refused" else r["question"],
            "kind": r["kind"], "status": r["status"].replace("_", " "),
            "clarify": r["clarify"] or None, "reason": r["reason"] or None,
            "report": bool(r["result_ref"]), "at": r["updated_at"]} for r in rows]
    return {"counts": counts, "list": out}


def _shelf(conn) -> dict | None:
    total = _rows(conn, "SELECT COUNT(*) AS n FROM findings WHERE place = 'shelf'")
    if not total:
        return None
    rows = _rows(conn, "SELECT id, desk, claim, source_url, source_type, published, created_at FROM findings "
                       "WHERE place = 'shelf' ORDER BY id DESC LIMIT ?", (SHELF,)) or []
    return {"total": total[0]["n"],
            "list": [{**r, "title": page.TITLES.get(r["desk"], r["desk"]), "published": r["published"] or None}
                     for r in rows]}


def _week(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def _patterns(conn, today: date) -> dict | None:
    rows = _rows(conn, "SELECT topic, key, created_at FROM findings WHERE topic != ''")
    if rows is None:
        return None
    weeks = [_week(today - timedelta(weeks=n)) for n in reversed(range(WATCH_WEEKS))]
    topics: dict[str, dict] = {}
    for r in rows:
        try:
            at = datetime.fromisoformat(r["created_at"]).date()
        except (TypeError, ValueError):
            continue
        t = topics.setdefault(r["topic"], {"weeks": set(), "sites": set(), "mentions": 0, "per": {}})
        t["weeks"].add(_week(at))
        t["sites"].add(r["key"].split("/")[0])
        t["mentions"] += 1
        t["per"][_week(at)] = t["per"].get(_week(at), 0) + 1
    out = {"weeks": weeks, "pattern": [], "watching": []}
    for name, t in topics.items():
        run, day = 0, today
        while _week(day) in t["weeks"]:
            run, day = run + 1, day - timedelta(weeks=1)
        rec = {"weeks": run, "sites": len(t["sites"]), "mentions": t["mentions"]}
        row = {"topic": name, **rec, "per_week": [t["per"].get(w, 0) for w in weeks]}
        if run >= patterns.PATTERN_WEEKS and rec["sites"] >= 2:
            out["pattern"].append(row)
        elif rec["mentions"] > 1:
            out["watching"].append(row)
    for key in ("pattern", "watching"):
        out[key].sort(key=lambda r: (-r["weeks"], -r["sites"], -r["mentions"], r["topic"]))
    return out


def _status(brief: dict | None, requests: dict | None) -> str | None:
    """The one line under her name: when the brief was filed and what waits for tonight."""
    parts = []
    if brief and brief.get("filed") and brief.get("read") is not None:
        at = datetime.fromisoformat(brief["filed"]).astimezone().strftime("%H:%M")
        parts.append(f"Brief filed {at}, {brief['kept']} kept from {brief['read']}.")
    elif brief and brief.get("status") == "running":
        parts.append("Reading now.")
    queued = (requests or {}).get("counts", {}).get("queued")
    if queued:
        parts.append(f"{queued} request{'s' if queued != 1 else ''} queued.")
    waiting = (requests or {}).get("counts", {}).get("needs_answer")
    if waiting:
        parts.append(f"{waiting} waiting on an answer.")
    return " ".join(parts) or None


def build(home: Path, query: dict | None = None, now: datetime | None = None) -> dict:
    """The command centre's payload. With no store every tab is None."""
    home, query, now = Path(home), query or {}, now or datetime.now(UTC)
    pick = str(query.get("item") or "")
    out: dict = {"recorded": False,
                 "brief": None, "requests": None, "shelf": None, "patterns": None}
    conn = _db(home)
    if conn is not None:
        with closing(conn):
            d = page.data(home)
            out.update(recorded=True, brief=_brief(home, conn, d, int(pick) if pick.isdigit() else None),
                       requests=_requests(conn), shelf=_shelf(conn), patterns=_patterns(conn, now.date()))
    out["line"] = _status(out["brief"], out["requests"])
    counts = {"brief": len((out["brief"] or {}).get("items", [])) if out["brief"] else None,
              "requests": len(out["requests"]["list"]) if out["requests"] else None,
              "shelf": (out["shelf"] or {}).get("total"),
              "patterns": len(out["patterns"]["pattern"]) if out["patterns"] else None}
    out["tabs"] = [{"key": k, "label": label, "count": counts[k]} for k, label in TABS]
    return out
