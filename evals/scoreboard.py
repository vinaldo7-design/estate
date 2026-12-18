"""Record a whole `make eval` run on Alfred's scoreboard.

evals/conftest.py calls `record` when a pytest session ends. A run counts only
when it is the whole deterministic tier, unfiltered: `pytest -k one_test` says
nothing about the suite, and a row for it would bend the trend. The row goes to
<home>/self/self.db (estate/runtime/selfmem.py), where <home> is the person's
real Alfred home and not the throwaway one the tests use.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "evals" / "deterministic"


def is_whole_suite(args: list[str], cwd: Path, keyword: str = "", markexpr: str = "",
                   collect_only: bool = False, last_failed: bool = False,
                   max_fail: int = 0, suite: Path = SUITE) -> bool:
    """True when pytest was asked for evals/deterministic and nothing narrower."""
    if keyword or markexpr or collect_only or last_failed or max_fail:
        return False
    return len(args) == 1 and "::" not in args[0] and (cwd / args[0]).resolve() == suite.resolve()


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                              timeout=10, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def split_suite(items: list, capability: bool) -> tuple[list, list]:
    """(kept, deselected). Decision 0012: a test marked `capability` is one
    Alfred is expected to fail today. A plain run is the regression suite and
    leaves those out; `--capability` keeps only them."""
    kept, dropped = [], []
    for item in items:
        marked = item.get_closest_marker("capability") is not None
        (kept if marked == capability else dropped).append(item)
    return kept, dropped


def pass_rate(stats: dict) -> str:
    """The line `make eval-capability` ends with."""
    passed = len(stats.get("passed", []))
    total = passed + len(stats.get("failed", [])) + len(stats.get("error", []))
    share = f"{round(100 * passed / total)}%" if total else "no tests"
    return f"capability: {passed} of {total} passed ({share})"


def record(home: Path, stats: dict, duration_s: float, root: Path = ROOT, owner=None,
           suite: str = "regression") -> int:
    """Write one scoreboard row from pytest's own counts. `stats` maps an
    outcome ("passed", "failed", "error", "skipped") to its test ids."""
    from estate.runtime.selfmem import SelfMemory

    failing = [*stats.get("failed", []), *stats.get("error", [])]
    # journal_dir=None: a test run records a score and imports nothing.
    store = SelfMemory(home, journal_dir=None, owner=owner)
    # The flaky list compares a failing test's file with the same file in the
    # next run, so hash this run's failing files and the last run's.
    before = store.eval_runs(1, suite=suite)
    files = {t.split("::", 1)[0] for t in [*failing, *(before[0]["failing"] if before else [])]}
    commit = _git(root, "rev-parse", "--short", "HEAD")
    row = store.record_eval_run(
        passed=len(stats.get("passed", [])), failed=len(failing),
        skipped=len(stats.get("skipped", [])), failing=failing, duration_s=duration_s,
        commit=commit,
        branch=_git(root, "branch", "--show-current"),
        dirty=bool(_git(root, "status", "--porcelain")),
        suite=suite, passing=stats.get("passed", []) if suite == "capability" else (),
        hashes={f: h for f in sorted(files) if (h := file_hash(root / f))})
    # Decision 0014: each test's last result, and the JSON export of them.
    results = {t: "skip" for t in stats.get("skipped", [])}
    results |= {t: "pass" for t in stats.get("passed", [])}
    results |= {t: "fail" for t in failing}
    store.record_test_results(results, commit=commit, suite=suite, replace=True)
    if suite == "regression":
        store.export_scoreboard()
    return row


def file_hash(path: Path) -> str:
    """The first 12 hex characters of the file's SHA-256, or "" when unreadable."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return ""
