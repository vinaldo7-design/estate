"""own_work: what Alfred has built, from his own record (decision 0027).

The owner may ask in chat "what did you build last night?". The answer is not
in the owner's memory: a workshop turn writes no episode, and decision 0001
keeps Alfred's memory of himself apart from his memory of the owner. It is in
the build journal, the decision records and the build reports. This tool
reads four things and nothing else, never a fact and never an episode:

  - the journal table of <home>/self/self.db, opened read-only (every
    `make eval` imports the journal of the copy it ran in, so unmerged
    workshop work is there too)
  - docs/journal/*.json files that table does not hold yet
  - docs/decisions/*.md, each record's title, date and sections
  - docs/reports/*.md, split by heading: each section's prose is one entry
    and each table row another, as `column: cell` pairs, so "retrieval gate"
    finds a feature's row with what it does, why and its decision

    own_work(when="last night")      entries from yesterday and today
    own_work(query="fonts")          entries that mention every word given
    own_work(key="2026-12-08-...")   one entry, whole (capped)

Entries come grouped by date, newest first, each one cut short, and the page
stays under the paging budget with an offset to the rest (decision 0015).
A when= page leads with each report's Summary, its note and its features by
component, names only, so the whole night fits on page one; a query= page
ranks a report row named by the query above a passing mention (decision
0027, item 4).
It writes nothing.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from estate.memory import retrieval_gate
from estate.runtime import selfmem
from estate.tools import paging
from estate.tools.registry import Tool

DEFAULT_LIMIT = 8
MAX_LIMIT = 20
CUT = {"asked": 200, "changed": 300, "outcome": 160,   # characters per field on a list page
       "report": 500, "summary": 700, "note": 300}   # the last two on a when= overview
RANK = {"journal": 2, "decision": 1, "report": 0}
REPORTS_DIR = selfmem.REPO / "docs" / "reports"
WHOLE_MAX = paging.BUDGET * 2                          # one entry read whole, at most
FEATURES_CUT = WHOLE_MAX - CUT["summary"] - CUT["note"] - 400   # what the overview page has left
_DATE = re.compile(r"^\**Date:\**\s*(\d{4}-\d{2}-\d{2})", re.MULTILINE)
_WORDS = re.compile(r"[a-z0-9][a-z0-9-]+")
FIELDS = (("Date", "date"), ("Asked", "asked"), ("Changed", "changed"), ("Outcome", "outcome"),
          ("Hard", "hard"), ("Branch", "branch"), ("Commit", "commit"))


def _cut(text: str, n: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "..."


def _stored(home: Path) -> list[dict]:
    """The journal table of self.db, read-only; [] when there is none yet."""
    path = home / "self" / "self.db"
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    except sqlite3.Error:
        return []
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT key, happened_on, created_at, asked, changed, outcome, hard, "
                            "branch, commit_sha FROM journal").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [{"key": r["key"], "date": r["happened_on"] or r["created_at"][:10], "asked": r["asked"],
             "changed": r["changed"], "outcome": r["outcome"], "hard": r["hard"],
             "branch": r["branch"], "commit": r["commit_sha"]} for r in rows]


def _files(folder: Path | None, known: set[str]) -> list[dict]:
    """Journal files not yet in self.db, read as the import would read them."""
    out = []
    for path in sorted(folder.glob("*.json")) if folder and folder.is_dir() else []:
        if path.stem in known:
            continue
        try:
            e = json.loads(path.read_text(encoding="utf-8"))
            out.append({"key": path.stem, "date": str(e.get("date") or ""), "asked": e["asked"],
                        "changed": e["changed"], "outcome": e["outcome"], "hard": e.get("hard", ""),
                        "branch": e.get("branch", ""), "commit": e.get("commit", "")})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue   # the import skips it too, and test_self_journal says why
    return out


def _records(home: Path, journal_dir: Path | None, decisions_dir: Path,
             reports_dir: Path | None) -> list[dict]:
    """Every journal entry, decision and report entry as {date, kind, key, text,
    whole}, newest first; within a date, journal, then decisions, then reports."""
    entries = _stored(home)
    entries += _files(journal_dir, {e["key"] for e in entries})
    rows = []
    for e in entries:
        commit = f" Commit {e['commit']}." if e.get("commit") else ""
        rows.append({
            "date": e["date"], "kind": "journal", "key": e["key"],
            "text": (f"Asked: {_cut(e['asked'], CUT['asked'])} Changed: {_cut(e['changed'], CUT['changed'])} "
                     f"Outcome: {_cut(e['outcome'], CUT['outcome'])}{commit}"),
            "whole": "\n".join(f"{label}: {e[field]}" for label, field in FIELDS if e.get(field)),
        })
    for d in selfmem.decisions(decisions_dir):
        path = decisions_dir / Path(d["file"]).name
        m = _DATE.search(path.read_text(encoding="utf-8")[:800])
        rows.append({"date": m.group(1) if m else "", "kind": "decision", "key": d["file"],
                     "text": d["title"],
                     "whole": "\n\n".join([d["title"]] + [f"{h}: {d[k]}" for h, k in (
                         ("Chosen", "chosen"), ("Why", "why"), ("Second choice", "second")) if d[k]])})
    rows.sort(key=lambda r: r["key"], reverse=True)
    rows += _reports(reports_dir)          # kept in document order: the sort below is stable
    return sorted(rows, key=lambda r: (r["date"], RANK[r["kind"]]), reverse=True)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("'", "")).strip("-")


def _reports(folder: Path | None) -> list[dict]:
    """Each build report split by heading: a section's prose is one entry, and
    each table row is its own entry, written as `column: cell` pairs."""
    paths = sorted(folder.glob("*.md")) if folder and folder.is_dir() else []
    return [entry for path in paths for entry in _report(path)]


def _report(path: Path) -> list[dict]:
    """One report's entries, in document order. A report is dated by its file name."""
    m = re.match(r"\d{4}-\d{2}-\d{2}", path.name)
    day, base = (m.group(0) if m else ""), f"docs/reports/{path.name}"
    title, section, prose, header, n, out = path.stem, "Note", [], None, 0, []

    def flush_prose():
        if prose:
            out.append({"date": day, "kind": "report", "key": f"{base}#{_slug(section)}",
                        "section": section, "prose": " ".join(prose),
                        "text": f"{section}: {_cut(' '.join(prose), CUT['report'])}",
                        "whole": f"{title} > {section}\n\n" + "\n\n".join(prose)})
            prose.clear()

    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        s = line.strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if header is None:
                header = cells
            elif any(cells) and not all(set(c) <= set("-: ") for c in cells):   # not |---|
                n += 1   # counts per section, so a second table under one heading gets new keys
                pairs = [f"{h}: {c}" for h, c in zip(header, cells) if h and h != "#" and c]
                out.append({"date": day, "kind": "report", "key": f"{base}#{_slug(section)}-{n}",
                            "section": section, "cells": dict(zip(header, cells)),
                            "text": _cut("; ".join(pairs), CUT["report"]),
                            "whole": f"{title} > {section}\n" + "\n".join(pairs)})
            continue
        header = None
        if s.startswith("#"):
            flush_prose()
            heading, n = s.lstrip("#").strip(), 0
            if s.startswith("# "):
                title = heading
            section = heading
        elif s:
            prose.append(s.lstrip("> "))
    flush_prose()
    return out


def _is_feature(r: dict) -> bool:
    return {"Feature", "Component"} <= set(r.get("cells", {}))


def _overview(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """(lead, rest) for a when= page: each report in `rows` leads with its
    Summary, its note (what changed since, such as a merge) and every feature
    by component, names only; the feature rows themselves leave the page, and
    the journal and the rest follow in their usual order."""
    lead, used = [], set()
    for base in dict.fromkeys(r["key"].split("#")[0] for r in rows if r["kind"] == "report"):
        mine = [r for r in rows if r["key"].split("#")[0] == base]
        groups: dict[str, list[str]] = {}
        for r in filter(_is_feature, mine):
            groups.setdefault(r["cells"]["Component"] or "Other", []).append(r["cells"]["Feature"])
            used.add(r["key"])
        for section, cut in (("summary", CUT["summary"]), ("note", CUT["note"])):
            for r in mine:
                if r.get("section", "").lower() == section and "prose" in r:
                    lead.append({**r, "text": f"{r['section']}: {_cut(r['prose'], cut)}"})
                    used.add(r["key"])
        if groups:
            listed = "; ".join(f"{c} ({len(n)}): {', '.join(n)}" for c, n in groups.items())
            text = (f"{sum(map(len, groups.values()))} features by component "
                    f"(ask with query=<name> for one): {listed}")
            lead.append({"date": mine[0]["date"], "kind": "report", "key": f"{base}#features",
                         "text": _cut(text, FEATURES_CUT), "whole": text})
    return lead, [r for r in rows if r["key"] not in used]


def _strength(r: dict, words: set[str]) -> int:
    """2 when every word names the entry: a report row's Feature or Component,
    or its section heading; 1 for a passing mention."""
    cells = r.get("cells", {})
    for named in (f"{cells.get('Feature', '')} {cells.get('Component', '')}", r.get("section", "")):
        if all(w in named.lower() for w in words):
            return 2
    return 1


def make_tool(home: Path, journal_dir: Path | None = selfmem.JOURNAL_DIR,
              decisions_dir: Path = selfmem.DECISIONS_DIR,
              reports_dir: Path | None = REPORTS_DIR) -> Tool:
    def own_work(when: str = "", query: str = "", key: str = "", offset: int = 0, limit: int = 0) -> str:
        rows = _records(home, journal_dir, decisions_dir, reports_dir)
        if key:   # the overview's features line is listed with a key, so it opens too
            hit = next((r for r in rows + _overview(rows)[0] if r["key"] == key.strip()), None)
            if hit is None:
                return f"No journal entry, decision or report entry is named {key}. Call own_work without key to list them."
            whole = hit["whole"]
            return whole if len(whole) <= WHOLE_MAX else whole[:WHOLE_MAX] + \
                f"\n[Cut at {WHOLE_MAX} characters of {len(whole)}.]"
        # time words may arrive in either argument, as search_memory takes them
        window = retrieval_gate.date_window(when or query)
        if window:
            rows = [r for r in rows if window[0] <= r["date"] < window[1]]
            query = query.lower().replace(window[2], " ")
        words = set(_WORDS.findall((query or "").lower()))
        budget = paging.BUDGET
        if words:
            rows = [r for r in rows if all(w in f"{r['key']} {r['whole']}".lower() for w in words)]
            # strongest match first; at equal strength a report entry beats a journal entry
            rows.sort(key=lambda r: (_strength(r, words), r["kind"] == "report", r["date"]),
                      reverse=True)
        elif window:
            lead, rows = _overview(rows)
            if lead:   # one report's overview, so it may take what one whole entry may
                rows, budget = lead + rows, WHOLE_MAX
        if window:   # the gate's `until` is exclusive; the owner reads the last day it holds
            last_day = (date.fromisoformat(window[1]) - timedelta(days=1)).isoformat()
            span = f", {window[0]} to {last_day} (\"{window[2]}\")"
        else:
            span = ""
        if not rows:
            return (f"Nothing in the build record{span} matches. Say so to the owner; "
                    "do not guess.")
        offset, limit = paging.window(offset, limit, DEFAULT_LIMIT, MAX_LIMIT)
        items, last = [], None
        for r in rows[offset:offset + limit]:
            heading = f"\n{r['date'] or 'undated'}\n" if r["date"] != last else ""
            last = r["date"]
            items.append(f"{heading}- {r['kind']} {r['key']}: {r['text']}")
        head = f"Alfred's own build record: journal entries, decisions and build reports{span}, newest first."
        return paging.page(items, offset, total=len(rows), head=head, budget=budget)

    return Tool(
        name="own_work",
        description=(
            "Read your own build record: journal, decisions and build reports (what each feature "
            "does, before-and-after numbers, why). Use it when the owner asks what you built or "
            "why. A report's Summary and note come first; a note or newer entry saying something "
            "was merged outranks an older 'not merged' or 'waiting for review' line. Never reads "
            "the owner's facts or episodes. Read-only."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "when": {"type": "string",
                         "description": "optional time words, e.g. last night, yesterday, this week"},
                "query": {"type": "string",
                          "description": "optional keywords; an entry must mention every one"},
                "key": {"type": "string", "description": "one entry's key, to read it whole"},
                "offset": {"type": "integer", "description": "skip this many entries, to page on"},
                "limit": {"type": "integer", "description": f"entries per page, at most {MAX_LIMIT}"},
            },
            "required": [],
        },
        fn=own_work,
    )
