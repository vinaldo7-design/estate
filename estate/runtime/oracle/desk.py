"""One desk, run on demand: read, edit, file (decision 0103).

`run_desk` is the pipeline for one desk: its readers (one per task, in
parallel threads), then the editor, then filing. Step 4 adds the nightly plan
across desks, the clocks and the budget around it.

Filing writes only to her store: a `runs` row, every finding with where it
went (brief, shelf, dropped as already briefed), the brief items, a ledger
row per briefed item, and a markdown file of the desk's items under briefs/.
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from estate.runtime.oracle import editor, profile, reader, store, turns
from estate.runtime.oracle import findings as fnd

log = logging.getLogger(__name__)

READERS_AT_ONCE = 4


@dataclass
class DeskResult:
    desk: str
    run_id: int
    status: str                      # done, empty, capped, failed
    briefed: list[editor.Item] = field(default_factory=list)
    shelved: list[editor.Item] = field(default_factory=list)
    dropped: list[fnd.Finding] = field(default_factory=list)
    tokens: int = 0
    note: str = ""


def ledger(home: Path) -> dict[str, str]:
    return {r["key"]: r["claim"] for r in store.rows(home, "SELECT key, claim FROM ledger")}


def headlines(home: Path) -> list[str]:
    return [r["headline"] for r in store.rows(home, "SELECT headline FROM ledger ORDER BY id")]


def start(home: Path, kind: str, desk: str = "") -> int:
    with closing(store.connect(home)) as conn, conn:
        return int(conn.execute("INSERT INTO runs (kind, desk, started_at) VALUES (?, ?, ?)",
                                (kind, desk, store.now())).lastrowid)


def finish(home: Path, run_id: int, status: str, tokens: int, note: str = "") -> None:
    with closing(store.connect(home)) as conn, conn:
        conn.execute("UPDATE runs SET status = ?, tokens = ?, note = ?, ended_at = ? WHERE id = ?",
                     (status, tokens, note, store.now(), run_id))


def read_all(home: Path, tasks: list[reader.Task], runner: turns.Runner) -> tuple[list[fnd.Finding], int]:
    if not tasks:
        return [], 0
    with ThreadPoolExecutor(max_workers=min(READERS_AT_ONCE, len(tasks))) as pool:
        results = list(pool.map(lambda t: reader.read(home, t, runner), tasks))
    found, seen = [], set()
    for got, _ in results:
        for f in got:
            if (f.key, f.claim) not in seen:
                seen.add((f.key, f.claim))
                found.append(f)
    return found, sum(t for _, t in results)


def file(home: Path, run_id: int, day: str, briefed: list[editor.Item], shelved: list[editor.Item],
         dropped: list[fnd.Finding]) -> None:
    """Write what a run found into her store. Nothing outside it."""
    now = store.now()
    with closing(store.connect(home)) as conn, conn:
        def put(f: fnd.Finding, place: str, score: int = 0, reason: str = "", topic: str = "") -> int:
            return int(conn.execute(
                "INSERT INTO findings (run_id, desk, claim, source_url, source_type, quote, published, "
                "key, score, place, reason, topic, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, f.desk, f.claim, f.source_url, f.source_type, f.quote, f.published, f.key,
                 score, place, reason, topic, now)).lastrowid)
        for f in dropped:
            put(f, "dropped", reason="already in the ledger, unchanged")
        for it in shelved:
            put(it.finding, "shelf", it.score, topic=it.topic)
        for it in briefed:
            fid = put(it.finding, "brief", it.score, topic=it.topic)
            item = conn.execute(
                "INSERT INTO brief_items (day, run_id, desk, headline, why_it_matters, rests_on, sources, "
                "private, confidence_note, finding_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (day, run_id, it.finding.desk, it.headline, it.why_it_matters, it.rests_on,
                 json.dumps([it.finding.source_url]), int(it.private), it.confidence_note, fid, now)).lastrowid
            conn.execute(
                "INSERT INTO ledger (key, desk, headline, claim, item_id, first_briefed, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET headline = excluded.headline, "
                "claim = excluded.claim, item_id = excluded.item_id, last_seen = excluded.last_seen",
                (it.finding.key, it.finding.desk, it.headline, it.finding.claim, item, now, now))


DESK_TITLES = {"estate": "The Estate", "ai": "AI research", "news": "AI news", "world": "World news",
               "markets": "Markets", "career": "Career", "sport": "Sport", "request": "Requests"}


def markdown(day: str, title: str, briefed: list[editor.Item], recurrence: dict[str, str] | None = None) -> str:
    """The brief: its items grouped by desk, in desk order, best first."""
    lines = [f"# {title}, {day}", ""]
    if not briefed:
        lines.append("Nothing new worth your time on this desk.")
    order = list(DESK_TITLES)
    groups = sorted({it.finding.desk for it in briefed}, key=lambda d: order.index(d) if d in order else 99)
    many = len(groups) > 1
    n = 0
    for desk in groups:
        if many:
            lines += [f"## {DESK_TITLES.get(desk, desk.capitalize())}", ""]
        for it in (i for i in briefed if i.finding.desk == desk):
            n += 1
            lines += [f"{'###' if many else '##'} {n}. {it.headline}" + (" (private)" if it.private else ""), "",
                  it.why_it_matters, "",
                  f"Rests on: {it.rests_on}. {it.confidence_note.rstrip('.')}."
                  + (f" {(recurrence or {}).get(it.finding.key)}" if (recurrence or {}).get(it.finding.key) else ""),
                  f"Source: {it.finding.source_url}", ""]
    return "\n".join(lines)


def run_desk(home: Path, desk: str, tasks: list[reader.Task], *, cap: int = editor.CAP,
             runner: turns.Runner = turns.plan, day: str = "") -> DeskResult:
    """One desk end to end, on demand. An empty desk is a valid result, logged as `empty`."""
    day = day or datetime.now().date().isoformat()
    run_id = start(home, "desk", desk)
    try:
        found, used = read_all(home, tasks, runner)
        found, dropped = editor.fresh(found, ledger(home))
        scored, edit_used = editor.edit(home, profile.standing_brief(home), found, headlines(home), runner)
        used += edit_used
    except Exception as exc:
        finish(home, run_id, "failed", 0, f"{type(exc).__name__}: {exc}")
        raise
    briefed, shelved = editor.pick(scored, cap, per_desk=cap)   # one desk on demand
    file(home, run_id, day, briefed, shelved, dropped)
    status = "done" if briefed else "empty"
    note = f"{len(briefed)} briefed, {len(shelved)} shelved, {len(dropped)} already briefed"
    finish(home, run_id, status, used, note)
    target = store.path(home, f"desks/{day}-{desk}.md", writing=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown(day, f"The {desk} desk", briefed), encoding="utf-8")
    return DeskResult(desk, run_id, status, briefed, shelved, dropped, used, note)


# ---- research requests (decision 0103) ----------------------------------------------

PARTIAL = ("Partial: my reading budget ran out before I finished, so this is written up from "
           "what I had read by then. Ask again, narrower, for the rest.")


def report(req: dict, found: list[fnd.Finding], partial: bool = False) -> str:
    """Her report on one request, written by code from the findings: each
    claim with its source and the kind of source, and what she could not find.
    No model writes it, so nothing a page said can add a line."""
    lines = [f"# Request {req['id']}: {req['question']}", ""] + ([PARTIAL, ""] if partial and found else [])
    if not found:
        lines.append("Nothing found that answers this. I searched the topic as asked and read "
                     "what came up; none of it held a claim with a source worth filing.")
    for n, f in enumerate(found, 1):
        kind = "a primary source" if f.source_type == "primary" else "a secondary source"
        lines += [f"{n}. {f.claim}", f"   Rests on {kind}: {f.source_url}"
                  + (f" ({f.published})" if f.published else "")]
        if f.quote:
            lines.append(f'   Quote: "{f.quote}"')
    return "\n".join(lines) + "\n"


def run_request(home: Path, req: dict, runner: turns.Runner = turns.plan,
                steps: tuple[int, ...] | None = None) -> dict:
    """Run one research request: a reader on its question, then a report to
    the asker's inbox. Its findings go to the shelf, never to the brief: a
    result becomes a brief item only if the night's editor picks it on merit.
    With `steps` (a daytime request), it is read in budget steps
    (reader.read_in_steps), and each raise of the budget is logged."""
    from estate.runtime import estate_log  # noqa: PLC0415
    from estate.runtime.oracle import lane, requests  # noqa: PLC0415

    requests.start(home, req["id"])
    question = req["question"] + (f"\nWhy: {req['why']}" if req["why"] else "") + (
        f"\nYou asked: {req['clarify']}\nThe answer: {req['clarify_answer']}" if req["clarify_answer"] else "")
    task = reader.Task(desk="request", look_for="Answer the research request below.",
                       question=question, question_id=req["id"])
    run_id = start(home, "request", f"request-{req['id']}")
    lane.asker = req["asker"]
    used = 0
    try:
        partial, raised = False, []
        if steps:
            got = reader.read_in_steps(home, task, runner, steps)
            found, used, partial, raised = got.found, got.tokens, got.partial, got.log
            for line in raised:
                log.info("request %s: %s", req["id"], line)
                estate_log.record(home, "oracle", "research", f"Research request {req['id']}: {line}.")
        else:
            found, used = reader.read(home, task, runner)
        shelf = [editor.Item(f, 0, f.claim[:editor.HEADLINE_MAX], "", "single source", "", False) for f in found]
        file(home, run_id, datetime.now().date().isoformat(), [], shelf, [])
        note = f"request {req['id']}: {len(found)} findings" + (", partial" if partial else "") + "".join(
            f"; {line}" for line in raised)
        finish(home, run_id, "done" if found else "empty", used, note)
        return requests.file_result(home, req["id"], report(req, found, partial), tokens=used)
    except Exception as exc:
        # reading or filing: either way it goes back to the queue, never stuck as running
        finish(home, run_id, "failed", used, f"{type(exc).__name__}: {exc}")
        requests._set(home, req["id"], status="queued", reason=f"the last run failed: {type(exc).__name__}")
        raise
    finally:
        lane.asker = ""
