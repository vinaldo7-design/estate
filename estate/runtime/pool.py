"""Fox's worktree pool: parallel writers, one per worktree (decision 0080).

Mr Nair decided on 2026-12-10 that Fox may build in parallel. Each parallel
writer gets its own git worktree on its own branch, cut from the tip of
Fox's branch, and holds that worktree's workshop lock while it writes, so
two writers never share a worktree. When every writer has finished, each
branch whose deterministic suite passes in its own worktree is merged back
into Fox's branch, one at a time. A branch whose suite fails, or that does
not merge cleanly, is not merged: its branch stays for Fox to read, and
its worktree is removed.

    pool = Pool(repo)
    results = run_parallel(pool, [{"name": "api", "brief": "..."}, ...], build, test)

Nothing here pushes or merges into main: the merged work is still on Fox's
branch, and only ship.py's path (review, then Mr Nair's mr) takes it further.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from estate.runtime import workshop

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")
WORKERS = 3           # parallel writers at most
SEP = "--"            # Fox's branch, SEP, the writer's name


class Refused(Exception):
    """The pool will not do it; the message says why."""


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=120,
                         check=False)
    if check and out.returncode:
        raise Refused(f"git {' '.join(args)} failed: {(out.stderr or out.stdout).strip()[:300]}")
    return out


class Pool:
    def __init__(self, repo: Path, root: Path | None = None):
        self.repo = Path(repo)
        self.root = Path(root) if root else self.repo.parent / f"{self.repo.name}-pool"

    def base(self) -> str:
        return _git(self.repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    def branch(self, name: str) -> str:
        return f"{self.base()}{SEP}{name}"

    def path(self, name: str) -> Path:
        return self.root / name

    def add(self, name: str) -> Path:
        """A new worktree for writer `name`, on its own branch from Fox's tip."""
        if not NAME.match(name):
            raise Refused(f"'{name}' is not a writer name: lowercase letters, digits and dashes.")
        path = self.path(name)
        if path.exists():
            raise Refused(f"writer {name} already has a worktree at {path}.")
        self.root.mkdir(parents=True, exist_ok=True)
        _git(self.repo, "worktree", "add", "-b", self.branch(name), str(path), "HEAD")
        return path

    def remove(self, name: str, keep_branch: bool = False) -> None:
        path = self.path(name)
        if path.exists():
            _git(self.repo, "worktree", "remove", "--force", str(path), check=False)
        _git(self.repo, "worktree", "prune", check=False)
        if not keep_branch:
            _git(self.repo, "branch", "-D", self.branch(name), check=False)

    def merge_back(self, name: str, test: Callable[[Path], bool]) -> dict:
        """Merge writer `name`'s branch into Fox's branch, only if its own
        suite passes and it merges cleanly. Returns what happened."""
        path, branch = self.path(name), self.branch(name)
        if _git(path, "status", "--porcelain").stdout.strip():
            self.remove(name, keep_branch=True)
            return {"name": name, "merged": False, "branch": branch,
                    "reason": "the writer left uncommitted changes"}
        if not _git(self.repo, "rev-list", f"{self.base()}..{branch}").stdout.strip():
            self.remove(name)
            return {"name": name, "merged": False, "branch": "", "reason": "the writer committed nothing"}
        if not test(path):
            self.remove(name, keep_branch=True)
            return {"name": name, "merged": False, "branch": branch,
                    "reason": "its tests failed, so it was not merged"}
        out = _git(self.repo, "merge", "--no-ff", "--no-edit", branch, check=False)
        if out.returncode:
            _git(self.repo, "merge", "--abort", check=False)
            self.remove(name, keep_branch=True)
            return {"name": name, "merged": False, "branch": branch,
                    "reason": "it did not merge cleanly with the others"}
        self.remove(name)
        return {"name": name, "merged": True, "branch": branch, "reason": ""}


def all_committed(repo: Path) -> None:
    """Refuse to cut worktrees while Fox has uncommitted work (decision 0127).

    A worker's worktree starts from Fox's last commit. On jobs 11 and 13 Fox
    wrote the decision his slices cited and did not commit it; four workers
    looked for it, found nothing and changed nothing, on two tiers each."""
    lines = _git(repo, "status", "--porcelain").stdout.splitlines()
    if lines:
        names = ", ".join(line[3:] for line in lines[:5]) + (" and more" if len(lines) > 5 else "")
        raise Refused(f"Refused: you have uncommitted work ({names}). Workers start from your last "
                      "commit and would not see it. Commit it, then call this again.")


def suite_passes(path: Path) -> bool:
    """The deterministic suite, run in the writer's own worktree."""
    env = {**os.environ, "PYTHONPATH": str(path)}
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
                          "evals/deterministic"], cwd=path, env=env, capture_output=True,
                         text=True, timeout=1800, check=False)
    return out.returncode == 0


def run_parallel(pool: Pool, tasks: list[dict], build: Callable[[Path, dict], None],
                 test: Callable[[Path], bool] = suite_passes, workers: int = WORKERS) -> list[dict]:
    """Build each task in its own worktree at once, then merge back the ones
    that pass, one at a time. `build(path, task)` writes and commits there."""
    if not tasks:
        raise Refused("no tasks to build.")
    names = [t.get("name", "") for t in tasks]
    if len(set(names)) != len(names):
        raise Refused("each parallel task needs its own name: two writers never share a worktree.")
    all_committed(pool.repo)
    paths = {t["name"]: pool.add(t["name"]) for t in tasks}

    def one(task: dict) -> str:
        try:
            with workshop.claim(paths[task["name"]]):   # one writer per worktree
                build(paths[task["name"]], task)
            return ""
        except Exception as exc:
            return f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as ex:
        errors = dict(zip(names, ex.map(one, tasks), strict=True))
    results = []
    for name in names:   # one merge at a time, in the order given
        if errors[name]:
            pool.remove(name, keep_branch=True)
            results.append({"name": name, "merged": False, "branch": pool.branch(name),
                            "reason": f"the writer failed: {errors[name][:200]}"})
        else:
            results.append(pool.merge_back(name, test))
    return results


# ---- Fox's tool ------------------------------------------------------------

WRITER_PROMPT = """You are one of Fox's parallel writers. You work only in this worktree,
on one task. Make the change, add the deterministic eval that pins it, run the
tests it touches, and commit once with a one-line message. Do not push, merge,
or touch another worktree. Report in three lines: what changed, the tests, and
anything unsure. Mr Nair's rules in AGENTS.md hold here too."""


def _usage_row(home: Path, provider: str, model: str, name: str, usage: dict) -> None:
    from estate.ops.tracing import _append_line, _now  # noqa: PLC0415

    row = {"ts": _now(), "provider": provider, "model": model, "kind": "subagent", "turn_id": "",
           "in": usage.get("in", 0), "out": usage.get("out", 0), "agent": "fox",
           "subagent": f"writer:{name}"}
    if usage.get("cached"):
        # the part of "in" read back from the prompt cache, as the tracer's row (decision 0151)
        row["cached"] = int(usage["cached"])
    _append_line(Path(home) / "usage.jsonl", json.dumps(row) + "\n")


def writer(app, home: Path) -> Callable[[Path, dict], None]:
    """build() for run_parallel: one plan-route turn per task, in its own
    worktree, under the workshop's hook, with its tokens in usage.jsonl."""
    from estate.loop import plan_route  # noqa: PLC0415
    from estate.runtime import jobs  # noqa: PLC0415
    from estate.tools.registry import ToolRegistry  # noqa: PLC0415

    def build(path: Path, task: dict) -> None:
        model = jobs.pick_model(task["brief"])

        def notify(kind: str, event: dict) -> None:
            if kind in ("llm", "subagent_llm"):
                _usage_row(home, app.settings.provider, event.get("model") or model,
                           task["name"], event.get("usage") or {})

        result = plan_route.run_turn(
            app.client, model=model, system=WRITER_PROMPT, history=[], user_message=task["brief"],
            tools=ToolRegistry(), max_iterations=workshop.max_turns(), notify=notify,
            hook=workshop.hook(path), cwd=path, builtin=workshop.TOOLS, agents=workshop.AGENTS,
            env=workshop.desk_env(workshop.WORKER_DESK_TOKENS))
        task["reply"] = result.reply
    return build


def tools(app, home: Path, repo: Path, test: Callable[[Path], bool] = suite_passes,
          workers: int = WORKERS):
    """Fox's `build_in_parallel` tool, for his registry beside ship's."""
    from estate.tools.registry import Tool, ToolRegistry  # noqa: PLC0415

    def do(tasks: list | None = None) -> str:
        try:
            results = run_parallel(Pool(repo), list(tasks or []), writer(app, home), test,
                                   workers=workers)
        except Refused as exc:
            return str(exc)
        return "\n".join(f"{r['name']}: merged" if r["merged"] else
                         f"{r['name']}: not merged, {r['reason']}"
                         + (f" (branch {r['branch']})" if r["branch"] else "") for r in results)

    reg = ToolRegistry()
    reg.register(Tool(
        name="build_in_parallel",
        description="Build independent parts at once: each task gets its own worktree and "
                    "writer, and is merged into your branch only if its tests pass. Use for "
                    "parts that touch different files; at most 3 run together.",
        input_schema={"type": "object", "properties": {"tasks": {
            "type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string", "description": "Short, lowercase, dashes: the writer's name."},
                "brief": {"type": "string", "description": "The whole task, with its done-means checks."}},
                "required": ["name", "brief"]}}}, "required": ["tasks"]},
        fn=do))
    return reg
