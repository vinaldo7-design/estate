"""What Gordon runs himself before he judges a PR, and the log of his check (decision 0247).

Before decision 0247 Gordon read the diff and Fox's own test counts and ran
nothing. Now the house runs three things for him and hands him the results,
so a verdict rests on what he saw happen, not on what Fox said:

    suite      the deterministic evals at the PR's head, in a clean worktree of
               its own (never Fox's copy), with every failing test named
    trunk      the same suite at the trunk, once per trunk commit (cached), so
               a test already failing there is a note and not Fox's fault
    ci         GitHub's checks on the PR, waited for until they finish, and
               (when one failed) the checks failing on the trunk's head

Each step is written to a log the Builds page and the phone read as it grows
(`note`, `steps`): one JSON line per step under run/checks/job-<id>.jsonl, with
the round it belongs to, what Gordon did and how it came out. Nothing here
judges; review_gate.py decides from these results.

Gordon's own package starts no process (his walls, test_gordon_profile.py).
This module is the house's, as review_gate.py is.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

SUITE = ("evals/deterministic",)
SUITE_TIMEOUT = 1800          # seconds; the whole suite takes a few minutes on the Studio
CI_WAIT, CI_EVERY = 900, 30   # seconds Gordon waits for GitHub's checks, and between looks
OWN_CONTEXT = "gordon/review"  # his own status is not one of the checks he reads
_COUNT = re.compile(r"(\d+) (passed|failed|skipped|errors?)\b")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ---- the log of a check ---------------------------------------------------------

def log_path(home: Path, job_id: int) -> Path:
    return Path(home) / "run" / "checks" / f"job-{int(job_id)}.jsonl"


def note(home: Path, job_id: int, round_: int, step: str, said: str, ok: bool | None = None) -> None:
    """Append one step of Gordon's check. `ok` is True (passed), False (failed)
    or None (under way, or only information)."""
    path = log_path(home, job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": _now(), "round": int(round_), "step": step, "said": str(said)[:2000], "ok": ok}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def steps(home: Path, job_id: int) -> list[dict]:
    """Every step logged for the job, oldest first; none when there is no log."""
    path = log_path(home, job_id)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def last_at(home: Path, job_id: int) -> datetime | None:
    """When the newest step was written, or None."""
    rows = steps(home, job_id)
    try:
        return datetime.fromisoformat(rows[-1]["at"]) if rows else None
    except (KeyError, ValueError):
        return None


# ---- the runs -------------------------------------------------------------------

def _run(argv: list[str], cwd: Path, timeout: int, stderr: bool = True) -> tuple[int, str]:
    """(exit code, output); `stderr` False leaves the error stream out."""
    try:
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, f"{type(exc).__name__}: {exc}"
    return done.returncode, (done.stdout or "") + ((done.stderr or "") if stderr else "")


def parse_suite(out: str) -> dict:
    """{"passed", "failed", "skipped", "failures"} from pytest's -q -rfE output.
    Errors count as failures. The counts come from the last summary line."""
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    summary = next((ln for ln in reversed(out.splitlines()) if _COUNT.search(ln)), "")
    for n, word in _COUNT.findall(summary):
        key = "failed" if word.startswith("error") else word
        counts[key] += int(n)
    failures = sorted({ln.split()[1] for ln in out.splitlines()
                       if ln.startswith(("FAILED ", "ERROR ")) and len(ln.split()) > 1})
    return {**counts, "failures": failures}


def suite_at(repo: Path, ref: str, home: Path, timeout: int = SUITE_TIMEOUT) -> dict | None:
    """The deterministic suite at `ref`, in a throwaway worktree of `repo`.
    None, with nothing left behind, when the worktree or the run fails."""
    path = Path(home) / "run" / "gordon" / f"at-{ref[:12]}"
    _run(["git", "worktree", "remove", "--force", str(path)], Path(repo), 60)
    path.parent.mkdir(parents=True, exist_ok=True)
    code, out = _run(["git", "worktree", "add", "--detach", str(path), ref], Path(repo), 120)
    if code:
        return None
    try:
        start = time.monotonic()
        code, out = _run([sys.executable, "-m", "pytest", *SUITE, "-q", "-rfE", "--no-header",
                          "-p", "no:cacheprovider"], path, timeout)
        found = parse_suite(out)
        if not (found["passed"] or found["failed"]):
            return None     # pytest did not get as far as running tests
        return {**found, "seconds": round(time.monotonic() - start)}
    finally:
        _run(["git", "worktree", "remove", "--force", str(path)], Path(repo), 60)


def trunk_failures(repo: Path, home: Path, base: str, run=suite_at) -> set[str] | None:
    """The tests failing at the trunk now, cached per trunk commit. None when
    the trunk cannot be read or its suite cannot run."""
    _run(["git", "fetch", "-q", "origin", base.split("/", 1)[-1]], Path(repo), 120)
    code, sha = _run(["git", "rev-parse", base], Path(repo), 30, stderr=False)
    sha = sha.strip()
    if code or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return None
    cache = Path(home) / "run" / "gordon" / f"trunk-{sha[:12]}.json"
    if cache.is_file():
        try:
            return set(json.loads(cache.read_text(encoding="utf-8")))
        except ValueError:
            pass
    found = run(Path(repo), sha, Path(home))
    if found is None:
        return None
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(found["failures"]), encoding="utf-8")
    return set(found["failures"])


def ci(repo: Path, pr: int, *, wait: int = CI_WAIT, every: int = CI_EVERY,
       sleep=time.sleep) -> list[dict] | None:
    """GitHub's checks on PR `pr` once none is pending (or `wait` ran out):
    [{"name", "bucket"}], bucket one of pass, fail, pending, skipping, cancel.
    His own gordon/review status is left out. None when gh cannot read them."""
    deadline = time.monotonic() + wait
    while True:
        _, out = _run(["gh", "pr", "checks", str(int(pr)), "--json", "name,bucket"], Path(repo), 60,
                         stderr=False)
        try:
            rows = [r for r in json.loads(out or "[]") if r.get("name") != OWN_CONTEXT]
        except ValueError:
            return None
        if not any(r.get("bucket") == "pending" for r in rows) or time.monotonic() >= deadline:
            return rows
        sleep(every)


def trunk_ci_failures(repo: Path, base: str) -> set[str] | None:
    """The names of the GitHub checks failing on the trunk's head now, so a
    check already red there is not counted against a PR. None when unread."""
    code, sha = _run(["git", "rev-parse", base], Path(repo), 30, stderr=False)
    sha = sha.strip()
    if code or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return None
    code, out = _run(["gh", "api", f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs",
                      "--jq", '[.check_runs[] | select(.conclusion == "failure") | .name]'],
                     Path(repo), 60, stderr=False)
    try:
        return set(json.loads(out or "[]")) if not code else None
    except ValueError:
        return None


class Runner:
    """The three runs, as one object review_gate.py calls; an eval passes a fake."""

    def __init__(self, home: Path, base: str):
        self.home, self.base = Path(home), base

    def suite(self, repo: Path, head: str) -> dict | None:
        return suite_at(repo, head, self.home)

    def trunk(self, repo: Path) -> set[str] | None:
        return trunk_failures(repo, self.home, self.base)

    def ci(self, repo: Path, pr: int) -> list[dict] | None:
        return ci(repo, pr)

    def trunk_ci(self, repo: Path) -> set[str] | None:
        return trunk_ci_failures(repo, self.base)
