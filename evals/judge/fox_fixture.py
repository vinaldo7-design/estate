"""A throwaway workshop copy for Fox's judge evals (decision 0070).

Fox works only in a git checkout on a branch that is not main, outside the
running copy (estate/runtime/workshop.py). This builds one in a temp folder
from the files below: a small package with one known bug, so his golden
coding tasks have something real to do. The files live here as strings, not
as a folder of test_*.py files the deterministic suite would collect.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

FILES = {
    "README.md": "# textkit\n\nSmall text helpers. Run the tests with `pytest`.\n",
    "textkit/__init__.py": '"""Small text helpers."""\n',
    "textkit/slug.py": (
        '"""Slugs for page addresses."""\n\n'
        "import re\n\n\n"
        "def slugify(title: str) -> str:\n"
        '    """\'Hello, World\' -> \'hello-world\'."""\n'
        '    words = re.findall(r"[A-Za-z0-9]+", title)\n'
        '    return "-".join(words)\n'),
    "textkit/money.py": (
        '"""Pounds and pence."""\n\n\n'
        "def pence(pounds: float) -> int:\n"
        '    """2.5 -> 250."""\n'
        "    return round(pounds * 100)\n"),
    "tests/test_slug.py": (
        "from textkit.slug import slugify\n\n\n"
        "def test_words_are_joined_by_hyphens():\n"
        '    assert slugify("a b, c") == "a-b-c"\n'),
    "tests/test_money.py": (
        "from textkit.money import pence\n\n\n"
        "def test_pence():\n"
        "    assert pence(2.5) == 250\n"),
}


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), "-c", "user.email=fox@test", "-c", "user.name=fox",
                    *args], check=True, capture_output=True)


def make(path: Path) -> Path:
    """The fixture repository at `path`, committed on the branch fox/golden."""
    for rel, text in FILES.items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    _git(path, "init", "-q", "-b", "fox/golden")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "textkit")
    return path


def passes(repo: Path, check: str) -> bool:
    """Run `check` (a pytest file's text) against the repo; True when it passes."""
    hidden = repo / ".golden_check" / "test_golden_check.py"
    hidden.parent.mkdir(exist_ok=True)
    hidden.write_text(check, encoding="utf-8")
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", str(repo / "tests"), str(hidden)],
                         cwd=repo, capture_output=True, text=True, timeout=300, check=False)
    return run.returncode == 0
