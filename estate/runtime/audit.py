"""Fox's overnight audit (decision 0079).

Once a day the scheduler (the `fox_audit` check) reads the house's own
records, and Fox writes what he found and what he proposes to
<home>/agents/fox/audits/<day>.md. Everything comes from the logs by rule,
with no model call. The one thing written to self.db is the stale flag of a
recipe (decision 0084):

    turns        the last day's turns, per agent: count, median and slowest time
    failures     tool calls that failed, by tool; turns cut off at the step limit
    gate         how often the retrieval gate said retrieve
    evals        the latest whole-suite run
    recipes      recipes whose steps name a path that is gone, flagged so they
                 are not offered; and the top detours their runs took
    lessons      on the weekly audit, candidate lessons ranked by their evidence
    build tree   each slice of the last day's jobs (decision 0085): its model,
                 minutes, tokens, tier step-ups and verdict; routing, splitting
                 and brief fixes are proposed from them (Mr Nair, 2026-12-11)

Each finding over its bar becomes a proposal with its evidence and a draft
brief Mr Nair can send with /fox. Nothing ships from here: a proposal is a
suggestion until he gives Fox the job, and the job still needs his ship.
Mr Nair's messages are never quoted in the report: turns are counted, not read.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

FOLDER = ("agents", "fox", "audits")
SLOW_MS = 20_000          # a turn slower than this is worth a look
TOOL_FAILS = 3            # failures of one tool in a day
WEEKLY_DAY = 6            # Sunday: the weekly ranking of lessons
STEP_UPS = 2              # slices that started on one model and had to step up
SLOW_SLICE = 2.0          # a slice this many times the day's median minutes
SENT_BACK = 2             # slices sent back or left unmerged in a day


@dataclass
class Proposal:
    title: str
    evidence: str
    brief: str
    weight: int           # how much evidence: the ranking


def _median(values: list[int]) -> int:
    values = sorted(values)
    return values[len(values) // 2] if values else 0


def _when(ts: str) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def gather(home: Path, at: datetime, turns: list[dict] | None = None,
           runs: list[dict] | None = None, lessons: list[dict] | None = None,
           recipes: dict | None = None, tree: list[dict] | None = None) -> dict:
    """The numbers the audit reads: the last day's turns, the latest eval run,
    the recipe bank and, weekly, the candidate lessons. Each source can be
    handed in, so the evals run on fixtures."""
    if recipes is None:   # decision 0084: stale recipes are flagged here, and detours listed
        from estate.runtime import recipes as bank  # noqa: PLC0415

        try:
            recipes = bank.audit(Path(home))
        except Exception:
            logging.getLogger(__name__).exception("the audit could not read the recipes")
            recipes = {"stale": [], "detours": []}
    if turns is None:
        from estate.ops import ledger  # noqa: PLC0415

        turns = ledger.turn_list(home, limit=2000)["turns"]
    since = at - timedelta(days=1)
    day = [t for t in turns if (w := _when(t.get("ts", ""))) and w >= since]
    if runs is None or lessons is None:
        from estate.runtime.selfmem import SelfMemory  # noqa: PLC0415

        store = SelfMemory(home, journal_dir=None, owner=[])
        runs = store.eval_runs() if runs is None else runs
        lessons = store.lessons("candidate") if lessons is None else lessons
    if tree is None:
        tree = tree_slices(Path(home), since)
    return {"turns": day, "latest_run": runs[-1] if runs else None, "lessons": lessons,
            "recipes": recipes, "tree": tree}


def tree_slices(home: Path, since: datetime) -> list[dict]:
    """Every build-tree slice of the jobs touched since `since`, each with its
    job id and the tokens its worker spent (usage.jsonl, `writer:<name>`)."""
    import json  # noqa: PLC0415

    from estate.runtime import jobs  # noqa: PLC0415

    if not (Path(home) / "state.db").is_file():
        return []
    from estate.db import connect  # noqa: PLC0415

    conn = connect(Path(home))
    try:
        recent = [j for j in jobs.recent(conn, limit=50)
                  if (w := _when(j.get("updated_at") or "")) and w >= since]
        out = [{**sl, "job": j["id"]} for j in recent for sl in jobs.slices(conn, j["id"])]
    except Exception:
        logging.getLogger(__name__).exception("the audit could not read the build tree")
        return []
    finally:
        conn.close()
    spent: Counter = Counter()
    try:
        with open(Path(home) / "usage.jsonl", encoding="utf-8") as fh:
            for line in fh:
                row = json.loads(line)
                if str(row.get("subagent", "")).startswith("writer:") and (w := _when(row.get("ts", ""))) \
                        and w >= since:
                    spent[row["subagent"][7:]] += int(row.get("in") or 0) + int(row.get("out") or 0)
    except (OSError, ValueError):
        pass
    return [{**sl, "tokens": spent.get(sl["name"], 0)} for sl in out]


def propose(data: dict, at: datetime) -> list[Proposal]:
    out: list[Proposal] = []
    turns = data["turns"]
    for agent in ("alfred", "fox"):
        mine = [t for t in turns if (t.get("agent") or "alfred") == agent]
        slow = [t for t in mine if (t.get("latency_ms") or 0) > SLOW_MS and agent == "alfred"]
        if len(slow) >= 3:
            out.append(Proposal(
                f"{agent.title()}'s replies are slow",
                f"{len(slow)} of {len(mine)} turns in the last day took over {SLOW_MS // 1000} s; "
                f"median {_median([t.get('latency_ms') or 0 for t in mine]) / 1000:.1f} s.",
                "Find where the slowest Alfred turns of the last day spent their time (the Turns "
                "page, by block) and propose the one change that saves the most.", len(slow)))
    fails = Counter()
    for t in turns:
        fails[(t.get("agent") or "alfred")] += t.get("tool_errors") or 0
    for agent, n in fails.items():
        if n >= TOOL_FAILS:
            out.append(Proposal(f"Tool calls fail in {agent.title()}'s turns",
                                f"{n} failed tool calls in the last day.",
                                f"Read the failed tool calls of {agent.title()}'s last day of turns, "
                                "group them by cause, and fix the commonest.", n))
    cut = [t for t in turns if str((t.get("exit") or {}).get("reason", "")).startswith("max_iterations")]
    if cut:
        out.append(Proposal("Turns hit the step limit", f"{len(cut)} turns stopped at the limit in the last day.",
                            "Read the turns that hit the step limit and say whether the limit or the "
                            "work is wrong; propose the fix.", len(cut) * 2))
    run = data.get("latest_run")
    if run and run.get("failed"):
        out.append(Proposal("The eval scoreboard is red", f"Run {run.get('id')} has {run['failed']} failing.",
                            "Make the deterministic suite green again; do not skip or loosen a test.",
                            run["failed"] * 3))
    bank = data.get("recipes") or {}
    for stale in bank.get("stale") or []:
        out.append(Proposal(f"Revise the recipe {stale['name']}",
                            f"A step names {stale['gone']}, which is no longer in the repo. The recipe "
                            "is not offered until the path is back or the recipe is revised.",
                            f"Read the recipe {stale['name']} with the recipe tool and say which step is "
                            "out of date; Mr Nair retires it on the Self-memory page if it misleads.", 2))
    for detour in bank.get("detours") or []:
        ids = ", ".join(str(j) for j in detour["jobs"])
        out.append(Proposal(f"A detour from the recipe {detour['recipe']}",
                            f"{detour['runs']} run(s) (job {ids}) took the step \"{detour['step']}\" after "
                            f"\"{detour['after'] or 'the start'}\", which the recipe does not hold.",
                            f"Read the recipe {detour['recipe']} with the recipe tool and say whether "
                            "that step belongs in it.", detour["runs"]))
    out += _tree_proposals(data.get("tree") or [])
    if at.weekday() == WEEKLY_DAY:
        for lesson in data.get("lessons") or []:
            n = len(str(lesson.get("evidence") or "").splitlines())
            if n >= 2:
                out.append(Proposal(f"Confirm a lesson: {lesson['text']}",
                                    f"{n} pieces of evidence (lesson {lesson['id']}).",
                                    "Mr Nair confirms or retires it on the Self-memory page.", n))
    return sorted(out, key=lambda p: -p.weight)


def _tree_proposals(tree: list[dict]) -> list[Proposal]:
    """What the build tree's day says about routing, slicing and briefs."""
    out: list[Proposal] = []
    ups = [s for s in tree if int(s.get("step_ups") or 0) > 0]
    if len(ups) >= STEP_UPS:
        names = ", ".join(f"{s['name']} (job {s['job']}, to {s.get('model', '')})" for s in ups[:6])
        out.append(Proposal("Route slices like these one size up from the start",
                            f"{len(ups)} slices had to step up a model: {names}.",
                            "Read the slices that stepped up in the last day and change build_slices' size "
                            "rule so slices like them start on the model they finished on.", len(ups) * 2))
    mins = [float(s.get("minutes") or 0) for s in tree if s.get("minutes")]
    med = sorted(mins)[len(mins) // 2] if mins else 0
    slow = [s for s in tree if med and float(s.get("minutes") or 0) > SLOW_SLICE * med]
    if slow and len(tree) >= 4:
        names = ", ".join(f"{s['name']} ({float(s['minutes']):.0f} min, job {s['job']})" for s in slow[:6])
        out.append(Proposal("Split the slowest slices narrower",
                            f"Median slice {med:.0f} min; these took over {SLOW_SLICE:g} times that: {names}.",
                            "Read the slowest slices' traces and say how jobs like them should be split "
                            "into narrower slices; turn it into a recipe if it repeats.", len(slow) * 2))
    back = [s for s in tree if s.get("verdict") in ("back_to_fox", "not_merged")]
    if len(back) >= SENT_BACK:
        names = ", ".join(f"{s['name']} (job {s['job']}): {str(s.get('reason') or '')[:80]}" for s in back[:6])
        out.append(Proposal("Write sharper slice briefs",
                            f"{len(back)} slices were sent back or not merged: {names}.",
                            "Read why these slices came back and fix the slice brief or the worker prompt "
                            "so the done line and its test are unambiguous.", len(back) * 2))
    return out


def _tree_lines(tree: list[dict]) -> list[str]:
    if not tree:
        return []
    lines = ["", "## The build tree", ""]
    for job in sorted({s["job"] for s in tree}):
        mine = [s for s in tree if s["job"] == job]
        merged = sum(1 for s in mine if s.get("verdict") == "merged")
        lines.append(f"- Job {job}: {len(mine)} slices, {merged} merged, "
                     f"{sum(float(s.get('minutes') or 0) for s in mine):.0f} worker minutes, "
                     f"{sum(int(s.get('tokens') or 0) for s in mine):,} tokens, "
                     f"{sum(int(s.get('step_ups') or 0) for s in mine)} step-ups.")
        for s in mine:
            lines.append(f"  - {s['name']}: {s.get('model', '')}, {float(s.get('minutes') or 0):.1f} min, "
                         f"{int(s.get('tokens') or 0):,} tokens, {s.get('verdict', '')}")
    return lines


def report(data: dict, proposals: list[Proposal], at: datetime) -> str:
    turns = data["turns"]
    lines = [f"# Fox's overnight audit, {at.date().isoformat()}", "",
             "Read from the logs by rule. Nothing here ships without your ship.", "", "## The last day", ""]
    for agent in ("alfred", "fox"):
        mine = [t for t in turns if (t.get("agent") or "alfred") == agent]
        if mine:
            times = [t.get("latency_ms") or 0 for t in mine]
            lines.append(f"- {agent.title()}: {len(mine)} turns, median {_median(times) / 1000:.1f} s, "
                         f"slowest {max(times) / 1000:.1f} s, {sum(t.get('tool_errors') or 0 for t in mine)} "
                         "failed tool calls.")
    gates = [t.get("gate") for t in turns if t.get("gate")]
    if gates:
        lines.append(f"- The retrieval gate said retrieve on {gates.count('retrieve')} of {len(gates)} turns.")
    run = data.get("latest_run")
    if run:
        lines.append(f"- Latest suite run {run.get('id')}: {run.get('passed', 0)} passed, {run.get('failed', 0)} failed.")
    if len(lines) == 6:   # only the header so far
        lines.append("- No turns in the last day.")
    lines += _tree_lines(data.get("tree") or [])
    lines += ["", "## Proposals, strongest evidence first", ""]
    if not proposals:
        lines.append("Nothing over its bar. The house is in order, Mr Nair.")
    for i, p in enumerate(proposals, 1):
        lines += [f"{i}. **{p.title}.** {p.evidence}", f"   Draft brief: `/fox {p.brief}`"]
    return "\n".join(lines) + "\n"


def run(home: Path, at: datetime | None = None, **sources) -> tuple[Path, list[Proposal]]:
    at = at or datetime.now(UTC)
    data = gather(Path(home), at, **sources)
    proposals = propose(data, at)
    out = Path(home).joinpath(*FOLDER) / f"{at.date().isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    from estate.runtime.oracle import handoff  # noqa: PLC0415 -- decision 0105

    out.write_text(report(data, proposals, at) + handoff.audit_section(Path(home)), encoding="utf-8")
    return out, proposals
