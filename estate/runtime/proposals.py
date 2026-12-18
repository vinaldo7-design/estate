"""Weekly proposals: the next workshop tasks, ranked, each with its evidence.

    make propose        (or: python -m estate.runtime.proposals)

Step G of decision 0001, built in decision 0014. It reads five places and
writes docs/journal/proposals.md with up to MAX_PROPOSALS tasks:

  failing     a test failing in the latest whole `make eval` run
  flaky       a test that went red then green with no change to its file
  slow        a workshop turn that took SLOW_STEPS model calls or more
  lesson      a candidate lesson waiting for the owner, with its evidence
  backlog     a line of docs/backlog.md

Each kind has a fixed weight, so the ranking is plain arithmetic a reader can
check (WEIGHTS below), and every task names its evidence. Nothing is decided
here: the file is a list for the owner to read. It never starts a workshop
turn, calls no model, and writes nothing to self.db. A line the privacy check
of `selfmem.find_private` refuses is left out, because the file is committed.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import workshop_stats
from estate.runtime.selfmem import REPO, SelfMemory, find_private

MAX_PROPOSALS = 5
SLOW_STEPS = 100
# How much each kind of evidence counts, before its own strength is added.
WEIGHTS = {"failing": 1.0, "flaky": 0.8, "slow": 0.6, "lesson": 0.5, "backlog": 0.3}
OUT = REPO / "docs" / "journal" / "proposals.md"
BACKLOG = REPO / "docs" / "backlog.md"


def gather(store: SelfMemory, turns: list[dict], backlog: str = "") -> list[dict]:
    """Every candidate task, unranked: {"kind", "task", "evidence", "score"}."""
    found = []
    latest = (store.eval_runs(1) or [None])[0]
    for test in (latest or {}).get("failing", []):
        found.append({"kind": "failing", "task": f"Make {test} pass again.",
                      "evidence": f"It failed in eval run {latest['id']} on {latest['ran_at'][:10]}, "
                                  f"commit {latest['commit_sha'] or 'unknown'}.",
                      "score": WEIGHTS["failing"]})
    for item in store.flaky():
        found.append({"kind": "flaky", "task": f"Find why {item['test']} is flaky.",
                      "evidence": f"It went red then green with its file unchanged {item['times']} "
                                  f"time(s), last in runs {item['red_run']} and {item['green_run']}.",
                      "score": WEIGHTS["flaky"] + 0.05 * min(item["times"], 4)})
    for turn in turns:
        if turn.get("steps", 0) >= SLOW_STEPS:
            found.append({"kind": "slow", "task": "Split or speed up workshop work like the turn "
                                                   f"{turn['turn_id']}.",
                          "evidence": f"It took {turn['steps']} steps and {turn.get('minutes')} minutes, "
                                      f"with {turn.get('full_evals', 0)} full eval runs.",
                          "score": WEIGHTS["slow"] + min(turn["steps"], 300) / 1000})
    for item in store.lessons("candidate"):
        lines = item["evidence"].splitlines()
        found.append({"kind": "lesson", "task": f"Act on, confirm or retire the lesson: {item['text']}",
                      "evidence": f"{len(lines)} piece(s) of evidence, the latest: {lines[-1] if lines else ''}",
                      "score": WEIGHTS["lesson"] + item["confidence"] / 10 + 0.02 * min(len(lines), 5)})
    for number, line in enumerate(backlog.splitlines(), 1):
        if line.startswith("- "):
            found.append({"kind": "backlog", "task": line[2:].strip(),
                          "evidence": f"docs/backlog.md line {number}.", "score": WEIGHTS["backlog"]})
    return found


def rank(found: list[dict], private=None, limit: int = MAX_PROPOSALS) -> list[dict]:
    """The top `limit` by score, the task text breaking ties; a task or its
    evidence that the privacy check refuses is left out."""
    kept = [f for f in found if find_private(f"{f['task']} {f['evidence']}", private) is None]
    return sorted(kept, key=lambda f: (-f["score"], f["task"]))[:limit]


def render(chosen: list[dict], today: str) -> str:
    lines = ["# Proposals", "",
             (f"Written by `make propose` on {today} (decision 0014). Up to {MAX_PROPOSALS} next "
              "workshop tasks, ranked by the weights in `estate/runtime/proposals.py`. Nothing here "
              "has started: the owner picks one and gives it to Fox as `/fox <task>`."), ""]
    if not chosen:
        lines.append("Nothing to propose: no failing, flaky or slow evidence, no candidate lessons "
                     "and no backlog lines.")
    for n, item in enumerate(chosen, 1):
        evidence = f"   Evidence ({item['kind']}, score {item['score']:.2f}): {item['evidence']}"
        lines += [f"{n}. **{item['task']}**", evidence]
    return "\n".join(lines) + "\n"


def write(store: SelfMemory, turns: list[dict], out: Path = OUT, backlog: Path = BACKLOG,
          today: str | None = None) -> list[dict]:
    try:
        text = backlog.read_text(encoding="utf-8")
    except OSError:
        text = ""
    chosen = rank(gather(store, turns, text), store.private)
    out.write_text(render(chosen, today or datetime.now(UTC).date().isoformat()), encoding="utf-8")
    return chosen


def main() -> int:
    from estate.config import resolve_home  # noqa: PLC0415

    home = resolve_home().path
    chosen = write(SelfMemory(home), workshop_stats.summarize(workshop_stats.read(home)))
    print(f"propose: {len(chosen)} task(s) written to {OUT.relative_to(REPO)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
