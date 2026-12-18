"""DETERMINISTIC EVAL -- making a workshop turn faster.

On 2026-12-08 one workshop turn (the training record) took 177 model calls
and 26 minutes, with eight full `make eval` runs. Four changes:

  1. `make eval-changed` (scripts/eval_changed.py) runs only the tests the
     uncommitted change touches: by the test's name, by import, or by naming
     the file. A change to something every test uses runs them all.
  2. The workshop prompt says to iterate with eval-changed and run the full
     eval once before each commit, to write the plan first, to ask the
     explorer before opening many files, and to batch edits.
  3. Two subagents, an explorer and a reviewer, on smaller models, that only
     Read, Grep and Glob. The hook fires for their calls and refuses the
     rest, and only these two may be started.
  4. `make workshop-stats` (estate/ops/workshop_stats.py) reads each workshop
     turn's steps, minutes and eval runs back from the trace.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from estate.loop import plan_route
from estate.ops import workshop_stats
from estate.runtime import workshop
from evals.deterministic import test_plan_route as _plan_tests
from evals.deterministic.test_plan_route import SONNET
from evals.deterministic.test_workshop import _plan_app, _repo

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("eval_changed", ROOT / "scripts" / "eval_changed.py")
eval_changed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eval_changed)

plan_sdk = _plan_tests.plan_sdk


# ---- 1. make eval-changed ----------------------------------------------------

def test_eval_changed_counts_a_run_of_only_capability_tests_as_green(monkeypatch, capsys):
    """Decision 0012: the regression suite deselects capability tests, so a
    change that picks only one makes pytest exit 5 (no tests ran)."""
    from types import SimpleNamespace
    monkeypatch.setattr(eval_changed, "changed_files", lambda root, since: ["evals/deterministic/test_x.py"])
    monkeypatch.setattr(eval_changed, "select", lambda changed, suite: [ROOT / "evals/deterministic/test_x.py"])
    monkeypatch.setattr(eval_changed.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=5))
    assert eval_changed.main(["eval_changed.py"]) == 0
    assert "capability test" in capsys.readouterr().out
    monkeypatch.setattr(eval_changed.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1))
    assert eval_changed.main(["eval_changed.py"]) == 1

@pytest.fixture
def suite(tmp_path):
    folder = tmp_path / "evals" / "deterministic"
    folder.mkdir(parents=True)
    tests = {
        "test_rulebook.py": "",
        "test_corpus_export.py": "",
        "test_app_turn.py": "import estate.ops.corpus as c\n",
        "test_labels.py": "from estate.ops import dashboard, corpus\n",
        "test_chat_card.py": 'JS = "estate/ops/static/js/render.js"\n',
        "test_render_tables.py": "x = 'render.js'\n",
        "test_unrelated.py": "from estate.runtime import stop\n",
        "test_corpusless.py": "from estate.ops import corpus_export\n",
    }
    for name, text in tests.items():
        (folder / name).write_text(text)
    return folder


def _names(picked) -> set[str]:
    return {p.name for p in picked}


def test_a_changed_module_picks_its_tests_by_name_and_by_import(suite):
    picked = eval_changed.select(["estate/ops/corpus.py"], suite)
    assert _names(picked) == {"test_rulebook.py", "test_corpus_export.py",
                              "test_app_turn.py", "test_labels.py"}


def test_a_changed_page_file_picks_the_tests_that_name_it(suite):
    picked = eval_changed.select(["estate/ops/static/js/render.js"], suite)
    assert _names(picked) == {"test_rulebook.py", "test_chat_card.py", "test_render_tables.py"}


def test_a_changed_test_runs_itself(suite):
    picked = eval_changed.select(["evals/deterministic/test_unrelated.py"], suite)
    assert _names(picked) == {"test_rulebook.py", "test_unrelated.py"}


@pytest.mark.parametrize("shared", ["evals/conftest.py", "evals/helpers.py", "pyproject.toml",
                                    "uv.lock", "Makefile"])
def test_a_file_every_test_uses_runs_the_whole_suite(suite, shared):
    assert eval_changed.select(["estate/ops/corpus.py", shared], suite) is None


def test_changed_means_uncommitted_work_then_the_last_commit(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init", "-q")
    git("-c", "user.name=t", "-c", "user.email=t@t.example", "commit", "-q",
        "--allow-empty", "-m", "start")
    (tmp_path / "a.py").write_text("a = 1\n")
    git("add", "a.py")
    git("-c", "user.name=t", "-c", "user.email=t@t.example", "commit", "-q", "-m", "a")
    assert eval_changed.changed_files(tmp_path) == ["a.py"]          # the last commit
    (tmp_path / "b.py").write_text("b = 1\n")                          # untracked
    (tmp_path / "a.py").write_text("a = 2\n")                          # uncommitted
    assert eval_changed.changed_files(tmp_path) == ["a.py", "b.py"]


def test_the_makefile_and_the_workshop_offer_it():
    assert "eval-changed:" in (ROOT / "Makefile").read_text(encoding="utf-8")
    assert workshop.check_bash("make eval-changed") is None


# ---- 2. the workshop prompt ------------------------------------------------------

def test_the_prompt_says_iterate_quickly_and_run_the_full_eval_once():
    prompt = workshop.PROMPT
    assert "make eval-changed" in prompt
    assert "once, before each" in prompt and "never after every edit" in prompt
    assert "docs/decisions/" in prompt and "explorer" in prompt and "reviewer" in prompt


# ---- 3. the read-only subagents --------------------------------------------------

def test_the_subagents_only_read_and_run_on_smaller_models():
    assert set(workshop.AGENTS) == {"explorer", "reviewer"}
    for spec in workshop.AGENTS.values():
        assert set(spec["tools"]) <= set(workshop.READ_ONLY)
        assert {"Edit", "Write", "Bash"} <= set(spec["disallowedTools"])
        assert spec["model"] in ("haiku", "sonnet")


def _hook(tmp_path):
    base = _repo(tmp_path / "ws")
    return base, workshop.hook(base)


def _decision(result: dict) -> str:
    return result.get("hookSpecificOutput", {}).get("permissionDecision", "allow")


def test_inside_a_subagent_the_hook_refuses_everything_but_reading(tmp_path):
    _, hook = _hook(tmp_path)
    inside = {"agent_id": "a1", "agent_type": "explorer"}
    for tool, args in (("Edit", {"file_path": "README.md"}), ("Write", {"file_path": "x.py"}),
                       ("Bash", {"command": "make eval"}),
                       (plan_route.PREFIX + "list_events", {})):
        result = asyncio.run(hook({"tool_name": tool, "tool_input": args, **inside}, "t", None))
        assert _decision(result) == "deny", tool
    ok = asyncio.run(hook({"tool_name": "Read", "tool_input": {"file_path": "README.md"},
                           **inside}, "t", None))
    assert ok == {}
    outside = asyncio.run(hook({"tool_name": "Read", "tool_input": {"file_path": "/etc/hosts"},
                                **inside}, "t", None))
    assert _decision(outside) == "deny"            # the worktree rule still holds


def test_only_the_two_subagents_may_be_started(tmp_path):
    _, hook = _hook(tmp_path)
    for tool in workshop.SUBAGENT_TOOLS:
        ok = asyncio.run(hook({"tool_name": tool, "tool_input": {"subagent_type": "explorer"}},
                              "t", None))
        assert ok == {}
        other = asyncio.run(hook({"tool_name": tool,
                                  "tool_input": {"subagent_type": "general-purpose"}}, "t", None))
        assert _decision(other) == "deny"


def test_a_workshop_turn_hands_the_subagents_to_the_sdk(tmp_path, request, monkeypatch):
    seen, query = request.getfixturevalue("plan_sdk")
    monkeypatch.setenv(workshop.ENV, str(_repo(tmp_path / "ws")))
    app = _plan_app(tmp_path / "home", query)
    app.respond("Build it.", source=workshop.SOURCE, workshop=True)
    turn = next(q for q in seen if q.get("server") is not None)
    assert turn["agents"] == workshop.AGENTS
    app.respond("What's on?", source="dashboard")
    chat = [q for q in seen if q.get("server") is not None][-1]
    assert chat["agents"] is None                  # a normal turn gets none


def test_the_real_options_switch_on_the_agent_tool_only_with_agents():
    pytest.importorskip("claude_agent_sdk")
    from claude_agent_sdk import AgentDefinition

    opts = plan_route.options(model=SONNET, system="s", max_turns=3,
                              builtin=workshop.TOOLS, agents=workshop.AGENTS)
    assert opts.tools == [*workshop.TOOLS, plan_route.SUBAGENT_TOOL]
    assert isinstance(opts.agents["explorer"], AgentDefinition)
    assert opts.agents["reviewer"].tools == list(workshop.READ_ONLY)
    plain = plan_route.options(model=SONNET, system="s", max_turns=3, builtin=workshop.TOOLS)
    assert plain.tools == list(workshop.TOOLS) and plain.agents is None


# ---- 4. the stopwatch --------------------------------------------------------------

@pytest.mark.parametrize(("command", "kind"), [
    ("make eval", "full"), ("make eval-changed", "quick"),
    ("uv run pytest -q evals/deterministic", "full"), ("pytest -q", "full"),
    ("uv run pytest -q evals/deterministic/test_corpus.py", "quick"),
    ("make lint", None), ("git status", None),
])
def test_eval_runs_are_told_apart(command, kind):
    assert workshop_stats.eval_kind(command) == kind


def test_a_workshop_turn_is_measured_from_the_trace(tmp_path):
    cut = json.dumps({"command": 'git commit -m "Add the thing" -m "' + "x" * 500})[:120]
    events = [
        {"type": "turn_start", "turn_id": "t1", "ts": "2026-12-08T01:00:00+00:00",
         "user_message": "Build\nthe thing."},
        {"type": "llm", "turn_id": "t1", "ts": "2026-12-08T01:00:05+00:00"},
        {"type": "tool", "tool": "Read", "args": {"file_path": "a.py"}},
        {"type": "tool", "tool": "Edit", "args": {"file_path": "a.py"}},
        {"type": "tool", "tool": "Agent", "args": {"subagent_type": "explorer"}},
        {"type": "llm", "turn_id": "t1"},
        {"type": "tool", "tool": "Bash", "args": {"command": "make eval-changed"}},
        {"type": "tool", "tool": "Bash", "args": {"command": "make eval"}},
        {"type": "tool", "tool": "Bash", "args": cut},
        {"type": "turn_end", "turn_id": "t1", "ts": "2026-12-08T01:12:00+00:00"},
        {"type": "turn_start", "turn_id": "t2", "ts": "2026-12-08T02:00:00+00:00",
         "user_message": "hello"},
        {"type": "llm", "turn_id": "t2"},
        {"type": "turn_end", "turn_id": "t2", "ts": "2026-12-08T02:00:02+00:00"},
    ]
    (row,) = workshop_stats.summarize(events)       # t2 used no file tool: not a workshop turn
    assert row["task"] == "Build the thing."
    assert (row["steps"], row["minutes"], row["full_evals"], row["quick_evals"]) == (2, 12.0, 1, 1)
    assert (row["edits"], row["reads"], row["subagents"], row["commits"]) == (1, 1, 1, 1)
    assert row["finished"]
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "2026-12-08.jsonl").write_text(
        "\n".join(json.dumps(e) for e in events) + "\nnot json\n")
    assert workshop_stats.summarize(workshop_stats.read(tmp_path)) == [row]
    assert "Build the thing." in workshop_stats.table([row])


# ---- 5. one workshop turn at a time ----------------------------------------------

def test_a_second_workshop_turn_is_refused_while_one_runs(tmp_path):
    base = _repo(tmp_path / "ws")
    assert not workshop.busy(base)
    with workshop.claim(base):
        assert workshop.busy(base)
        with pytest.raises(workshop.WorkshopError, match="already running"), workshop.claim(base):
            pass
    assert not workshop.busy(base)                          # let go when the turn ends
    assert subprocess.run(["git", "-C", str(base), "status", "--porcelain"], capture_output=True,
                          text=True, check=True).stdout == ""   # the lock is not in the tree


def test_a_busy_workshop_copy_no_longer_refuses_a_fox_build(tmp_path, monkeypatch):
    # Decision 0211: each job builds in its own worktree, so a turn holding the
    # shared copy does not refuse a new job; the yard queues it if lanes are full.
    from estate.runtime import fox

    base = _repo(tmp_path / "ws")
    monkeypatch.setenv(workshop.ENV, str(base))
    with workshop.claim(base):
        assert fox.problem("build it", "claude-plan") is None


# ---- 6. batched steps, the code map, and an honest step count -----------------------

def test_the_prompt_asks_for_independent_calls_in_one_step():
    assert "in one step" in workshop.PROMPT and "code map" in workshop.PROMPT


def test_a_subagents_tool_results_are_not_the_turns_steps():
    from dataclasses import dataclass

    @dataclass
    class UserMessage:
        content: object
        parent_tool_use_id: str | None = None

    events = []
    trace = plan_route.Trace(lambda kind, ev: events.append(kind), [])
    trace.read(UserMessage([_plan_tests.ToolResultBlock("sub1", "a.py")], parent_tool_use_id="tu9"))
    assert events == [] and trace.result.tool_calls == []


def _tiny_repo(root: Path) -> Path:
    (root / "estate" / "ops").mkdir(parents=True)
    (root / "evals" / "deterministic").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "estate" / "__init__.py").write_text("")
    (root / "estate" / "ops" / "corpus.py").write_text(
        '"""The training record: one episode per turn. More text here."""\n\n'
        "def label():\n    pass\n\ndef _hidden():\n    pass\n\nclass Episode:\n    pass\n")
    (root / "estate" / "ops" / "broken.py").write_text("def (:\n")
    (root / "evals" / "deterministic" / "test_corpus_x.py").write_text(
        "from estate.ops import corpus\n")
    return root


def test_the_code_map_is_built_from_the_code(tmp_path):
    from estate.runtime import code_map

    entries = {e["module"]: e for e in code_map.build(_tiny_repo(tmp_path / "repo"))}
    corpus = entries["estate/ops/corpus.py"]
    assert corpus["purpose"] == "The training record: one episode per turn."
    assert corpus["symbols"] == ["label", "Episode"]               # no private names
    assert corpus["tests"] == ["test_corpus_x.py"]
    assert entries["estate/ops/broken.py"]["symbols"] == []        # a syntax error is skipped
    card = code_map.compact(list(entries.values()))
    assert "- estate/ops/corpus.py: The training record: one episode per turn. [label, Episode]" in card
    assert "estate/__init__.py" not in card                        # nothing to say, no line


def test_the_code_map_is_kept_in_self_db_without_private_words(tmp_path, monkeypatch):
    import sqlite3

    from estate.runtime import code_map, selfmem

    monkeypatch.setattr(selfmem, "_git_owner", lambda: ("Ozymandias",))
    repo = _tiny_repo(tmp_path / "repo")
    (repo / "estate" / "ops" / "owner.py").write_text('"""Ozymandias approved this module."""\n')
    home = tmp_path / "home"
    note = code_map.note(repo, home)
    assert note.startswith("\n## Code map") and "Ozymandias approved" in note
    rows = dict(sqlite3.connect(home / "self" / "self.db").execute(
        "SELECT module, purpose FROM code_map").fetchall())
    assert rows["estate/ops/corpus.py"].startswith("The training record")
    assert rows["estate/ops/owner.py"] == ""                       # refused by the privacy check


def test_a_workshop_turn_gets_the_code_map(tmp_path, request, monkeypatch):
    seen, query = request.getfixturevalue("plan_sdk")
    monkeypatch.setenv(workshop.ENV, str(_repo(tmp_path / "ws")))
    app = _plan_app(tmp_path / "home", query)
    app.respond("Build it.", source=workshop.SOURCE, workshop=True)
    turn = next(q for q in seen if q.get("server") is not None)
    assert "## Code map" in turn["system"]


# ---- 7. the workshop's own model ------------------------------------------------------

def test_the_workshop_model_is_opus_unless_set():
    assert workshop.model("claude-fable-5-2", {}) == "claude-opus-5-5"
    assert workshop.model("claude-fable-5-2", {workshop.MODEL_ENV: "claude-sonnet-5-5"}) == "claude-sonnet-5-5"
    assert workshop.model("claude-fable-5-2", {workshop.MODEL_ENV: "chat"}) == "claude-fable-5-2"


def test_a_workshop_turn_runs_on_the_workshop_model_and_a_chat_on_its_own(tmp_path, request, monkeypatch):
    seen, query = request.getfixturevalue("plan_sdk")
    monkeypatch.setenv(workshop.ENV, str(_repo(tmp_path / "ws")))
    monkeypatch.delenv(workshop.MODEL_ENV, raising=False)
    app = _plan_app(tmp_path / "home", query)
    app.respond("Build it.", source=workshop.SOURCE, workshop=True)
    app.respond("What's on?", source="dashboard")
    turns = [q for q in seen if q.get("server") is not None]
    assert turns[0]["model"] == workshop.MODEL and turns[1]["model"] == SONNET
