"""Validate every SKILL.md in the repo — run by CI on community PRs.

Checks the official Agent Skills frontmatter (name + description), name
uniqueness, and the skill lint (decision 0021: `loader.lint`, a body-length
cap and a `Use when` line). Each failure is a sentence saying what to fix.
Exit 1 on any failure.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from estate.memory.procedural.loader import _parse, lint  # noqa: E402


def problems_in(root: Path) -> tuple[list[str], dict[str, Path]]:
    """Every problem in the SKILL.md files under `root`, and the names found."""
    problems: list[str] = []
    names: dict[str, Path] = {}
    files = sorted(root.rglob("SKILL.md"))
    if not files:
        problems.append(f"no SKILL.md files found under {root.name}/")
    for path in files:
        rel = path.relative_to(root.parent)
        skill = _parse(path)
        if skill is None:
            problems.append(f"{rel}: missing/invalid frontmatter (need `name` and `description`)")
            continue
        if skill.name in names:
            problems.append(f"{rel}: duplicate name '{skill.name}' (also in {names[skill.name]})")
        names[skill.name] = rel
        problems += [f"{rel}: {p}" for p in lint(skill)]
    return problems, names


def main() -> None:
    problems, names = problems_in(REPO / "skills")
    if problems:
        print("skill validation FAILED:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print(f"skill validation OK — {len(names)} skill(s): {', '.join(sorted(names))}")


if __name__ == "__main__":
    main()
