"""Fox's build tree (decision 0085), offline, with stub workers: the split
refuses overlapping files; each subtask runs on one model; a failed slice
steps up exactly one tier; Fox is the only committer; slices merge in order;
and each slice is a row on the job board, shown on the Builds page."""
from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.loop import plan_route
from estate.ops import dashboard
from estate.runtime import jobs, pool, tree

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "fox"
    r.mkdir()
    _git(r, "init", "-q", "-b", "fox-branch")
    _git(r, "config", "user.email", "fox@example.test")
    _git(r, "config", "user.name", "Fox")
    (r / "a.txt").write_text("a\n")
    _git(r, "add", ".")
    _git(r, "commit", "-qm", "start")
    return r


def _slice(name, files=None, **extra):
    test = f"evals/deterministic/test_{name}.py"
    return {"name": name, "files": [*(files or [f"{name}.txt"]), test], "done": f"{name} is written",
            "test": f"{test}::test_it", **extra}


def _write(path, sl, model, why):
    (path / sl["files"][0]).write_text(model)
    return 4


def _yes(path, sl, diff=""):
    return (True, "APPROVE") if diff else True


def _run(repo, tmp_path, slices, build=_write, test=_yes, review=_yes, suite=lambda path: True):
    return tree.run_tree(pool.Pool(repo, tmp_path / "pool"), slices, build, test, review, suite)


# ---- the split -----------------------------------------------------------------

def test_the_split_refuses_overlapping_files():
    with pytest.raises(tree.Refused, match="both touch estate/x.py"):
        tree.split([_slice("a", ["estate/x.py"]), _slice("b", ["./estate/x.py", "b.txt"])])
    with pytest.raises(tree.Refused, match="both touch"):     # a folder holds every file under it
        tree.split([_slice("a", ["estate/ops/"]), _slice("b", ["estate/ops/dashboard.py"])])
    assert [s["name"] for s in tree.split([_slice("a", ["estate/x.py"]), _slice("b", ["estate/xy.py"])])] == ["a", "b"]


def test_a_slice_says_its_files_its_done_line_and_its_test():
    for missing in ("files", "done", "test"):
        bad = _slice("a")
        bad[missing] = [] if missing == "files" else ""
        with pytest.raises(tree.Refused, match=missing):
            tree.split([bad])
    with pytest.raises(tree.Refused, match="evals/deterministic"):
        tree.split([_slice("a", test="evals/judge/test_a.py::test_it")])
    with pytest.raises(tree.Refused, match="not among its files"):   # the worker must be able to write it
        tree.split([{**_slice("a"), "files": ["a.txt"]}])
    with pytest.raises(tree.Refused, match="inside the repo"):
        tree.split([_slice("a", ["../outside.py"])])
    with pytest.raises(tree.Refused, match="own name"):
        tree.split([_slice("a"), _slice("a", ["other.txt"])])
    with pytest.raises(tree.Refused, match="no slices"):
        tree.split([])


# ---- one model per subtask ------------------------------------------------------

def test_each_subtask_runs_on_one_model_picked_by_slice_size(repo, tmp_path):
    seen = []

    def build(path, sl, model, why):
        seen.append((sl["name"], model))
        return _write(path, sl, model, why)

    # A model cascade (Mr Nair, 2026-12-11): many files alone no longer mean Opus;
    # only a slice marked large with a reason does.
    many = _slice("many", ["m1.txt", "m2.txt", "m3.txt"])
    big = _slice("big", ["big.txt"], size="large", why_large="a new lock across two threads")
    out = _run(repo, tmp_path, [_slice("small"), big, _slice("tiny", size="tiny"), many], build=build)
    assert sorted(seen) == [("big", jobs.OPUS), ("many", jobs.SONNET), ("small", jobs.SONNET),
                            ("tiny", tree.HAIKU)]
    assert [(r["name"], r["model"], r["step_ups"]) for r in out["slices"]] == [
        ("small", jobs.SONNET, 0), ("big", jobs.OPUS, 0), ("tiny", tree.HAIKU, 0),
        ("many", jobs.SONNET, 0)]
    with pytest.raises(tree.Refused, match="why_large"):
        tree.split([_slice("x", size="large")])


def test_a_worker_is_one_plan_turn_on_the_model_it_was_given(tmp_path, monkeypatch):
    calls = []

    def run_turn(client, **kw):
        calls.append(kw)
        return SimpleNamespace(reply="APPROVE, it does what the line says.", iterations=7)

    monkeypatch.setattr(plan_route, "run_turn", run_turn)
    app = SimpleNamespace(client=object(), settings=SimpleNamespace(provider=plan_route.PROVIDER))
    sl = tree.split([_slice("api")])[0]
    assert tree.worker(app, tmp_path)(tmp_path, sl, jobs.SONNET, "its test failed") == (
        7, "APPROVE, it does what the line says.")       # its steps, and what it said
    (call,) = calls                                      # one turn, one model, never switched
    assert call["model"] == jobs.SONNET and call["cwd"] == tmp_path
    assert "api.txt" in call["user_message"] and "its test failed" in call["user_message"]
    assert tree.reviewer(app, tmp_path)(tmp_path, sl, "+a line")[0] is True
    assert calls[1]["model"] == tree.REVIEW_MODEL and calls[1]["builtin"] == ("Read", "Grep", "Glob")
    assert "+a line" in calls[1]["user_message"] and sl["done"] in calls[1]["user_message"]


def test_the_reviewers_first_word_is_the_verdict():
    assert tree.verdict("APPROVE\nThe diff does it.")[0] is True
    assert tree.verdict("\nReject: the test is missing.")[0] is False
    assert tree.verdict("It looks fine to me, I would approve.")[0] is False


# ---- one tier up -----------------------------------------------------------------

def test_a_failed_slice_steps_up_exactly_one_tier(repo, tmp_path):
    seen = []

    def build(path, sl, model, why):
        seen.append((model, why))
        return _write(path, sl, model, why)

    def test(path, sl):                                   # Haiku's work fails its test
        return (path / "a1.txt").read_text() != tree.HAIKU

    def review(path, sl, diff):                           # the reviewer refuses Sonnet's
        return (jobs.SONNET not in diff, "REJECT: not what the line says")

    out = _run(repo, tmp_path, [_slice("a1", size="tiny")], build=build, test=test, review=review)
    assert [m for m, _ in seen] == [tree.HAIKU, jobs.SONNET, jobs.OPUS]
    assert seen[0][1] == "" and "test failed" in seen[1][1] and "reviewer refused" in seen[2][1]
    (rec,) = out["slices"]
    assert (rec["model"], rec["step_ups"], rec["steps"], rec["verdict"]) == (jobs.OPUS, 2, 12, tree.MERGED)
    assert (repo / "a1.txt").read_text() == jobs.OPUS
    assert [tree.step_up(m) for m in tree.LADDER] == [jobs.SONNET, jobs.OPUS, None]
    assert jobs.FABLE not in tree.LADDER                 # decision 0192


def test_after_opus_fails_the_slice_goes_back_to_fox(repo, tmp_path):
    seen, suites = [], []

    def build(path, sl, model, why):
        seen.append(model)
        return _write(path, sl, model, why)

    out = _run(repo, tmp_path, [_slice("hard", size="tiny")], build=build, test=lambda path, sl: False,
               suite=suites.append)
    assert tuple(seen) == tree.LADDER                     # each tier once, then no further
    (rec,) = out["slices"]
    assert rec["verdict"] == tree.BACK and rec["model"] == jobs.OPUS and rec["step_ups"] == 2
    assert not (repo / "hard.txt").exists() and out["suite"] is None and suites == []
    assert not (tmp_path / "pool" / "hard").exists()
    assert "back to you" in tree.report(out)


def test_a_slice_that_strays_outside_its_files_is_not_taken(repo, tmp_path):
    def build(path, sl, model, why):
        (path / "elsewhere.txt").write_text("stray")
        return _write(path, sl, model, why)

    out = _run(repo, tmp_path, [_slice("s", size="large", why_large="test")], build=build)
    assert out["slices"][0]["verdict"] == tree.BACK
    assert "elsewhere.txt" in out["slices"][0]["reason"] and not (repo / "elsewhere.txt").exists()

    def move(path, sl, model, why):                       # a rename would hide the deletion of a.txt
        _git(path, "mv", "a.txt", sl["files"][0])
        return 1

    out = _run(repo, tmp_path, [_slice("m", size="large", why_large="test")], build=move)
    assert out["slices"][0]["verdict"] == tree.BACK and "a.txt" in out["slices"][0]["reason"]
    assert (repo / "a.txt").exists()


def test_a_suite_that_cannot_finish_still_leaves_the_report(repo, tmp_path):
    def suite(path):
        raise TimeoutError("the suite hung")

    out = _run(repo, tmp_path, [_slice("ok")], suite=suite)
    assert out["slices"][0]["verdict"] == tree.MERGED and out["suite"] is False
    assert "FAILED" in tree.report(out)


# ---- Fox is the only committer ------------------------------------------------------

def test_fox_is_the_only_committer(repo, tmp_path):
    base = _git(repo, "rev-parse", "HEAD").strip()

    def build(path, sl, model, why):
        _write(path, sl, model, why)
        if sl["name"] == "rogue":                         # a worker that commits anyway
            _git(path, "add", ".")
            _git(path, "-c", "user.name=Worker", "-c", "user.email=w@example.test", "commit", "-qm", "mine")
        return 1

    out = _run(repo, tmp_path, [_slice("rogue"), _slice("tame")], build=build)
    assert [r["verdict"] for r in out["slices"]] == [tree.MERGED, tree.MERGED]
    people = set(_git(repo, "log", "--format=%an|%cn", f"{base}..HEAD").split())
    assert people == {"Fox|Fox"}
    assert "mine" not in _git(repo, "log", "--format=%s", f"{base}..HEAD")


def test_a_workers_hook_refuses_a_commit_and_a_write_outside_its_files(tmp_path):
    hook = tree.worker_hook(tmp_path, ["estate/x.py", "evals/deterministic"])

    def ask(name, **args):
        out = asyncio.run(hook({"tool_name": name, "tool_input": args}, "id", None))
        return out.get("hookSpecificOutput", {}).get("permissionDecisionReason", "")

    assert "only committer" in ask("Bash", command="git commit -m mine")
    assert "outside this slice" in ask("Edit", file_path="estate/y.py")
    assert "outside this slice" in ask("Write", file_path=str(tmp_path / "docs" / "z.md"))
    assert ask("Edit", file_path="estate/x.py") == ""
    assert ask("Write", file_path=str(tmp_path / "evals" / "deterministic" / "test_x.py")) == ""
    assert ask("Bash", command="git status") == ""
    loop = tree.worker_hook(tmp_path, ["estate/loop"])                    # the workshop's rules still hold
    out = asyncio.run(loop({"tool_name": "Edit", "tool_input": {"file_path": "estate/loop/agent.py"}}, "id", None))
    assert "protected" in out["hookSpecificOutput"]["permissionDecisionReason"]


# ---- merged in order, one suite ------------------------------------------------------

def test_slices_merge_in_order_and_the_suite_runs_once_at_the_end(repo, tmp_path):
    suites = []

    def build(path, sl, model, why):
        time.sleep({"one": 0.3, "two": 0.1, "three": 0.0}[sl["name"]])    # the first finishes last
        return _write(path, sl, model, why)

    def suite(path):
        suites.append(sorted(p.name for p in Path(path).glob("*.txt")))
        return True

    out = _run(repo, tmp_path, [_slice("one"), _slice("two"), _slice("three")], build=build, suite=suite)
    merges = _git(repo, "log", "--merges", "--reverse", "--format=%s").splitlines()
    assert [m.split("--")[1].split("'")[0] for m in merges] == ["one", "two", "three"]
    assert suites == [["a.txt", "one.txt", "three.txt", "two.txt"]] and out["suite"] is True
    assert "Suite after the merges: passed" in tree.report(out)
    assert "fox-branch--" not in _git(repo, "branch")     # no worktree or branch left behind


# ---- the job board and the Builds page ------------------------------------------------

def test_each_slice_is_a_row_on_the_job_board_and_the_builds_page(repo, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    conn = connect(home)
    job = jobs.create(conn, "Build the tree in slices", model=jobs.FABLE)
    jobs.move(conn, job, jobs.BUILDING)
    out = _run(repo, tmp_path, [_slice("api", size="tiny"), _slice("web")],
               test=lambda path, sl: sl["name"] != "api" or (path / "api.txt").read_text() != tree.HAIKU)
    for rec in out["slices"]:
        jobs.record_slice(conn, job, rec)
    rows = jobs.slices(conn, job)
    conn.close()
    assert [(r["name"], r["model"], r["steps"], r["step_ups"], r["verdict"]) for r in rows] == [
        ("api", jobs.SONNET, 8, 1, tree.MERGED), ("web", jobs.SONNET, 4, 0, tree.MERGED)]
    assert rows[0]["files"] == ["api.txt", "evals/deterministic/test_api.py"] and rows[0]["minutes"] >= 0
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    (shown,) = dashboard.builds_data()["jobs"]
    assert [s["name"] for s in shown["slices"]] == ["api", "web"]
    js = (STATIC / "views" / "builds.js").read_text()
    assert "bdSlices(j.slices" in js and "s.step_ups" in js and "s.minutes" in js and "s.verdict" in js
    assert "claude-haiku-5-5" in js.split("const BD_MODEL")[1].split("};")[0]


def test_fox_plans_on_opus_or_fable_and_only_on_the_plan(repo, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    assert jobs.pick_model("Split this into slices and build them.") == jobs.OPUS
    app = SimpleNamespace(client=object(), settings=SimpleNamespace(provider="anthropic"))
    monkeypatch.setattr(tree, "run_tree", lambda *a, **k: pytest.fail("no worker may start"))
    tool = tree.tools(app, home, repo).get("build_slices")
    assert "plan" in tool.fn(slices=[_slice("a")]) and "Refused" in tool.fn(slices=[_slice("a")])
    app.settings.provider = plan_route.PROVIDER
    conn = connect(home)
    jobs.move(conn, jobs.create(conn, "Fix a typo", model=jobs.SONNET), jobs.BUILDING)
    conn.close()
    assert "Opus or Fable" in tool.fn(slices=[_slice("a")])
    assert "both touch" in tree.tools(app, tmp_path / "none", repo).get("build_slices").fn(
        slices=[_slice("a"), _slice("b", ["a.txt"])])


# ---- worker steps feed his memory (Mr Nair, 2026-12-11) ------------------------

def test_a_workers_steps_are_traced_with_its_job_and_recipes_read_them(tmp_path, monkeypatch):
    import json as _json

    from estate.ops import tracing
    from estate.runtime import recipes
    monkeypatch.setattr(tracing, "_today", lambda: "2026-12-11")
    tracing.append(tmp_path, "tool", {"tool": "Edit", "agent": "fox", "worker": "api", "job": 9,
                                      "args": {"file_path": "estate/x.py"}})
    tracing.append(tmp_path, "tool", {"tool": "Edit", "agent": "fox", "worker": "api", "job": 8})
    found = recipes.job_events(tmp_path, 9)
    assert [e["worker"] for e in found] == ["api"] and found[0]["job"] == 9
    line = _json.loads((tmp_path / "traces" / "2026-12-11.jsonl").read_text().splitlines()[0])
    assert line["type"] == "tool" and line["worker"] == "api"


def test_a_slice_that_stepped_up_or_came_back_proposes_a_lesson_citing_its_job():
    from estate.runtime import retro
    job = {"id": 9, "status": "live", "pr": 40, "slices": [
        {"name": "api", "step_ups": 1, "model": "claude-opus-5-5", "verdict": "merged"},
        {"name": "ui", "step_ups": 0, "verdict": "back_to_fox", "reason": "test failed"}]}
    found = retro.candidates(job, None)
    texts = {f["text"] for f in found}
    assert retro.SLICE_UP in texts and retro.SLICE_BACK in texts
    assert all("Job 9 (PR 40), slice" in f["evidence"] for f in found)


def test_slices_are_not_cut_while_fox_has_uncommitted_work(repo, tmp_path):
    """Decision 0127. On jobs 11 and 13 the decision the slices cited sat
    uncommitted in Fox's worktree, so no worker could see it."""
    (repo / "decision.md").write_text("the shape the slices must build\n")
    built = []
    with pytest.raises(tree.Refused, match=r"uncommitted work \(decision\.md\).*Commit it"):
        _run(repo, tmp_path, [_slice("one")], build=lambda *a: built.append(a) or 1)
    assert built == [] and not (tmp_path / "pool").exists()        # no worker ran, no worktree was cut
    with pytest.raises(pool.Refused, match="uncommitted work"):
        pool.run_parallel(pool.Pool(repo, tmp_path / "pool"), [{"name": "one", "task": "x"}], lambda *a: None)

    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "the decision")
    out = _run(repo, tmp_path, [_slice("one")])
    assert out["slices"][0]["verdict"] == "merged"


def test_a_worker_is_told_up_front_what_the_hook_refuses(tmp_path):
    """Decision 0128. 91 of 1,345 worker tool calls on 10 and 11 December were
    refused by the hook for a rule the worker had never been told."""
    from estate.runtime import workshop

    said = tree.WORKER_PROMPT
    # every command the hook lets a worker run is named, read from the hook's own list
    for words in workshop.BASH_ALLOWED:
        command = " ".join(words)
        assert (command in said) is (command not in ("git add", "git commit")), command
    for rule in ("One command at a time", "no pipes", "No git -C", "inside this worktree",
                 "does not exist for you"):
        assert rule in said, rule
    # and the hook does refuse what the prompt says it will
    hook = tree.worker_hook(tmp_path, ["a.py"])
    for command in ("cat a.py; ls", "git -C /elsewhere log", "git commit -m x"):
        out = asyncio.run(hook({"tool_name": "Bash", "tool_input": {"command": command}}, "id", None))
        assert out["hookSpecificOutput"]["permissionDecision"] == "deny", command




def test_a_fault_outside_the_slices_files_is_left_for_fox_not_refused(repo, tmp_path):
    """Decision 0129. On jobs 8 and 9 a reviewer refused a slice for a doc and
    a route in files the worker was not allowed to touch, so no tier could pass."""
    assert "do not REJECT for it" in tree.REVIEW_PROMPT and tree.FOR_FOX in tree.REVIEW_PROMPT
    said = ("APPROVE\nThe slice's own files do what the line says.\n"
            "FOR FOX: docs/observability-v2.md:171 still says it knows only the batch\n"
            "FOR FOX: estate/ops/dashboard.py needs the /api/command route")
    assert tree.verdict(said)[0] is True
    assert tree.for_fox(said) == ("docs/observability-v2.md:171 still says it knows only the batch; "
                                  "estate/ops/dashboard.py needs the /api/command route")
    assert tree.for_fox("APPROVE\nAll good.") == ""

    out = _run(repo, tmp_path, [_slice("one"), _slice("two")],
               review=lambda path, sl, diff: (True, said if sl["name"] == "one" else "APPROVE"))
    one, two = out["slices"]
    assert (one["verdict"], one["reason"], one["step_ups"]) == (tree.MERGED, "", 0)
    assert one["note"].startswith("docs/observability-v2.md:171") and two["note"] == ""
    lines = tree.report(out).splitlines()
    assert "The reviewer left you this to fix: docs/observability-v2.md:171" in lines[0]
    assert lines[1].startswith("two: merged") and "reviewer left" not in lines[1]
    # a refusal is still a refusal, and its reason is still the reason
    out = _run(repo, tmp_path, [_slice("three", size="large", why_large="test")],
               review=lambda path, sl, diff: (False, "REJECT: no test"))
    assert out["slices"][0]["verdict"] == tree.BACK and "no test" in out["slices"][0]["reason"]
    assert out["slices"][0]["note"] == ""




def test_a_worker_that_changed_nothing_goes_straight_back_to_fox_with_what_it_said(repo, tmp_path):
    """Decision 0131. On jobs 8, 11 and 13 four workers changed nothing for want
    of a file; each slice was then run again a tier up, which did the same, and
    Fox was told only "the worker changed nothing"."""
    seen = []

    def build(path, sl, model, why):
        seen.append(model)
        return 9, "docs/decisions/0090-estate-builds.md is not in this worktree,\nso I stopped."

    out = _run(repo, tmp_path, [_slice("page", size="tiny")], build=build)
    (rec,) = out["slices"]
    assert seen == [tree.HAIKU]                                    # no tier above was spent on it
    assert (rec["verdict"], rec["step_ups"], rec["steps"]) == (tree.BACK, 0, 9)
    assert rec["reason"] == ("the worker changed nothing. It said: docs/decisions/0090-estate-builds.md "
                             "is not in this worktree, so I stopped.")
    assert "Last failure: the worker changed nothing. It said: docs/decisions/0090" in tree.report(out)
    # a worker that says nothing, or the old kind of build that returns only its steps, still reads plainly
    out = _run(repo, tmp_path, [_slice("quiet", size="tiny")], build=lambda *a: 3)
    assert out["slices"][0]["reason"] == "the worker changed nothing" and out["slices"][0]["step_ups"] == 0
    # every other failure still steps up
    tiers = []
    out = _run(repo, tmp_path, [_slice("hard", size="tiny")],
               build=lambda path, sl, model, why: (tiers.append(model), _write(path, sl, model, why))[1],
               test=lambda path, sl: False)
    assert tiers == list(tree.LADDER)
