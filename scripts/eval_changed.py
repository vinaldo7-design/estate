"""Run only the deterministic evals that the current change touches.

    make eval-changed

The full `make eval` takes about a minute. A workshop turn that runs it
after every edit spends most of its time waiting (2026-12-08: six full runs
in one 150-step turn). This runs a narrower set while you iterate; run the
full `make eval` once before each commit.

A test is picked when any of these is true:

  1. the test file itself changed
  2. its name holds the changed module's name: estate/ops/corpus.py picks
     test_corpus.py, test_corpus_export.py and test_corpus_tags.py
  3. it imports the changed module: `estate.ops.corpus` or
     `from estate.ops import corpus`
  4. it names the changed file: a path such as `estate/ops/static/js/render.js`,
     or, for a file that is not Python, its bare name, such as `render.js`

"Changed" means the work not yet committed, untracked files included: the
edits you are iterating on. With nothing uncommitted it is the last commit.
`make eval-changed SINCE=main` widens it to everything since a ref. A change to something every test
depends on (evals/conftest.py, evals/helpers.py, pyproject.toml, uv.lock,
Makefile) runs the whole suite. Standard library only.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = Path("evals/deterministic")
EVERYTHING = ("evals/conftest.py", "evals/helpers.py", "pyproject.toml", "uv.lock", "Makefile")
NO_TESTS = 5   # pytest's exit code when it ran no test
ALWAYS = ("test_rulebook.py",)   # fast, and it checks the docs and rulebook every change touches


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                              timeout=20, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def changed_files(root: Path = ROOT, since: str = "HEAD") -> list[str]:
    """Paths that differ from `since`, committed or not, untracked included.
    With nothing uncommitted, the last commit is what changed."""
    names = set(_git(root, "diff", "--name-only", since).split())
    names |= set(_git(root, "ls-files", "--others", "--exclude-standard").split())
    if not names and since == "HEAD":
        names = set(_git(root, "diff", "--name-only", "HEAD~1", "HEAD").split())
    return sorted(names)


def _module(path: str) -> str | None:
    """estate/ops/corpus.py is estate.ops.corpus; anything else is None."""
    if not path.endswith(".py") or not path.startswith(("estate/", "evals/", "scripts/")):
        return None
    dotted = path[:-3].replace("/", ".")
    return dotted.removesuffix(".__init__")


def _mentions(text: str, path: str) -> bool:
    """Rules 3 and 4: the test imports the module or names the file."""
    if path in text:
        return True
    module = _module(path)
    if module is None:
        return Path(path).name in text
    if re.search(rf"\b{re.escape(module)}\b", text):
        return True
    parent, _, name = module.rpartition(".")
    return bool(parent) and re.search(
        rf"from {re.escape(parent)} import [^\n]*\b{re.escape(name)}\b", text) is not None


def select(changed: list[str], suite: Path) -> list[Path] | None:
    """The tests to run, or None for the whole suite."""
    if any(c in EVERYTHING for c in changed):
        return None
    tests = sorted(suite.glob("test_*.py"))
    picked = []
    for test in tests:
        rel = test.relative_to(suite.parents[1]).as_posix()   # evals/deterministic/test_x.py
        text = test.read_text(encoding="utf-8", errors="replace")
        for path in changed:
            stem = Path(path).stem
            if (rel == path or test.name in ALWAYS
                    or (path.endswith(".py") and stem not in ("__init__", "__main__")
                        and re.search(rf"(^|_){re.escape(stem)}(_|$)", test.stem))
                    or _mentions(text, path)):
                picked.append(test)
                break
    return picked


def main(argv: list[str]) -> int:
    since = os.environ.get("SINCE") or "HEAD"
    changed = changed_files(ROOT, since)
    if not changed:
        print(f"eval-changed: nothing differs from {since}, so there is nothing to run.")
        return 0
    picked = select(changed, ROOT / SUITE)
    if picked is None:
        print("eval-changed: a file every test depends on changed, so this runs the whole suite.", flush=True)
        args = [str(SUITE)]
    else:
        print(f"eval-changed: {len(changed)} changed files pick {len(picked)} test files. "
              "Run the full `make eval` once before you commit.", flush=True)
        args = [str(p.relative_to(ROOT)) for p in picked]
    code = subprocess.run([sys.executable, "-m", "pytest", "-q", *args, *argv[1:]],
                          cwd=ROOT, check=False).returncode
    if code == NO_TESTS:
        # Every picked test is a capability test, which the regression suite
        # leaves out (decision 0012). Nothing ran, so nothing failed.
        print("eval-changed: every picked test is a capability test; `make eval-capability` runs those.")
        return 0
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
