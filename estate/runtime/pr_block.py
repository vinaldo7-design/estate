"""The "For Mr Nair" block that opens every pull request Fox writes (decision 0273).

Four parts, in order, as Fox's describe-pr skill sets them out:

    What changes for you   what Mr Nair will see, hear or stop doing
    How to try it          numbered steps, each one action
    What could go wrong    the riskiest part, in one sentence
    Undo                   how to take it back

`split` reads the block out of a PR summary, however it is marked up (a
heading, a bold label or a numbered label), and returns the parts and the
rest of the summary. `refusal` names the parts that are missing, so
ship_open_pr can send Fox back with the exact gap. `markdown` writes the block
back in one fixed shape for the PR body.
"""

from __future__ import annotations

import re

HEADING = "For Mr Nair"
PARTS = (
    ("changes", "What changes for you"),
    ("try", "How to try it"),
    ("wrong", "What could go wrong"),
    ("undo", "Undo"),
)
PART_MAX = 600      # characters kept per part, steps included
STEPS_MAX = 10

_MARK = r"(?:\*\*|__)?"
_LEAD = r"^\s*(?:#{1,6}\s*)?(?:\d+[.)]\s*)?" + _MARK + r"\s*"
# A label ends in a stop or colon, a closing bold marker, or the end of the
# line, so "Undo the toggle" in a step is a step, not the Undo label.
_END = r"\s*(?:[.:]\s*" + _MARK + r"|(?:\*\*|__)\s*[.:]?|$)\s*(.*)$"
_LABELS = [(key, re.compile(_LEAD + re.escape(label) + _END, re.IGNORECASE)) for key, label in PARTS]
_BLOCK = re.compile(_LEAD + re.escape(HEADING) + _END, re.IGNORECASE)
_H2 = re.compile(r"^\s*#{1,2}\s+\S")
_STEP = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+")


def _label(line: str) -> tuple[str, str] | None:
    for key, rx in _LABELS:
        if m := rx.match(line):
            return key, m.group(1).strip().strip("*_").strip()
    return None


def split(summary: str) -> tuple[dict, str]:
    """The block's parts as {"changes", "try" (a list of steps), "wrong",
    "undo"}, only those with words, and the summary without the block."""
    found: dict[str, list[str]] = {}
    rest: list[str] = []
    current = None
    for line in str(summary or "").splitlines():
        hit = _label(line)
        if hit:
            current = hit[0]
            found.setdefault(current, [])
            if hit[1]:
                found[current].append(hit[1])
        elif _BLOCK.match(line):
            current = None
        elif current and _H2.match(line):
            current = None   # the next section, Gordon's
            rest.append(line)
        elif current:
            if line.strip():
                found[current].append(line.strip())
        else:
            rest.append(line)
    parts: dict = {}
    for key, lines in found.items():
        if key == "try":
            steps = [_STEP.sub("", s).strip()[:PART_MAX] for s in lines if _STEP.sub("", s).strip()]
            if steps:
                parts[key] = steps[:STEPS_MAX]
        elif text := " ".join(lines).strip()[:PART_MAX]:
            parts[key] = text
    return parts, "\n".join(rest).strip()


def missing(parts: dict) -> list[str]:
    """The labels of the parts `parts` lacks, in order."""
    return [label for key, label in PARTS if not parts.get(key)]


def refusal(summary: str) -> str | None:
    """Why `summary` cannot open a PR, naming each missing part; None when whole."""
    gap = missing(split(summary)[0])
    if not gap:
        return None
    return (f"Refused: the summary must open with the \"{HEADING}\" block. Missing: "
            + ", ".join(f'"{g}"' for g in gap)
            + ". Write all four parts, with \"How to try it\" as numbered steps.")


def markdown(parts: dict) -> str:
    """The block in its one fixed shape, for the top of the PR body."""
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(parts.get("try") or [], 1))
    return (f"## {HEADING}\n\n"
            f"**What changes for you.** {parts.get('changes', '')}\n\n"
            f"**How to try it.**\n\n{steps}\n\n"
            f"**What could go wrong.** {parts.get('wrong', '')}\n\n"
            f"**Undo.** {parts.get('undo', '')}\n")
