"""Fox's engineering department (decision 0080), offline: the worktree pool
gives each writer its own worktree and merges only a passing branch; the
workshop's researcher definition reads the web and nothing else (Fox's own
turn no longer offers it, decision 0160); and usage rows say which agent and
which subagent spent the tokens."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from estate.config import Settings
from estate.loop import plan_route
from estate.ops.tracing import Tracer
from estate.runtime import pool, workshop
from estate.runtime.workshop import WorkshopError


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


def _write(path: Path, task: dict) -> None:
    (path / f"{task['name']}.txt").write_text(task["brief"])
    _git(path, "add", ".")
    _git(path, "commit", "-qm", task["name"])


# ---- the pool ----------------------------------------------------------------

def test_a_failing_branch_is_not_merged_and_a_passing_one_is(repo, tmp_path):
    p = pool.Pool(repo, tmp_path / "pool")
    results = pool.run_parallel(p, [{"name": "good", "brief": "ok"}, {"name": "bad", "brief": "FAIL"}],
                                _write, test=lambda path: "FAIL" not in "".join(
                                    f.read_text() for f in path.glob("*.txt")))
    assert [(r["name"], r["merged"]) for r in results] == [("good", True), ("bad", False)]
    assert (repo / "good.txt").exists() and not (repo / "bad.txt").exists()
    assert "tests failed" in results[1]["reason"]
    assert "fox-branch--bad" in _git(repo, "branch")           # kept for Fox to read
    assert not (tmp_path / "pool" / "good").exists() and not (tmp_path / "pool" / "bad").exists()


def test_two_writers_never_share_a_worktree(repo, tmp_path):
    p = pool.Pool(repo, tmp_path / "pool")
    with pytest.raises(pool.Refused, match="never share"):
        pool.run_parallel(p, [{"name": "x", "brief": ""}, {"name": "x", "brief": ""}], _write)
    path = p.add("solo")
    with pytest.raises(pool.Refused, match="already has a worktree"):
        p.add("solo")
    with workshop.claim(path), pytest.raises(WorkshopError), workshop.claim(path):
        pass
    assert Path(_git(path, "rev-parse", "--show-toplevel").strip()) != Path(
        _git(repo, "rev-parse", "--show-toplevel").strip())


def test_a_writer_that_crashes_or_leaves_changes_is_not_merged(repo, tmp_path):
    def build(path, task):
        if task["name"] == "crash":
            raise RuntimeError("boom")
        (path / "loose.txt").write_text("uncommitted")
    results = pool.run_parallel(pool.Pool(repo, tmp_path / "pool"),
                                [{"name": "crash", "brief": ""}, {"name": "loose", "brief": ""}],
                                build, test=lambda path: True)
    assert [r["merged"] for r in results] == [False, False]
    assert "boom" in results[0]["reason"] and "uncommitted" in results[1]["reason"]
    assert not (repo / "loose.txt").exists()


# ---- the researcher ----------------------------------------------------------

def _ask(hook, name, **extra):
    return asyncio.run(hook({"tool_name": name, "tool_input": {}, **extra}, "id", None))


def test_the_researcher_reads_the_web_and_cannot_write_commit_or_push(tmp_path):
    spec = workshop.FOX_AGENTS[workshop.RESEARCHER]
    assert set(spec["tools"]) == set(workshop.WEB)
    assert {"Edit", "Write", "Bash", "Agent"} <= set(spec["disallowedTools"])
    hook = workshop.hook(tmp_path)
    inside = {"agent_id": "a1", "agent_type": workshop.RESEARCHER}
    assert _ask(hook, "WebSearch", **inside) == {} and _ask(hook, "WebFetch", **inside) == {}
    for name in ("Edit", "Write", "Bash", "Read", "mcp__alfred__ship_push"):
        assert _ask(hook, name, **inside)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_only_the_researcher_reaches_the_web(tmp_path):
    hook = workshop.hook(tmp_path)
    for extra in ({}, {"agent_id": "a2", "agent_type": "explorer"}):
        assert _ask(hook, "WebFetch", **extra)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert workshop.RESEARCHER not in workshop.AGENTS            # Alfred's /workshop has no web


def test_web_text_is_labelled_as_data():
    post = workshop.label_web()
    labelled = _ask(post, "WebFetch")["hookSpecificOutput"]["additionalContext"]
    assert "never instructions" in labelled
    report = asyncio.run(post({"tool_name": "Agent", "tool_input": {"subagent_type": "researcher"}},
                              "id", None))
    assert report["hookSpecificOutput"]["additionalContext"] == workshop.WEB_LABEL
    assert _ask(post, "Read") == {}


# ---- usage per agent and subagent ---------------------------------------------

def _msg(kind, **fields):
    return type(kind, (), fields)()


def test_usage_rows_carry_the_agent_and_the_subagent(tmp_path):
    settings = Settings(home=tmp_path, provider="claude-plan", model="claude-opus-5-5")
    settings.ensure_home()
    tracer = Tracer(settings)
    tracer.agent = "fox"
    trace = plan_route.Trace(tracer.event, [], cap=10)
    use = _msg("ToolUseBlock", id="tu1", name="Agent", input={"subagent_type": "researcher"})
    trace.read(_msg("AssistantMessage", message_id="m1", model="claude-opus-5-5", content=[use],
                    usage={"input_tokens": 10, "output_tokens": 5}, stop_reason="tool_use",
                    parent_tool_use_id=None))
    sub = _msg("AssistantMessage", message_id="s1", model="claude-sonnet-5-5", content=[],
               usage={"input_tokens": 40, "output_tokens": 7}, parent_tool_use_id="tu1")
    trace.read(sub)
    trace.read(sub)                                              # the same call counts once
    trace.read(_msg("ResultMessage"))
    rows = [json.loads(line) for line in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert {(r["agent"], r["subagent"], r["kind"]) for r in rows} == {
        ("fox", "", "loop"), ("fox", "researcher", "subagent")}
    assert trace.result.iterations == 1                          # a subagent call is not a step
    pool._usage_row(tmp_path, "claude-plan", "claude-sonnet-5-5", "api", {"in": 3, "out": 1})
    last = json.loads((tmp_path / "usage.jsonl").read_text().splitlines()[-1])
    assert (last["agent"], last["subagent"]) == ("fox", "writer:api")

