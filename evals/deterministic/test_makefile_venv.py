"""DETERMINISTIC EVAL: `make` finds a Python in a git worktree.

On 2026-12-10 and 11 Fox's workers ran `make eval-changed` in the pool's
worktrees 21 times and got `make: python: No such file or directory` every
time: a worktree has no .venv of its own and macOS has no bare `python`, so
no worker could run a test. PY in the Makefile now borrows the main
checkout's venv through git's common dir, and falls back to python3.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(not (shutil.which("git") and shutil.which("make")),
                                reason="needs git and make")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})


def _dry_lint(cwd: Path) -> str:
    out = subprocess.run(["make", "-n", "-f", str(REPO / "Makefile"), "lint"], cwd=cwd,
                         check=True, capture_output=True, text=True).stdout
    return out.strip().splitlines()[0]


@pytest.fixture
def main(tmp_path: Path) -> Path:
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README").write_text("x\n")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "first")
    return repo


def _venv(repo: Path) -> Path:
    py = repo / ".venv" / "bin" / "python"
    py.parent.mkdir(parents=True)
    py.write_text("#!/bin/sh\n")
    py.chmod(0o755)
    return py


def test_a_checkout_uses_its_own_venv(main):
    _venv(main)
    assert _dry_lint(main).startswith(".venv/bin/python -m ruff")


def test_a_worktree_borrows_the_main_checkouts_venv(main, tmp_path):
    py = _venv(main)
    _git(main, "worktree", "add", "-q", str(tmp_path / "slice"))
    assert _dry_lint(tmp_path / "slice").startswith(f"{py.resolve()} -m ruff")


def test_without_any_venv_it_falls_back_to_python3(main):
    assert _dry_lint(main).startswith("python3 -m ruff")
