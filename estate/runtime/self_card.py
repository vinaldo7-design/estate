"""The self card: a short summary of Alfred's own code, for workshop turns.

It is built from three places each time it is read:

  AGENTS.md         what the repo is, and the hard rules by their titles
  docs/status.md    when it was last updated, and what is known-broken
  self.db           the confirmed lessons, the most confident first

and `note` adds the `## On every turn` checklist of docs/workshop-playbook.md
after the card (decision 0011), under a cap of its own.

The card is never stored. AGENTS.md names the owner, and nothing about a
person may be kept in self.db (estate/runtime/selfmem.py). `note` is what a
workshop turn's system prompt gets: the card, then the rule for writing the
session's journal entry.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

MAX_CHARS = 2400      # the card's cap; lines are dropped from the end to fit
TOP_LESSONS = 5
PLAYBOOK = "docs/workshop-playbook.md"   # decision 0011; its checklist joins the card
PLAYBOOK_MAX_CHARS = 1200                # the checklist's own cap, apart from the card's
IN_USE = ("confirmed", "promoted")   # the statuses a lesson needs to be on the card
SCOREBOARD_FAILING = 3                # failing tests the scoreboard line names

HARD_RULE = re.compile(r"^\d+\.\s+\*\*(.+?)\*\*", re.MULTILINE)
UPDATED = re.compile(r"\*\*Last updated:\*\*\s*(\d{4}-\d{2}-\d{2})")

JOURNAL_RULE = """
Before your final summary, write this session's journal entry as one JSON file,
docs/journal/YYYY-MM-DD-what-was-built.json, and commit it with your work.
docs/journal/README.md has the fields. Write "the owner", never a name, and
propose a lesson only when a test result, a commit, a merge, a decline or the
owner's words is its evidence. A decision between two designs gets its own file
in docs/decisions/.
"""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _section(text: str, heading: str) -> str:
    """The body of the `## heading` section, or ""."""
    parts = re.split(rf"^## {re.escape(heading)}\s*$", text, maxsplit=1, flags=re.MULTILINE)
    return re.split(r"^## ", parts[1], maxsplit=1, flags=re.MULTILINE)[0] if len(parts) == 2 else ""


def _identity(agents: str) -> str:
    """The first paragraph under AGENTS.md's title, as one line."""
    for block in agents.split("\n\n"):
        block = block.strip()
        if block and not block.startswith("#"):
            return " ".join(block.split())
    return ""


def _known_broken(status: str) -> list[str]:
    """The first cell of each row in status.md's "Known broken" table."""
    rows = [line for line in _section(status, "Known broken").splitlines()
            if line.startswith("|")]
    return [cells[1].strip() for line in rows[2:] if len(cells := line.split("|")) > 2]


def top_lessons(lessons: list[dict], limit: int = TOP_LESSONS) -> list[dict]:
    """The lessons in use, the most confident first."""
    in_use = [item for item in lessons if item.get("status") in IN_USE]
    return sorted(in_use, key=lambda item: -item["confidence"])[:limit]


def scoreboard_line(run: dict | None) -> str:
    """Decision 0014: one line citing the latest whole `make eval` run, with
    up to SCOREBOARD_FAILING of its failing tests, or "" without a run."""
    if not run:
        return ""
    line = (f"Scoreboard (last make eval, {str(run.get('ran_at', ''))[:10]}, commit "
            f"{run.get('commit_sha') or 'unknown'}): {run.get('passed', 0)} passed, "
            f"{run.get('failed', 0)} failing")
    failing = list(run.get("failing") or [])
    if failing:
        more = len(failing) - SCOREBOARD_FAILING
        line += ": " + ", ".join(failing[:SCOREBOARD_FAILING]) + (f" and {more} more" if more > 0 else "")
    return line + ". Each test's last result: <home>/self/scoreboard.json."


def build(root: Path, lessons: list[dict], scoreboard: dict | None = None) -> str:
    """The card for the checkout at `root`, with `lessons` as selfmem lists
    them and `scoreboard` the latest regression run. A missing file leaves
    its part out."""
    agents, status = _read(root / "AGENTS.md"), _read(root / "docs" / "status.md")
    lines = ["## Self card", ""]
    if identity := _identity(agents):
        lines += [identity, ""]
    if score := scoreboard_line(scoreboard):
        lines += [score, ""]
    # Lessons come before the rules and the status, so a card over its cap
    # loses status lines first and lessons last.
    if chosen := top_lessons(lessons):
        lines.append("Lessons the owner confirmed:")
        lines += [f"- {item['text']} (confidence {item['confidence']:.1f})" for item in chosen]
        lines.append("")
    if rules := HARD_RULE.findall(_section(agents, "Hard rules")):
        lines.append("Hard rules (AGENTS.md has each in full):")
        lines += [f"{n}. {rule.rstrip(' .,:')}." for n, rule in enumerate(rules, 1)]
        lines.append("")
    if status:
        updated = UPDATED.search(status)
        lines.append("Known broken (docs/status.md"
                     + (f", last updated {updated.group(1)}" if updated else "") + "):")
        lines += [f"- {item}" for item in _known_broken(status)] or ["- nothing listed"]
    while lines and len("\n".join(lines)) > MAX_CHARS:
        lines.pop()
    return "\n".join(lines).rstrip() + "\n"


def playbook(root: Path) -> str:
    """The `## On every turn` checklist of docs/workshop-playbook.md
    (decision 0011), under its own heading and its own cap, or "" when the
    file or the section is missing. Lines are dropped from the end to fit."""
    steps = _section(_read(root / PLAYBOOK), "On every turn").strip()
    if not steps:
        return ""
    lines = [f"## Workshop playbook ({PLAYBOOK} has each step in full)", "",
             *steps.splitlines()]
    while lines and len("\n".join(lines)) > PLAYBOOK_MAX_CHARS:
        lines.pop()
    return "\n".join(lines).rstrip() + "\n"


def note(root: Path, home: Path) -> str:
    """What a workshop turn's system prompt gets: the card for the workshop
    copy at `root`, with the lessons in <home>/self/self.db, then the
    playbook's checklist, then the journal rule. A self-memory that cannot
    be opened costs the lessons, not the turn."""
    lessons: list[dict] = []
    run = None
    try:
        from estate.runtime.selfmem import SelfMemory
        store = SelfMemory(home)
        lessons, run = store.lessons(), (store.eval_runs(1) or [None])[0]
    except Exception:
        log.exception("self-memory could not be read for the self card")
    part = playbook(root)
    return "\n" + build(root, lessons, run) + (f"\n{part}" if part else "") + JOURNAL_RULE
