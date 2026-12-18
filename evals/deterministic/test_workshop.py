"""DETERMINISTIC EVAL -- workshop mode (estate/runtime/workshop.py).

`/workshop <task>` in the dashboard runs one plan-route turn with Claude Code's
own file tools switched on, so Alfred can change his own code. These checks pin
what keeps that safe, offline and without the SDK:

  1. it works only in a separate git worktree on a work branch, never the
     running copy, never a folder that overlaps it, never main
  2. file tools stay inside that worktree, and protected files can be read but
     not edited or written
  3. Bash runs only the allowed commands, one at a time: no pipes, chaining,
     redirects, pushes, branch switches or paths outside the worktree
  4. a workshop turn reaches Claude Code with the tools on, the worktree as
     its folder and the workshop hook in front; its chat rows never reach
     personal consolidation; a normal plan turn still has no file tools
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from estate.loop import plan_route
from estate.loop.plan_route import PlanClient
from estate.runtime import workshop
from estate.runtime.workshop import WorkshopError, check, check_bash, check_path, root
from estate.tools.registry import Tool
from evals.deterministic import test_plan_route as _plan_tests
from evals.deterministic.test_plan_route import SONNET
from evals.helpers import ScriptedClient, make_alfred

plan_sdk = _plan_tests.plan_sdk   # the plan route's scripted SDK, as a fixture here too


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def _repo(path: Path, branch: str = "alfred/scoreboard") -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", branch)
    return path.resolve()


# ---- 1. a separate worktree on a work branch, and nothing else --------------

def test_no_folder_set_says_how_to_make_one(tmp_path):
    with pytest.raises(WorkshopError, match="git worktree add"):
        root({}, running=tmp_path)


def test_the_running_copy_and_anything_overlapping_it_are_refused(tmp_path):
    running = _repo(tmp_path / "estate")
    inside = running / "sub"
    inside.mkdir()
    for path in (running, inside, tmp_path):
        with pytest.raises(WorkshopError, match="overlaps"):
            root({workshop.ENV: str(path)}, running=running)


def test_a_folder_that_is_not_a_checkout_is_refused(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(WorkshopError, match="not a git checkout"):
        root({workshop.ENV: str(tmp_path / "plain")}, running=tmp_path / "estate")


def test_main_is_refused(tmp_path):
    repo = _repo(tmp_path / "ws", branch="main")
    with pytest.raises(WorkshopError, match="work branch"):
        root({workshop.ENV: str(repo)}, running=tmp_path / "estate")


def test_a_separate_checkout_on_a_work_branch_is_accepted(tmp_path):
    repo = _repo(tmp_path / "ws")
    assert root({workshop.ENV: str(repo)}, running=tmp_path / "estate") == repo
    assert "alfred/scoreboard" in workshop.system_note(repo)


# ---- 2. file tools stay inside, protected files stay unchanged -------------

def test_file_tools_stay_inside_the_worktree(tmp_path):
    base = _repo(tmp_path / "ws")
    assert check_path("Edit", str(base / "estate" / "self.py"), base) is None
    assert check_path("Write", "estate/self.py", base) is None          # relative to the worktree
    assert "outside" in check_path("Read", str(tmp_path / "secret.txt"), base)
    assert "outside" in check_path("Edit", "../estate/app.py", base)
    assert "outside" in check_path("Read", "~/.ssh/id_rsa", base)


def test_a_symlink_out_of_the_worktree_is_followed_and_refused(tmp_path):
    base = _repo(tmp_path / "ws")
    (tmp_path / "outside.txt").write_text("x")
    (base / "link.txt").symlink_to(tmp_path / "outside.txt")
    assert "outside" in check_path("Write", "link.txt", base)


@pytest.mark.parametrize("rel", ["estate/loop/agent.py", "estate/runtime/charter_guard.py",
                                 "estate/runtime/workshop.py", "estate/loop/plan_route.py",
                                 ".github/workflows/validate-skills.yml", ".env", ".env.local",
                                 "AGENTS.md", "evals/deterministic/test_workshop.py"])
def test_protected_files_can_be_read_but_not_changed(tmp_path, rel):
    base = _repo(tmp_path / "ws")
    assert check_path("Read", rel, base) is None
    for tool in ("Edit", "Write"):
        assert "protected" in check_path(tool, rel, base)


def test_glob_cannot_reach_outside(tmp_path):
    base = _repo(tmp_path / "ws")
    assert check("Glob", {"pattern": "estate/**/*.py"}, base) is None
    assert check("Glob", {"pattern": "/Users/**/*.env"}, base) is not None
    assert check("Glob", {"pattern": "../**"}, base) is not None
    assert check("Grep", {"pattern": "def", "path": str(tmp_path)}, base) is not None


# ---- 3. a narrow Bash ------------------------------------------------------

@pytest.mark.parametrize("command", [
    "make eval", "make lint", "uv run pytest -q evals/deterministic/test_scoreboard.py",
    "git status", "git diff", "git add alfred/self", 'git commit -m "Add the scoreboard; tidy"',
    "ls evals/deterministic",
])
def test_the_allowed_commands_run(command):
    assert check_bash(command) is None


@pytest.mark.parametrize("command", [
    "git push", "git push origin alfred/scoreboard", "git checkout main", "git switch main",
    "git reset --hard", "rm -rf alfred", "cat .env", "curl https://example.com",
    "make eval && git push", "make eval; git push", "make eval | tee out", "ls > out",
    "ls $(pwd)", "ls `pwd`", "git -C /Users/owner/code/estate status",
    "git commit --amend", "git commit --no-verify -m x", "ls /etc", "ls ../alfred", "",
])
def test_everything_else_is_refused(command):
    assert check_bash(command) is not None


def test_the_hook_denies_with_a_reason_and_hands_alfreds_tools_to_the_charter(tmp_path):
    base = _repo(tmp_path / "ws")
    seen = []

    async def charter(input_data, tool_use_id, context):
        seen.append(input_data["tool_name"])
        return {"charter": True}

    hook = workshop.hook(base, charter)
    denied = asyncio.run(hook({"tool_name": "Bash", "tool_input": {"command": "git push"}}, "t", None))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "not allowed" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert asyncio.run(hook({"tool_name": "Bash", "tool_input": {"command": "make eval"}}, "t", None)) == {}
    name = plan_route.PREFIX + "list_events"
    assert asyncio.run(hook({"tool_name": name, "tool_input": {}}, "t", None)) == {"charter": True}
    assert seen == [name]
    assert asyncio.run(workshop.hook(base)({"tool_name": name, "tool_input": {}}, "t", None)) == {}


def test_a_workshop_turn_gets_150_steps_and_a_chat_keeps_its_own_cap():
    from estate.config import Settings

    assert workshop.MAX_TURNS == 150          # raised from 80 with Vinay's yes, 2026-12-08
    assert Settings().max_iterations == 15    # an ordinary chat turn is not affected


def test_the_turn_limit_comes_from_the_environment():
    assert workshop.max_turns({}) == workshop.MAX_TURNS
    assert workshop.max_turns({workshop.MAX_TURNS_ENV: "120"}) == 120
    assert workshop.max_turns({workshop.MAX_TURNS_ENV: "lots"}) == workshop.MAX_TURNS


# ---- 4. the turn itself ----------------------------------------------------

def _plan_app(home: Path, query):
    app = make_alfred(home, client=PlanClient(query=query), provider="claude-plan", model=SONNET)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    return app


def test_a_workshop_turn_gets_the_tools_the_worktree_and_the_hook(tmp_path, request, monkeypatch):
    seen, query = request.getfixturevalue("plan_sdk")
    repo = _repo(tmp_path / "ws")
    monkeypatch.setenv(workshop.ENV, str(repo))
    app = _plan_app(tmp_path / "home", query)

    app.respond("Build the scoreboard.", source=workshop.SOURCE, workshop=True)

    turn = next(q for q in seen if q.get("server") is not None)
    assert turn["builtin"] == workshop.TOOLS and turn["cwd"] == repo
    assert turn["max_turns"] == workshop.MAX_TURNS
    assert "Workshop mode" in turn["system"]
    (hook,) = turn["hooks"]["PreToolUse"]
    denied = asyncio.run(hook({"tool_name": "Edit",
                               "tool_input": {"file_path": "estate/loop/agent.py"}}, "t", None))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    rows = app.memory.conn.execute(
        "SELECT source, consolidated FROM chat_log ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("workshop", 1), ("workshop", 1)]


def test_a_normal_plan_turn_still_has_no_file_tools(tmp_path, request):
    seen, query = request.getfixturevalue("plan_sdk")
    app = _plan_app(tmp_path / "home", query)
    app.respond("What's on tomorrow?", source="dashboard")
    turn = next(q for q in seen if q.get("server") is not None)
    # the one Claude Code tool a chat turn has loads a deferred definition
    assert turn["builtin"] == (plan_route.TOOL_SEARCH,) and turn["cwd"] == app.settings.home
    assert "Workshop mode" not in turn["system"]


def test_workshop_mode_refuses_the_api_route(tmp_path, monkeypatch):
    repo = _repo(tmp_path / "ws")
    monkeypatch.setenv(workshop.ENV, str(repo))
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]), provider="anthropic",
                      model=SONNET)
    with pytest.raises(WorkshopError, match="claude-plan"):
        app._run_full_turn("Build it.", lambda kind, ev: None, False, workshop=True)


def test_the_real_options_switch_on_only_the_named_tools():
    pytest.importorskip("claude_agent_sdk")
    opts = plan_route.options(model=SONNET, system="s", max_turns=3,
                              allowed=(plan_route.PREFIX + "list_events",), builtin=workshop.TOOLS)
    assert opts.tools == list(workshop.TOOLS)
    assert opts.allowed_tools == [plan_route.PREFIX + "list_events", *workshop.TOOLS]
    assert opts.setting_sources == []


# ---- 5. the dashboard's /workshop command is retired (decision 0073) -----------------------------------

class _Stop(Exception):
    pass


def _chat(message: str, monkeypatch, provider: str = "claude-plan") -> tuple[list, list]:
    from types import SimpleNamespace

    from estate.ops import dashboard

    calls, done = [], []

    class Agent:
        def respond(self, message, **kw):
            calls.append((message, kw))
            raise _Stop

    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(provider=provider))
    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    try:
        dashboard.chat_stream(message, lambda kind, ev: done.append(ev) if kind == "done" else None)
    except _Stop:
        pass
    return calls, done


def test_workshop_is_retired_and_points_to_fox(monkeypatch):
    # decision 0073: Fox is the only builder; /workshop starts no turn
    for text in ("/workshop", "/workshop build the scoreboard"):
        calls, done = _chat(text, monkeypatch)
        assert not calls and "`/fox`" in done[0]["reply"] and "retired" in done[0]["reply"]


def test_a_normal_dashboard_message_is_not_a_workshop_turn(monkeypatch):
    calls, _ = _chat("what's on tomorrow?", monkeypatch)
    assert "workshop" not in calls[0][1] and calls[0][1]["source"] == "dashboard"


# ---- 6. the dashboard names the plan's model --------------------------------

def test_the_dashboard_shows_the_plan_and_its_model(monkeypatch):
    from estate.ops import settings_api

    monkeypatch.setenv("ESTATE_PROVIDER", "claude-plan")
    monkeypatch.setenv("ESTATE_MODEL", "claude-opus-4-8")
    info = settings_api.settings_info()
    assert info["provider"] == "claude-plan" and info["model"] == "claude-opus-4-8"
    assert info["small_model"]                     # anthropic's small model, never blank


# ---- 7. a ready Claude plan never sends you to the setup screen -------------

def test_a_ready_plan_is_a_provider_that_can_serve(monkeypatch):
    from estate import integrations
    from estate.ops import settings_api

    monkeypatch.setenv("ESTATE_PROVIDER", "claude-plan")
    monkeypatch.setattr(plan_route, "available", lambda: True)
    assert integrations._provider_can_serve("claude-plan") is True
    assert settings_api.settings_info()["plan_ready"] is True
    monkeypatch.setattr(plan_route, "available", lambda: False)
    assert integrations._provider_can_serve("claude-plan") is False
    assert settings_api.settings_info()["plan_ready"] is False


def test_a_key_saved_elsewhere_does_not_move_you_off_a_ready_plan(monkeypatch):
    from estate import integrations

    monkeypatch.setenv("ESTATE_PROVIDER", "claude-plan")
    monkeypatch.setattr(plan_route, "available", lambda: True)
    assert integrations._adoptable(integrations.PROVIDERS["anthropic"], "sk-test") is False


def test_the_setup_gate_asks_the_server_about_the_plan_before_the_grid():
    source = (Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "js"
              / "setup.js").read_text(encoding="utf-8")
    body = source[source.index("function needsSetup("):]
    plan = body.index('d.settings.provider === "claude-plan"')
    assert "plan_ready" in body[plan:plan + 120]
    assert plan < body.index("providerCardStatus(")
