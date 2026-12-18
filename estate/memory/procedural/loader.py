"""Procedural memory — SKILL.md files: how to act, loaded only when relevant.

Official Anthropic Agent Skills format: YAML frontmatter with `name` and
`description` (the description doubles as the trigger — no custom `triggers:`
field, which launch-agent-skills used before the spec settled).

Progressive disclosure, the part that matters:
  1. frontmatter of every skill is always scanned (cheap)
  2. a skill's BODY is loaded into the prompt only when it matches the message
  3. files a skill references are only read if the model asks
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# A skill loads when its name and description share at least this many words
# (three letters or more) with the message.
MATCH_THRESHOLD = 2
# At most this many skills load for one message: the best scorers.
MAX_LOADED = 2


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: Path


def _parse_text(text: str, path: Path) -> Skill | None:
    """Validate SKILL.md content (used by the loader AND the create_skill tool)."""
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not match:
        return None
    front, body = match.groups()
    fields = {
        k.strip(): v.strip().strip("'\"")
        for k, _, v in (line.partition(":") for line in front.splitlines() if ":" in line)
    }
    if "name" not in fields or "description" not in fields:
        return None
    return Skill(fields["name"], fields["description"], body.strip(), path)


def _parse(path: Path) -> Skill | None:
    return _parse_text(path.read_text(encoding="utf-8"), path)


# Decision 0021: the skill lint, one rule set for CI (scripts/validate_skills.py)
# and the create_skill tool. Each problem is a sentence saying what to fix.
MAX_BODY_LINES = 80
MIN_DESCRIPTION_WORDS = 5
WHEN_LINE = re.compile(r"^\s*(?:use (?:this |it )?when|when to use)\b", re.IGNORECASE | re.MULTILINE)


def when_line(description: str) -> str:
    """The `Use when` line create_skill adds to a body that has none."""
    return f"Use when: {description.strip()}"


def lint(skill: Skill, description: bool = True) -> list[str]:
    """What is wrong with one skill, as sentences; [] when it passes.
    `description=False` skips the word count, which create_skill does: a
    description in a script without spaces (Chinese) is one 'word'."""
    problems = []
    if description and len(skill.description.split()) < MIN_DESCRIPTION_WORDS:
        problems.append(f"The description has under {MIN_DESCRIPTION_WORDS} words: say what the "
                        "skill does and name the words people use when they need it.")
    lines = len(skill.body.splitlines())
    if lines > MAX_BODY_LINES:
        problems.append(f"The body is {lines} lines, over the {MAX_BODY_LINES}-line cap: cut it, "
                        "or move detail into a file the skill names, since the body loads into the prompt.")
    if not WHEN_LINE.search(skill.body):
        problems.append("The body has no when-to-use line: add one near the top that starts "
                        "'Use when' and names the requests this skill is for.")
    return problems


class SkillLoader:
    """Scans skill directories: the repo's skills/ (built-in + community) and
    ESTATE_HOME/skills (installed or agent-authored). Re-scans automatically
    when any SKILL.md changes, so a skill created mid-session is live next turn."""

    def __init__(self, dirs: list[Path]):
        self.dirs = dirs
        self.skills: list[Skill] = []
        self._sig: tuple = ()
        self.refresh()

    def _scan_sig(self) -> tuple:
        sig = []
        for d in self.dirs:
            if d.is_dir():
                for f in sorted(d.rglob("SKILL.md")):
                    sig.append((str(f), f.stat().st_mtime))
        return tuple(sig)

    def refresh(self) -> None:
        self.skills = []
        for d in self.dirs:
            if not d.is_dir():
                continue
            for f in sorted(d.rglob("SKILL.md")):
                skill = _parse(f)
                if skill:
                    self.skills.append(skill)
        self._sig = self._scan_sig()

    def match(self, message: str, max_skills: int = MAX_LOADED, *,
              rescan: bool = True) -> list[Skill]:
        """Transparent trigger: keyword overlap between the message and each
        skill's name+description. No embeddings, no magic — you can compute
        the score in your head. `rescan=False` skips the check for edited
        skills, for a caller matching many old messages in one go (the
        Evals page grading every traced turn)."""
        return [row["skill"] for row in self.ranked(message, max_skills, rescan=rescan)
                if row["loaded"]]

    def ranked(self, message: str, max_skills: int = MAX_LOADED, *,
               rescan: bool = True) -> list[dict]:
        """Every skill's result for this message, which `match` picks from:
        the shared words, the score (how many), whether it reached the
        threshold, and whether it loaded (the best `max_skills` of those that
        did). Loaded skills come first, in the order `match` returns them; the
        rest follow in scan order. The dashboard's skill trace shows these rows."""
        if rescan and self._scan_sig() != self._sig:   # a skill was added/edited — reload
            self.refresh()
        msg_words = set(re.findall(r"[a-z0-9]{3,}", message.lower()))
        rows = []
        scored = []
        for skill in self.skills:
            skill_words = set(re.findall(r"[a-z0-9]{3,}", (skill.name + " " + skill.description).lower()))
            terms = msg_words & skill_words
            overlap = len(terms)
            row = {"skill": skill, "terms": sorted(terms), "score": overlap,
                   "matched": overlap >= MATCH_THRESHOLD, "loaded": False, "rank": None}
            rows.append(row)
            if overlap >= MATCH_THRESHOLD:
                scored.append((overlap, row))
        scored.sort(key=lambda pair: -pair[0])
        for rank, (_, row) in enumerate(scored[:max_skills], start=1):
            row.update(loaded=True, rank=rank)
        loaded = [row for _, row in scored[:max_skills]]
        return loaded + [row for row in rows if not row["loaded"]]
