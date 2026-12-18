"""The reflector: after a workshop turn, propose lessons from what it did.

Decision 0004. A workshop turn is read back from the trace with
`workshop_stats.summarize` (one reading of the trace, not two), together with
the `eval_runs` rows recorded while it ran. Four plain rules look at that:

  many full evals   the whole suite ran FULL_EVALS times or more
  red then green    an eval run failed and a later one in the turn passed
  step cap          the turn stopped at its step limit
  no commit         the turn edited files and made no commit

Then the workshop checker (estate/runtime/workshop_check.py, decision 0011)
reads the same events for four breaks of docs/workshop-playbook.md, and each
flag becomes one more candidate. No model is called. Each proposal goes through `SelfMemory.add_lesson`, so the
privacy check, the closed set of sources and the candidate status all apply,
and a lesson proposed before gets the new evidence on its own line
(`SelfMemory.add_evidence`). Only the owner confirms a lesson.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from estate.ops import workshop_stats
from estate.runtime import workshop_check
from estate.runtime.selfmem import Refused, SelfMemory

log = logging.getLogger(__name__)

FULL_EVALS = 3   # whole-suite runs in one turn that count as "many"

# The same sentence as the workshop checker's rule for it, so both add
# evidence to one lesson.
MANY_FULL = workshop_check.LESSONS[workshop_check.MANY_FULL]
RED_GREEN = "When make eval goes red, fix the failing tests before the next change."
STEP_CAP = "Split a workshop task that reaches its step cap into stages of one commit each."
NO_COMMIT = "End a workshop turn that edits files with a commit, so its work is not left loose."


def _when(ts) -> datetime | None:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def runs_during(runs: list[dict], turn: dict) -> list[dict]:
    """The eval runs recorded between the turn's start and end, oldest first.
    `ran_at` is kept to the second and the trace to the millisecond, so the
    start is cut to its second. A run time without a zone is skipped."""
    start, end = _when(turn.get("start")), _when(turn.get("end") or turn.get("last"))
    if start is None or end is None or start.tzinfo is None or end.tzinfo is None:
        return []
    start = start.replace(microsecond=0)
    inside = [r for r in runs if (at := _when(r.get("ran_at"))) is not None
              and at.tzinfo is not None and start <= at <= end]
    return sorted(inside, key=lambda r: (r["ran_at"], r["id"]))


def _test_files(failing: list[str]) -> list[str]:
    """The test files named by failing test ids, for relates_to."""
    files = {test.split("::", 1)[0] for test in failing}
    return sorted(f for f in files if f.startswith("evals/") and f.endswith(".py"))


def candidates(turn: dict, runs: list[dict], limit_reached: bool = False) -> list[dict]:
    """The lessons the rules propose for one turn, as add_lesson's arguments.
    `turn` is a summarize row; `runs` are the eval runs during it, oldest first."""
    tid, found = turn["turn_id"], []
    if turn["full_evals"] >= FULL_EVALS:
        found.append({"text": MANY_FULL, "source": "test_result", "confidence": 0.6,
                      "evidence": f"Workshop turn {tid} ran the full make eval "
                                  f"{turn['full_evals']} times in {turn['steps']} steps.",
                      "relates_to": ["scripts/eval_changed.py"]})
    red = next((r for r in runs if r["failed"] > 0), None)
    green = red and next((r for r in runs if r["id"] > red["id"] and r["failed"] == 0), None)
    if red and green:
        found.append({"text": RED_GREEN, "source": "test_result", "confidence": 0.5,
                      "evidence": f"In workshop turn {tid}, eval run {red['id']} had "
                                  f"{red['failed']} failures and eval run {green['id']} had none.",
                      "relates_to": _test_files(red["failing"])})
    if limit_reached:
        found.append({"text": STEP_CAP, "source": "commit", "confidence": 0.5,
                      "evidence": f"Workshop turn {tid} stopped at its step cap after "
                                  f"{turn['steps']} steps with {turn['commits']} commits.",
                      "relates_to": []})
    if turn["edits"] > 0 and turn["commits"] == 0:
        found.append({"text": NO_COMMIT, "source": "commit", "confidence": 0.5,
                      "evidence": f"Workshop turn {tid} made {turn['edits']} edits "
                                  f"and no commit.",
                      "relates_to": []})
    return found


def propose(store: SelfMemory, items: list[dict]) -> list[dict]:
    """Store each proposal as a candidate, or add its evidence to the lesson
    that already says it. One the store refuses is logged and skipped, and a
    lesson already retired stays as it is: retired stays retired."""
    kept = []
    retired = {item["text"] for item in store.lessons("retired")}
    for item in items:
        if item["text"] in retired:
            continue
        try:
            lesson_id = store.add_lesson(item["text"], item["evidence"], item["source"],
                                         item["confidence"], relates_to=item["relates_to"],
                                         jobs=item.get("jobs", ()))   # decision 0087
            store.add_evidence(lesson_id, item["evidence"])
        except Refused as exc:
            log.warning("the reflector's lesson was refused: %s", exc)
            continue
        kept.append({**item, "id": lesson_id})
    return kept


def reflect(home: Path, turn_id: str, limit_reached: bool = False,
            store: SelfMemory | None = None) -> list[dict]:
    """Read workshop turn `turn_id` back from <home>/traces and propose its
    lessons. Returns what was stored; a turn not in the trace proposes nothing."""
    events = workshop_stats.read(home)
    turn = next((row for row in workshop_stats.summarize(events)
                 if row["turn_id"] == turn_id), None)
    if turn is None:
        return []
    store = store or SelfMemory(home)
    runs = runs_during(store.eval_runs(), turn)
    try:   # decision 0014: the turn's retro, joined to its journal entry when it arrives
        store.add_retro(turn, runs)
    except Exception:
        log.exception("the retro of workshop turn %s was not kept", turn_id)
    found = candidates(turn, runs, limit_reached)
    return propose(store, found + checked(events, turn_id, found))


def checked(events: list[dict], turn_id: str, found: list[dict]) -> list[dict]:
    """Decision 0011: the workshop checker's flags as candidate lessons,
    leaving out a lesson the four rules above already proposed this turn. A
    checker that raises is logged and costs only its own lessons."""
    try:
        items = workshop_check.lessons(workshop_check.check(events, turn_id), turn_id)
    except Exception:
        log.exception("the workshop checker failed on turn %s", turn_id)
        return []
    already = {item["text"] for item in found}
    return [item for item in items if item["text"] not in already]
