"""DETERMINISTIC EVAL: no two dashboard scripts declare the same top-level name.

Every script in index.html is a classic script, so they share one global
scope. A top-level `const` or `let` declared in two of them throws
"Identifier has already been declared" in the second, and that whole file
stops running. It happened on 2026-12-08: views/approvals.js declared `LGA`,
which views/ablation.js already had, and the Approvals page went blank while
`node --check` (run on one file at a time) passed both. A top-level
`function` declared twice does not throw, but the later one silently replaces
the earlier, which is worse, so it is caught too.

No node needed: a top-level declaration starts at column 0.
"""

from __future__ import annotations

import pathlib
import re
from collections import defaultdict

STATIC = pathlib.Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
PAGES = ("index.html",)
# Clashes known and left for the owner to decide. The one there was
# (toggleJudge, in compare.js and judgment.js) left with the arenas.
KNOWN: dict[str, list[str]] = {}
SRC = re.compile(r'<script[^>]*\bsrc="/static/([^"]+\.js)"[^>]*>')
TOP = re.compile(r"^(?:const|let|var|class|function\*?|async\s+function)\s+([A-Za-z_$][\w$]*)", re.MULTILINE)


def scripts(page: str) -> list[pathlib.Path]:
    html = (STATIC / page).read_text(encoding="utf-8")
    return [STATIC / rel for rel in SRC.findall(html) if 'type="module"' not in rel]


def clashes(paths: list[pathlib.Path]) -> dict[str, list[str]]:
    seen: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        for name in set(TOP.findall(path.read_text(encoding="utf-8"))):
            seen[name].append(path.relative_to(STATIC).as_posix())
    return {name: files for name, files in seen.items() if len(files) > 1}


def test_the_page_loads_scripts():
    assert len(scripts("index.html")) > 10, "index.html lists no scripts: did the page move?"


def test_no_top_level_name_is_declared_in_two_scripts():
    found = {n: f for n, f in clashes(scripts("index.html")).items() if KNOWN.get(n) != f}
    assert not found, "top-level names declared in more than one dashboard script: " + "; ".join(
        f"{name} in {', '.join(files)}" for name, files in sorted(found.items()))


def test_the_check_catches_the_clash_that_happened(tmp_path):
    a, b = tmp_path / "a.js", tmp_path / "b.js"
    a.write_text("const LGA = {};\n", encoding="utf-8")
    b.write_text("const LGA = {busy: 0};\n", encoding="utf-8")
    seen: dict[str, list[str]] = defaultdict(list)
    for path in (a, b):
        for name in set(TOP.findall(path.read_text(encoding="utf-8"))):
            seen[name].append(path.name)
    assert seen["LGA"] == ["a.js", "b.js"]
