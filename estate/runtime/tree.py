"""Fox's build tree: he plans and splits, workers build one slice each (decision 0085).

Fox is the head engineer. He plans a job on Fable and splits it into slices.
Each slice says which files it may touch, what done means and which test
proves it, and no two slices may touch the same file:

    {"name": "api", "files": ["estate/ops/x.py", "evals/deterministic/test_x.py"],
     "done": "GET /api/x lists the rows", "test": "evals/deterministic/test_x.py::test_rows"}

    out = run_tree(Pool(repo), slices, build, test, review, suite)

Each slice is built by a worker in its own worktree from the pool (decision
0080). A worker is its own plan-route turn on one model, so Fox's own turn
never switches model and keeps its prompt cache. A slice's change is taken
only when it stays inside its files, its test passes and the reviewer
approves the diff against the done line. One that fails is rebuilt one tier
up the LADDER; after Opus it goes back to Fox, who decides (decision 0192).

Fox is the only committer: a worker never commits (its hook refuses, and a
commit made anyway is undone), the harness commits each passed slice as Fox,
merges them in the order he listed them, and runs the suite once at the end.
Nothing here pushes: ship.py's review and Mr Nair's mr still stand in front.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from estate.runtime import job_spend, jobs, pool, workshop
from estate.runtime.pool import Refused, _git

HAIKU = "claude-haiku-5-5"
LADDER = (HAIKU, jobs.SONNET, jobs.OPUS)   # weakest first: a failed slice steps up one place; no Fable (decision 0192)
SIZES = {"tiny": HAIKU, "small": jobs.SONNET, "large": jobs.OPUS}
REVIEW_MODEL = jobs.SONNET
REVIEW_TURNS = 30
# A model cascade (Mr Nair, 2026-12-11): every slice starts on Sonnet, a tiny one on
# Haiku, and Opus only when Fox marks it large and says why. A failed slice steps up.
DIFF_CHARS = 60_000                    # of a slice's diff, for the reviewer
EVALS = "evals/deterministic/"
PASSED, MERGED, BACK, UNMERGED = "passed", "merged", "back_to_fox", "not_merged"
NAMES = {HAIKU: "Haiku", jobs.SONNET: "Sonnet", jobs.OPUS: "Opus", jobs.FABLE: "Fable"}


# ---- the split -----------------------------------------------------------------

def _file(raw: str, name: str) -> str:
    path = PurePosixPath(str(raw).strip())
    if not str(raw).strip() or path.is_absolute() or ".." in path.parts or path.as_posix() == ".":
        raise Refused(f"slice {name}: '{raw}' is not a path inside the repo.")
    return path.as_posix()


def covers(files: list[str], path: str) -> bool:
    """Whether `path` is one of `files`, or under a folder among them."""
    return any(path == f or path.startswith(f + "/") for f in files)


def split(slices: list[dict]) -> list[dict]:
    """The slices, checked: each says its files, its done line and its test,
    and no two touch the same file. Refuses anything else, before any worker
    starts."""
    if not slices:
        raise Refused("no slices to build.")
    out: list[dict] = []
    for raw in slices:
        name = str(raw.get("name", ""))
        if not pool.NAME.match(name):
            raise Refused(f"'{name}' is not a slice name: lowercase letters, digits and dashes.")
        if name.endswith("-review"):   # decision 0151: the ledger files a reviewer as <slice>-review
            raise Refused(f"'{name}' is not a slice name: -review is the reviewer's own ending.")
        if any(s["name"] == name for s in out):
            raise Refused(f"each slice needs its own name: two say {name}.")
        done, test, size, why_large = (str(raw.get(k) or "").strip()
                                       for k in ("done", "test", "size", "why_large"))
        if not raw.get("files"):
            raise Refused(f"slice {name} does not say which files it may touch.")
        if not done:
            raise Refused(f"slice {name} does not say what done means.")
        if not test:
            raise Refused(f"slice {name} does not say which test proves it.")
        if not test.startswith(EVALS):
            raise Refused(f"slice {name}: its test must be under {EVALS}.")
        if size and size not in SIZES:
            raise Refused(f"slice {name}: size is one of {', '.join(SIZES)}.")
        if size == "large" and not why_large:
            raise Refused(f"slice {name} is marked large: say in why_large why Sonnet cannot do it.")
        files = [_file(f, name) for f in raw["files"]]
        if not covers(files, test.split("::")[0]):     # or the worker could not write its own test
            raise Refused(f"slice {name}: its test file {test.split('::')[0]} is not among its files.")
        for other in out:
            for f in files:
                if covers(other["files"], f) or any(covers([f], o) for o in other["files"]):
                    raise Refused(f"slices {other['name']} and {name} both touch {f}: "
                                  "give each file to one slice.")
        out.append({"name": name, "files": files, "done": done, "test": test, "size": size,
                    "why_large": why_large, "brief": str(raw.get("brief") or "").strip()})
    return out


def pick(sl: dict) -> str:
    """The model a slice starts on: Sonnet, Haiku for one marked tiny, and
    Opus only for one marked large with a reason. Unmarked size is no longer
    guessed from file counts: that sent most real slices to Opus."""
    if sl.get("size") == "large" and not sl.get("why_large"):
        return jobs.SONNET
    return SIZES.get(sl.get("size") or "small", jobs.SONNET)


def step_up(model: str) -> str | None:
    """The next tier up the ladder, or None after Opus."""
    i = LADDER.index(model) + 1 if model in LADDER else len(LADDER)
    return LADDER[i] if i < len(LADDER) else None


# ---- one slice -------------------------------------------------------------------

# A worker that wrote nothing was stopped by something its brief lacked, not
# by its size (decision 0131): the slice goes back to Fox with what it said.
NOTHING = "the worker changed nothing"


def attempt(path: Path, base: str, sl: dict, model: str, why: str,
            build: Callable, test: Callable, review: Callable) -> tuple[bool, int, str]:
    """One worker's try at a slice, from a clean worktree: (passed, steps,
    why not). On a pass the slice is committed there, by the harness, and
    the third value is what the reviewer left for Fox (decision 0129)."""
    _git(path, "reset", "-q", "--hard", base)
    _git(path, "clean", "-fdq")
    try:
        built = build(path, sl, model, why)
        steps, said = built if isinstance(built, tuple) else (built, "")
        steps = int(steps or 0)
    except Exception as exc:
        return False, 0, f"the worker failed: {type(exc).__name__}: {str(exc)[:200]}"
    _git(path, "reset", "-q", "--soft", base)          # a worker's own commit is undone: only Fox commits
    _git(path, "add", "-A")
    # --no-renames: a file moved in from outside the slice shows as the deletion it is.
    changed = _git(path, "diff", "--cached", "--name-only", "--no-renames", base).stdout.splitlines()
    stray = [f for f in changed if not covers(sl["files"], f)]
    if not changed:
        told = " ".join(str(said).split())[:400]
        return False, steps, NOTHING + (f". It said: {told}" if told else "")
    if stray:
        return False, steps, f"it touched {', '.join(stray[:5])}, outside its files"
    if not test(path, sl):
        return False, steps, f"its test failed ({sl['test']})"
    ok, said = review(path, sl, _git(path, "diff", "--cached", "--no-renames", base).stdout)
    if not ok:
        return False, steps, f"the reviewer refused it: {' '.join(str(said).split())[:300]}"
    _git(path, "commit", "-q", "-m", f"Slice {sl['name']}: {sl['done'][:60]}")
    _git(path, "reset", "-q", "--hard", "HEAD")        # whatever the test run left behind
    _git(path, "clean", "-fdq")
    return True, steps, for_fox(said)                  # on a pass, what the reviewer left for Fox


def _clock() -> str:
    """Now, as a slice record stores it (decision 0151)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _add_tokens(home: Path, rec: dict) -> None:
    """Put the slice's tokens on its record, from the usage ledger (decision
    0151). With no rows, or a read that fails, they stay absent: a build never
    fails for want of a count."""
    try:
        # ended_at is cut to the second and ledger rows are not: read to the end of that second
        end = datetime.fromisoformat(rec["ended_at"]).replace(microsecond=999999)
        spent = job_spend.slice_tokens(home, rec["name"], rec["started_at"], end.isoformat())
        if spent:
            rec.update(tokens_in=spent["in"], tokens_out=spent["out"], tokens_cached=spent["cached"])
    except Exception:
        logging.getLogger(__name__).exception("the tokens of slice %s were not read", rec.get("name"))


def build_one(path: Path, base: str, sl: dict, build: Callable, test: Callable,
              review: Callable) -> dict:
    """Build one slice, stepping up one tier after each failure, except a
    worker that changed nothing: that goes straight back to Fox with what
    the worker said. Returns its record for the job board."""
    model, steps, ups, why, start = pick(sl), 0, 0, "", time.monotonic()
    started_at = _clock()
    while True:
        ok, n, why = attempt(path, base, sl, model, why, build, test, review)
        steps += n
        higher = None if ok or why.startswith(NOTHING) else step_up(model)
        if higher is None:
            break
        model, ups = higher, ups + 1
    return {"name": sl["name"], "files": sl["files"], "done": sl["done"], "test": sl["test"],
            "model": model, "steps": steps, "step_ups": ups, "reason": "" if ok else why,
            "note": why if ok else "", "started_at": started_at, "ended_at": _clock(),
            "minutes": round((time.monotonic() - start) / 60, 2), "verdict": PASSED if ok else BACK}


def run_tree(trees: pool.Pool, slices: list[dict], build: Callable, test: Callable,
             review: Callable, suite: Callable[[Path], bool] = pool.suite_passes,
             workers: int = pool.WORKERS) -> dict:
    """Build every slice at once, each in its own worktree; then merge the
    passed ones into Fox's branch in the order given, and run the suite once.

    `build(path, slice, model, why)` writes there and returns its steps;
    `test(path, slice)` runs the slice's test; `review(path, slice, diff)`
    returns (approved, what the reviewer said). Returns {"slices": one record
    each, in order, "suite": True, False, or None when nothing merged}."""
    slices = split(slices)
    pool.all_committed(trees.repo)                     # a worker sees only what Fox committed
    base = _git(trees.repo, "rev-parse", "HEAD").stdout.strip()
    paths: dict[str, Path] = {}
    try:
        for sl in slices:
            paths[sl["name"]] = trees.add(sl["name"])
    except Refused:
        for name in paths:
            trees.remove(name)
        raise

    def one(sl: dict) -> dict:
        started_at = _clock()
        try:
            with workshop.claim(paths[sl["name"]]):    # one worker per worktree
                return build_one(paths[sl["name"]], base, sl, build, test, review)
        except Exception as exc:
            return {"name": sl["name"], "files": sl["files"], "done": sl["done"], "test": sl["test"],
                    "model": pick(sl), "steps": 0, "step_ups": 0, "minutes": 0.0, "verdict": BACK,
                    "reason": f"{type(exc).__name__}: {str(exc)[:200]}",
                    "started_at": started_at, "ended_at": _clock()}

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(slices)))) as ex:
        records = list(ex.map(one, slices))
    for rec in records:                                # Fox merges, one at a time, in his order
        if rec["verdict"] != PASSED:
            trees.remove(rec["name"])                  # nothing was committed there
            continue
        try:
            merged = trees.merge_back(rec["name"], lambda _path: True)   # its own test already passed
        except Exception as exc:                       # git itself failed: keep the branch, go on
            trees.remove(rec["name"], keep_branch=True)
            merged = {"merged": False, "branch": trees.branch(rec["name"]),
                      "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
        rec["verdict"] = MERGED if merged["merged"] else UNMERGED
        if not merged["merged"]:
            rec["reason"] = f"{merged['reason']} (branch {merged['branch']})"
    passed = None
    if any(r["verdict"] == MERGED for r in records):
        try:
            passed = bool(suite(trees.repo))
        except Exception:                              # a suite that cannot finish did not pass
            passed = False
    return {"slices": records, "suite": passed}


def report(out: dict) -> str:
    """What the tree did, a line per slice, for Fox to read."""
    lines = []
    for r in out["slices"]:
        ups = f" after {r['step_ups']} step-up{'s' if r['step_ups'] != 1 else ''}" if r["step_ups"] else ""
        ran = f"on {NAMES.get(r['model'], r['model'])}{ups}, {r['steps']} steps, {r['minutes']} min"
        if r["verdict"] == MERGED:
            lines.append(f"{r['name']}: merged, {ran}"
                         + (f". The reviewer left you this to fix: {r['note']}" if r.get("note") else ""))
        elif r["verdict"] == BACK:
            lines.append(f"{r['name']}: back to you, {ran}. Last failure: {r['reason']}")
        else:
            lines.append(f"{r['name']}: not merged, {r['reason']}")
    suite = {True: "passed", False: "FAILED, so read it before you go on", None: "not run, nothing merged"}
    lines.append(f"Suite after the merges: {suite[out['suite']]}.")
    return "\n".join(lines)


# ---- the real worker, test and reviewer -------------------------------------------------

# What the hook refuses, said up front (decision 0128). On 10 and 11 December
# 91 of a worker's 1,345 tool calls were refused for one of these, and each
# refusal is a model call that reads the whole desk again.
WORKSHOP_RULES = """The workshop's hook refuses anything else, so do not try it:
- Bash runs only: """ + workshop.bash_allowed(without=("git add", "git commit")) + """.
  One command at a time: no pipes, no chaining with ; or &&, no redirects.
  No git -C, and no git branch, checkout or stash.
- Use Read, Glob and Grep to look around, not cat, head, grep or find in Bash.
- Every path stays inside this worktree. Use paths relative to it. A file
  your slice names that is not here does not exist for you: say so in your
  report and stop, do not look for it elsewhere."""

WORKER_PROMPT = """You are one of Fox's workers. You build one slice of a job, in this
worktree only. Change only the files the slice names. Write the test it names
and make it pass. Do not commit, push or merge: Mr Fox is the only committer,
and he takes your change as it stands when you stop. Report in three lines:
what changed, the test's result, and anything unsure. Mr Nair's rules in
AGENTS.md hold here too.

""" + WORKSHOP_RULES

REVIEW_PROMPT = """You review one slice of a build for Fox, before he commits it. You are
given the slice's done line, the files it may touch and its diff. Read the
files and their callers if you need to. You cannot edit. Answer with APPROVE
or REJECT as the first word, then at most three lines of why: approve only if
the diff does what the done line says, with a test that pins it, and breaks
no rule in AGENTS.md.

The worker could change only the files the slice names. A fault that can only
be put right in another file (a doc elsewhere the change makes false, a route
or caller in a file another slice owns) is Mr Fox's to fix when he merges, not
the worker's: do not REJECT for it. APPROVE if the slice's own files are
right, and name each such fault on its own line starting FOR FOX: with the
file and what it needs."""

FOR_FOX = "FOR FOX:"


def for_fox(said: str) -> str:
    """What an approving reviewer left for Fox: its FOR FOX lines, joined."""
    notes = [line.split(FOR_FOX, 1)[1].strip() for line in str(said).splitlines() if FOR_FOX in line]
    return "; ".join(n for n in notes if n)[:600]


def _deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def worker_hook(path: Path, files: list[str]):
    """The workshop's hook for a worker, with two more refusals: a commit,
    and an Edit or Write outside the slice's files."""
    inner, root = workshop.hook(Path(path)), Path(path).resolve()

    async def run(input_data: dict, tool_use_id, context) -> dict:
        name, args = input_data.get("tool_name", ""), input_data.get("tool_input") or {}
        if name == "Bash" and str(args.get("command", "")).split()[:2] == ["git", "commit"]:
            return _deny("Bash refused: a worker does not commit. Mr Fox is the only committer; "
                         "leave the change as it stands.")
        if name in workshop.WRITES:
            for key in workshop.PATH_KEYS:
                target = Path(str(args.get(key) or ""))
                target = (target if target.is_absolute() else root / target).resolve()
                if args.get(key) and target.is_relative_to(root) and not covers(
                        files, target.relative_to(root).as_posix()):
                    return _deny(f"{name} refused: {args[key]} is outside this slice's files "
                                 f"({', '.join(files)}).")
        return await inner(input_data, tool_use_id, context)
    return run


def slice_brief(sl: dict, why: str = "") -> str:
    """What a worker is told: the slice, and why the tier below failed."""
    parts = [f"Slice {sl['name']}.", f"Done means: {sl['done']}",
             f"The test that proves it: {sl['test']}",
             "You may touch only: " + ", ".join(sl["files"])]
    if sl.get("brief"):
        parts.append(sl["brief"])
    if why:
        parts.append(f"An earlier try at this slice was not taken: {why}. Start from a clean copy.")
    return "\n".join(parts)


def _turn(app, home: Path, name: str, model: str, **kwargs):
    from estate.loop import plan_route  # noqa: PLC0415
    from estate.ops import observability, tracing  # noqa: PLC0415
    from estate.tools.registry import ToolRegistry  # noqa: PLC0415

    job = _on_bench(home)
    job_id = job["id"] if job else None

    def notify(kind: str, event: dict) -> None:
        if kind in ("llm", "subagent_llm"):
            pool._usage_row(home, app.settings.provider, event.get("model") or model, name,
                            event.get("usage") or {})
        # Every step a worker or reviewer takes goes to the trace under its job
        # and slice, so the Traces page shows it and recipes and the
        # retrospective can read it (Mr Nair, 2026-12-11).
        if kind in ("tool", "llm"):
            try:
                line = (observability.trace_record(event, turn_id="") if kind == "tool"
                        else {"model": event.get("model") or model, "usage": event.get("usage") or {}})
                tracing.append(home, kind, {**line, "agent": "fox", "worker": name, "job": job_id})
            except Exception:
                logging.getLogger(__name__).exception("a worker step of %s was not traced", name)

    return plan_route.run_turn(app.client, model=model, history=[], tools=ToolRegistry(),
                               notify=notify, env=workshop.desk_env(workshop.WORKER_DESK_TOKENS), **kwargs)


def worker(app, home: Path) -> Callable[[Path, dict, str, str], int]:
    """build() for run_tree: one plan-route turn on one model, in the slice's
    worktree, under the worker's hook. Returns the steps it took."""
    def build(path: Path, sl: dict, model: str, why: str) -> tuple[int, str]:
        result = _turn(app, home, sl["name"], model, system=WORKER_PROMPT,
                       user_message=slice_brief(sl, why), max_iterations=workshop.max_turns(),
                       hook=worker_hook(path, sl["files"]), cwd=path, builtin=workshop.TOOLS,
                       agents=workshop.AGENTS)
        return result.iterations, result.reply      # the reply is kept for a worker that changed nothing
    return build


def verdict(reply: str) -> tuple[bool, str]:
    """The reviewer's answer: approved only when its first word is APPROVE."""
    words = reply.split()
    return bool(words) and words[0].strip(".,:*").upper() == "APPROVE", reply.strip()


def reviewer(app, home: Path) -> Callable[[Path, dict, str], tuple[bool, str]]:
    """review() for run_tree: a read-only plan-route turn that checks the
    slice's diff against its done line."""
    def review(path: Path, sl: dict, diff: str) -> tuple[bool, str]:
        message = (f"Done line: {sl['done']}\nIts test: {sl['test']}\n"
                   f"Files it may touch: {', '.join(sl['files'])}\n\nThe diff:\n{diff[:DIFF_CHARS]}")
        result = _turn(app, home, f"{sl['name']}-review", REVIEW_MODEL, system=REVIEW_PROMPT,
                       user_message=message, max_iterations=REVIEW_TURNS, hook=workshop.hook(Path(path)),
                       cwd=path, builtin=workshop.READ_ONLY)
        return verdict(result.reply)
    return review


def slice_test(path: Path, sl: dict) -> bool:
    """The slice's own test, run in its worktree."""
    import os  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    import sys  # noqa: PLC0415

    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", sl["test"]],
                         cwd=path, env={**os.environ, "PYTHONPATH": str(path)}, capture_output=True,
                         text=True, timeout=900, check=False)
    return out.returncode == 0


# ---- Fox's tool ------------------------------------------------------------------------

def _on_bench(home: Path, job: int | None = None) -> dict | None:
    from estate.db import connect  # noqa: PLC0415

    if not (Path(home) / "state.db").is_file():
        return None
    conn = connect(Path(home))
    try:
        return jobs.get(conn, job) if job is not None else jobs.running(conn)
    finally:
        conn.close()


def tools(app, home: Path, repo: Path, suite: Callable[[Path], bool] = pool.suite_passes,
          job: int | None = None, workers: int = pool.WORKERS):
    """Fox's `build_slices` tool, for his registry beside build_in_parallel."""
    from estate.db import connect  # noqa: PLC0415
    from estate.loop import plan_route  # noqa: PLC0415
    from estate.tools.registry import Tool, ToolRegistry  # noqa: PLC0415

    def do(slices: list | None = None) -> str:
        if app.settings.provider != plan_route.PROVIDER:
            return "Refused: slices are built on the Claude plan only, never on the API."
        bench = _on_bench(home, job)
        if bench and bench["model"] not in (jobs.OPUS, jobs.FABLE):
            return (f"Refused: a job is split into slices on Opus or Fable, and job {bench['id']} runs on "
                    f"{NAMES.get(bench['model'], bench['model'])}. Build it yourself, or ask Mr Nair to "
                    "queue it again as a job to plan.")
        try:
            checked = split(list(slices or []))        # refused here, before any worktree is cut
            out = run_tree(pool.Pool(repo), checked, worker(app, home), slice_test,
                           reviewer(app, home), suite, workers=workers)
        except Refused as exc:
            return str(exc)
        if bench:
            conn = connect(Path(home))
            try:
                for rec in out["slices"]:
                    _add_tokens(home, rec)
                    jobs.record_slice(conn, bench["id"], rec)
            finally:
                conn.close()
        return report(out)

    text = {"type": "string"}
    reg = ToolRegistry()
    reg.register(Tool(
        name="build_slices",
        description="Split the job on your bench into slices and have a worker build each in its own "
                    "worktree. Each slice names its files, its done line and the test that proves "
                    "it; no two slices may touch the same file. A reviewer checks each diff. You "
                    "commit and merge the passed ones in the order given, and the suite runs once. "
                    "A failed slice is retried one model tier up, then comes back to you.",
        input_schema={"type": "object", "properties": {"slices": {
            "type": "array", "items": {"type": "object", "properties": {
                "name": {**text, "description": "Short, lowercase, dashes."},
                "files": {"type": "array", "items": text,
                          "description": "Paths in the repo this slice alone may touch."},
                "done": {**text, "description": "What done means, in a sentence."},
                "test": {**text, "description": "evals/deterministic/test_x.py::test_name"},
                "brief": {**text, "description": "Anything more the worker needs."},
                "size": {**text, "enum": list(SIZES), "description":
                         "Sets the first model: tiny Haiku, small (the default) Sonnet, large Opus."},
                "why_large": {**text, "description":
                              "Required with size large: why Sonnet cannot do this slice."}},
                "required": ["name", "files", "done", "test"]}}}, "required": ["slices"]},
        fn=do))
    return reg
