"""An agent's own skill files: the procedure body, read whole (decision 0272).

Each lives at estate/runtime/personas/skills/<agent>/<name>/SKILL.md, with a
short frontmatter block between two "---" lines. load() returns the body
without it, so a rubric or a turn message can carry the procedure word for
word. A missing file raises: a skill a prompt depends on is never silently
left out.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parent / "personas" / "skills"


def _part(value: str) -> str:
    if not value or "/" in value or "\\" in value or ".." in value:
        raise ValueError(f"not a skill name: {value!r}")
    return value


def load(agent: str, name: str) -> str:
    """The body of <agent>/<name>/SKILL.md, without its frontmatter."""
    path = ROOT / _part(agent) / _part(name) / "SKILL.md"
    if not path.is_file():
        raise FileNotFoundError(f"no skill {agent}/{name} at {path}")
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4:]
    return text.strip()
