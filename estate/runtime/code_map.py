"""The code map: every module, what it is for, and what it defines.

A workshop turn used to find its way by reading files: 35 reads in one turn on
2026-12-08, and each read made every later step slower, because the model
reads the whole conversation again at each step. The map tells it where to go
before it opens anything.

It is built from the code each workshop turn, never written by hand, so it
cannot go stale:

  module    the path, such as estate/ops/corpus.py
  purpose   the first sentence of the module's docstring
  symbols   its public top-level functions and classes
  tests     the deterministic evals that import it
  lines     its length

`note` gives the turn a compact version, one line per module, and keeps the
full one in <home>/self/self.db (table code_map) for Alfred to query:

    sqlite3 ~/.estate/self/self.db "SELECT * FROM code_map WHERE module LIKE '%corpus%'"

A purpose that self.db's privacy check refuses (a name, an email) is stored
empty there; the prompt still gets it, as it gets AGENTS.md.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import sqlite3
import time
from pathlib import Path

log = logging.getLogger(__name__)

FOLDERS = ("estate", "scripts")
SUITE = Path("evals/deterministic")
PURPOSE_CHARS = 110
CARD_SYMBOLS = 4
WORD = re.compile(r"\w+")
SCHEMA = """
CREATE TABLE IF NOT EXISTS code_map (
    module TEXT PRIMARY KEY,           -- path from the repository root
    purpose TEXT NOT NULL DEFAULT '',
    symbols TEXT NOT NULL DEFAULT '[]',  -- JSON list of public names
    tests TEXT NOT NULL DEFAULT '[]',    -- JSON list of eval files that import it
    lines INTEGER NOT NULL DEFAULT 0,
    built_at TEXT NOT NULL
);
"""


def _purpose(tree: ast.Module) -> str:
    doc = (ast.get_docstring(tree) or "").strip()
    first = " ".join(doc.split("\n\n", 1)[0].split())
    sentence = re.split(r"(?<=[.!?])\s", first, maxsplit=1)[0]
    return sentence if len(sentence) <= PURPOSE_CHARS else sentence[:PURPOSE_CHARS - 1] + "…"


def _symbols(tree: ast.Module) -> list[str]:
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [n.name for n in tree.body if isinstance(n, kinds) and not n.name.startswith("_")]


def _imports(text: str, module: str) -> bool:
    if re.search(rf"\b{re.escape(module)}\b", text):
        return True
    parent, _, name = module.rpartition(".")
    return bool(parent) and re.search(
        rf"from {re.escape(parent)} import [^\n]*\b{re.escape(name)}\b", text) is not None


def build(root: Path) -> list[dict]:
    """One entry per Python module under FOLDERS, sorted by path."""
    root = Path(root)
    tests = {p.name: p.read_text(encoding="utf-8", errors="replace")
             for p in sorted((root / SUITE).glob("test_*.py"))}
    # Both of _imports' patterns end on the module's last name as a whole
    # word, so a test without that word cannot import it. Checking the word
    # first skips nearly every regex: the map took 3.1 s on this repo (187
    # modules against 309 tests) and now takes 0.4 s, and every Fox turn
    # builds it.
    words = {name: set(WORD.findall(text)) for name, text in tests.items()}
    entries = []
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(text)
            except SyntaxError:
                tree = ast.Module(body=[], type_ignores=[])
            module = rel[:-3].replace("/", ".").removesuffix(".__init__")
            last = module.rpartition(".")[2]
            entries.append({"module": rel, "purpose": _purpose(tree), "symbols": _symbols(tree),
                            "tests": [n for n, t in tests.items()
                                      if last in words[n] and _imports(t, module)],
                            "lines": text.count("\n") + 1})
    return entries


INTRO = ("Every module, built from the code at the start of this turn. Go straight "
         "to the file you need; the full map, with tests, is in self.db (code_map).")
FITTED = ("The modules that fit this prompt, built from the code at the start of this "
          "turn. Go straight to the file you need.")
LEFT_OUT = ("- {n:,} modules were left out to fit this prompt. Every one is still in the "
            "repository: read them in full with your tools (Glob, Grep and Read).")


def _line(e: dict, symbols: int) -> str:
    names = ", ".join(e["symbols"][:symbols]) + (", ..." if len(e["symbols"]) > symbols else "")
    return f"- {e['module']}: {e['purpose']}" + (f" [{names}]" if names else "")


def _tokens(chars: int) -> int:
    from estate.ops.manifest import CHARS_PER_TOKEN  # noqa: PLC0415
    return -(-chars // CHARS_PER_TOKEN)


def compact(entries: list[dict], symbols: int = CARD_SYMBOLS, budget: int | None = None) -> str:
    """The prompt's version: one line per module that has something to say,
    naming at most `symbols` of its public names.

    With a `budget` in tokens (Fox's lean prompt, decision 0071), the map is
    cut to fit, counting the newline `note` puts before it: first fewer
    names per module, down to none, then the least central modules (fewest
    evals importing them, then shortest), with a last line saying how many
    were left out. A budget too small for even that gives an empty map."""
    shown = [e for e in entries if e["purpose"] or e["symbols"]]
    head = ["## Code map", "", INTRO if budget is None else FITTED, ""]

    def render(kept: list[dict], names: int, left: int = 0) -> str:
        lines = head + [_line(e, names) for e in kept]
        return "\n".join(lines + ([LEFT_OUT.format(n=left)] if left else [])) + "\n"

    if budget is None:
        return render(shown, symbols)
    for names in range(symbols, -1, -1):
        text = render(shown, names)
        if _tokens(len(text) + 1) <= budget:
            return text
    # names are gone; drop whole lines, least central first, summing lengths
    rank = sorted(range(len(shown)), key=lambda i: (len(shown[i]["tests"]), shown[i]["lines"]))
    sizes = [len(_line(e, 0)) + 1 for e in shown]
    chars = len("\n".join(head)) + 2 + sum(sizes)       # "\n" before and after
    dropped: set[int] = set()
    for i in rank:
        dropped.add(i)
        chars -= sizes[i]
        if _tokens(chars + len(LEFT_OUT.format(n=len(dropped))) + 1) <= budget:
            return render([e for j, e in enumerate(shown) if j not in dropped], 0, len(dropped))
    return ""


def store(home: Path, entries: list[dict]) -> None:
    """Replace the code_map table in <home>/self/self.db with `entries`."""
    from estate.runtime.selfmem import find_private, private_terms  # noqa: PLC0415

    private = private_terms(Path(home))
    path = Path(home) / "self" / "self.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    conn = sqlite3.connect(path, timeout=3)
    try:
        with conn:
            conn.executescript(SCHEMA)
            conn.execute("DELETE FROM code_map")
            conn.executemany(
                "INSERT INTO code_map (module, purpose, symbols, tests, lines, built_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(e["module"], "" if find_private(e["purpose"], private) else e["purpose"],
                  json.dumps(e["symbols"]), json.dumps(e["tests"]), e["lines"], now)
                 for e in entries])
    finally:
        conn.close()


def note(root: Path, home: Path, symbols: int = CARD_SYMBOLS, budget: int | None = None) -> str:
    """The code map for a workshop turn's prompt, kept in self.db as well,
    and cut to `budget` tokens when one is given (see `compact`). A map that
    cannot be built costs the map, never the turn."""
    try:
        entries = build(root)
    except Exception:
        log.exception("the code map could not be built")
        return ""
    try:
        store(home, entries)
    except Exception:
        log.exception("the code map could not be stored in self.db")
    text = compact(entries, symbols, budget)
    return "\n" + text if text else ""
