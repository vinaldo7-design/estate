"""Fox v0, the house's builder (decision 0070): registry, routing, lean prompt.

Offline and 0/1. The SDK is replaced by a fake that records what one Fox turn
was given (as test_plan_route.py does for Alfred), so these pin what he sees:
his persona and the coding rules, and nothing of the owner's life.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

import pytest

from estate.loop import plan_route
from estate.loop.plan_route import PlanClient
from estate.ops.manifest import estimate
from estate.runtime import agents, code_map, fox, self_card, session
from estate.runtime import workshop as workshop_mode
from estate.tools.registry import Tool
from evals.deterministic.test_plan_route import (
    SONNET,
    AssistantMessage,
    FakeServer,
    ResultMessage,
    TextBlock,
    _call,
)
from evals.helpers import make_alfred

REPO = Path(__file__).resolve().parents[2]
SECRETS = ("SECRET-FROM-YOU-MD", "SECRET-FROM-SOUL-MD", "SECRET-FACT-FRITH", "SECRET-EPISODE")


# ---- 1. who a message is for --------------------------------------------------

@pytest.mark.parametrize("message, expected", [
    ("Fox, add a test for the greeting", ("fox", "add a test for the greeting")),
    ("Lucius, how is the build?", ("fox", "how is the build?")),
    ("  fox , lower case and spaced", ("fox", "lower case and spaced")),
    ("LUCIUS,shouted", ("fox", "shouted")),
    ("/fox fix the trace", ("fox", "fix the trace")),
    ("/FOX fix the trace", ("fox", "fix the trace")),
    ("/fox", ("fox", "")),
    ("/foxes are clever", ("alfred", "/foxes are clever")),
    ("Foxes eat grapes", ("alfred", "Foxes eat grapes")),
    ("Lucius how are you", ("fox", "how are you")),
    ("lucius: run the evals", ("fox", "run the evals")),
    ("FOX - check the lint", ("fox", "check the lint")),
    ("Fox check the lint", ("fox", "check the lint")),
    ("Lucius", ("fox", "")),
    ("fox,", ("fox", "")),
    ("Foxglove is poisonous", ("alfred", "Foxglove is poisonous")),
    ("Luciusly odd", ("alfred", "Luciusly odd")),
    ("Fox's den is empty", ("alfred", "Fox's den is empty")),
    ("Fox-trot is a dance", ("alfred", "Fox-trot is a dance")),
    ("/fox-x", ("alfred", "/fox-x")),
    ("Tell Fox, please, to wait", ("alfred", "Tell Fox, please, to wait")),
    ("What's on tomorrow?", ("alfred", "What's on tomorrow?")),
    ("/workshop build it", ("alfred", "/workshop build it")),
])
def test_the_routing_table(message, expected):
    assert agents.address(message) == expected


def _workshop_starters() -> list[str]:
    """Every place in estate/ that could start a workshop turn: a caller that
    passes workshop=True, or a door that reads the /workshop command."""
    hits = []
    for p in sorted((REPO / "estate").rglob("*")):
        if p.suffix not in (".py", ".js", ".html") or p.name == "workshop.py":
            continue
        text = p.read_text(encoding="utf-8")
        for needle in ('"workshop": True', "(?<!`)workshop=True(?!`)", r"workshop_mode\.COMMAND",
                       r"[\"'`]/workshop "):
            if re.search(needle, text):
                hits.append(f"{p.relative_to(REPO)}: {needle}")
    return hits


def test_no_code_path_starts_a_workshop_turn():
    # decision 0073: the /workshop door is retired; the dashboard only answers it
    assert _workshop_starters() == []


def test_the_registry_has_alfred_and_fox_their_folders_and_an_allowlist(tmp_path):
    # the Oracle (decision 0101) and later agents join; Alfred and Fox stay as they were
    assert {"alfred", "fox"} <= set(agents.PROFILES)
    assert agents.folder(tmp_path, "fox") == tmp_path / "agents" / "fox"
    assert agents.folder(tmp_path, "alfred") == tmp_path / "agents" / "alfred"
    assert agents.may_call("alfred", "fox")
    assert not agents.may_call("fox", "alfred")
    assert not agents.may_call("stranger", "fox") and not agents.may_call("alfred", "stranger")
    with pytest.raises(KeyError):
        agents.folder(tmp_path, "stranger")


# ---- 2. his persona -----------------------------------------------------------

def test_fox_md_is_copied_to_his_folder_once_and_his_edits_are_kept(tmp_path):
    first = agents.persona(tmp_path, "fox")
    path = tmp_path / "agents" / "fox" / "FOX.md"
    assert path.exists() and first.startswith("You are Fox,")
    path.write_text("You are Fox, edited by the owner.", encoding="utf-8")
    assert agents.persona(tmp_path, "fox") == "You are Fox, edited by the owner.\n"


def test_the_shipped_fox_md_fits_its_cap_and_a_long_one_is_cut(tmp_path):
    assert estimate((agents.PERSONAS / "FOX.md").read_text(encoding="utf-8")) <= 500
    path = tmp_path / "agents" / "fox" / "FOX.md"
    path.parent.mkdir(parents=True)
    path.write_text("word " * 2000, encoding="utf-8")
    text = agents.persona(tmp_path, "fox")
    assert "cut to its cap of 500 tokens" in text
    assert estimate(text) <= 520
    assert path.read_text(encoding="utf-8") == "word " * 2000   # his file is left alone


def test_alfreds_persona_is_not_read_through_the_registry_yet(tmp_path):
    with pytest.raises(ValueError, match="SOUL.md"):
        agents.persona(tmp_path, "alfred")


# ---- 3. one Fox turn, on a fake SDK --------------------------------------------

def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "fox/job")
    _git(path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
         "--allow-empty", "-m", "start")
    return path


def _post_tool_use(hooks, post):
    """plan_route.post_tool_use without the SDK's HookMatcher: the offline
    suite runs with no [plan] extra (CI installs `.[dev]` only), and Fox's
    turn adds a PostToolUse hook (decision 0080)."""
    return {**(hooks or {}), "PostToolUse": [post]} if post else hooks


@pytest.fixture
def fox_sdk(monkeypatch):
    seen: list[dict] = []
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})
    monkeypatch.setattr(plan_route, "post_tool_use", _post_tool_use)

    async def query(*, prompt, options):
        seen.append({"prompt": prompt, **options})
        for event in _call("m1", 12, "end_turn"):
            yield event
        yield AssistantMessage([TextBlock("Measured twice. Done.")],
                               usage={"input_tokens": 700}, message_id="m1")
        yield ResultMessage(result="Measured twice. Done.")

    return seen, query


def _app(tmp_path, query, monkeypatch):
    repo = _repo(tmp_path / "ws")
    monkeypatch.setenv(workshop_mode.ENV, str(repo))
    monkeypatch.delenv(workshop_mode.MODEL_ENV, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    (home / "YOU.md").write_text("Owner profile. SECRET-FROM-YOU-MD", encoding="utf-8")
    (home / "SOUL.md").write_text("You are Alfred. SECRET-FROM-SOUL-MD", encoding="utf-8")
    app = make_alfred(home, client=PlanClient(query=query), provider="claude-plan", model=SONNET)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    app.memory.facts.add("melissa", "Melissa is his manager. SECRET-FACT-FRITH")
    app.session.history = [{"role": "user", "content": "SECRET-EPISODE"},
                           {"role": "assistant", "content": "Noted."}]
    return app, repo


def test_fox_gets_his_persona_the_coding_rules_and_nothing_of_the_owners_life(
        tmp_path, fox_sdk, monkeypatch):
    seen, query = fox_sdk
    app, repo = _app(tmp_path, query, monkeypatch)
    alfred_tools = [s["name"] for s in app.tools.schemas()]
    assert "list_events" in alfred_tools and "save_note" in alfred_tools

    result = fox.respond(app, "Add a test for the greeting.")

    assert result.reply == "Measured twice. Done."
    (turn,) = seen
    system = turn["system"]
    assert system.startswith("You are Fox,")
    assert "## Workshop mode" in system
    assert turn["prompt"] == "Add a test for the greeting."     # the brief, last
    for secret in SECRETS:
        assert secret not in system and secret not in turn["prompt"]
    assert "conversation so far" not in system
    # none of Alfred's tools, by schema or by name (the fixture repo has no
    # code, so the code map cannot name them either): only his two shipping
    # tools (decision 0076), and his brief and health tools (decision 0078)
    own = ["ship_push", "ship_open_pr", "bind_check", "file_report", "health", "logs",
           "recipe",              # decision 0084
           "ask_oracle", "oracle_results",   # decision 0105
           "build_in_parallel",   # decision 0080
           "build_slices"]        # decision 0085
    assert turn["allowed"] == tuple(f"mcp__alfred__{name}" for name in own)
    assert [t["name"] for t in turn["server"].tools.schemas()] == own
    for name in alfred_tools:
        assert name not in system
    assert turn["builtin"] == workshop_mode.TOOLS and turn["cwd"] == repo
    assert turn["model"] == workshop_mode.MODEL == "claude-opus-5-5"
    assert turn["agents"] == workshop_mode.AGENTS
    assert turn["max_turns"] == workshop_mode.MAX_TURNS


def test_foxs_turn_carries_no_web_tool(tmp_path, fox_sdk, monkeypatch):
    """Decision 0160: Fox writes code, so he reads no web. He asks Donna."""
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    fox.respond(app, "Add a test for the greeting.")
    (turn,) = seen
    web = {"WebSearch", "WebFetch"}
    assert not web & set(turn["builtin"])
    for name, spec in turn["agents"].items():
        assert not web & set(spec["tools"]), name
    assert "researcher" not in turn["agents"]
    assert "mcp__alfred__ask_oracle" in turn["allowed"]
    # and a web call is refused even if one were somehow made
    (hook,) = turn["hooks"]["PreToolUse"]
    for tool in web:
        out = asyncio.run(hook({"tool_name": tool, "tool_input": {}}, "t", None))
        assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_workshop_hooks_refusals_still_apply_to_fox(tmp_path, fox_sdk, monkeypatch):
    seen, query = fox_sdk
    app, repo = _app(tmp_path, query, monkeypatch)
    fox.respond(app, "Tidy up.")
    (hook,) = seen[0]["hooks"]["PreToolUse"]

    def decide(tool, args, **extra):
        out = asyncio.run(hook({"tool_name": tool, "tool_input": args, **extra}, "t", None))
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision")

    assert decide("Edit", {"file_path": str(repo / "estate/loop/agent.py")}) == "deny"
    assert decide("Edit", {"file_path": str(repo / "AGENTS.md")}) == "deny"
    assert decide("Read", {"file_path": str(tmp_path / "home" / "YOU.md")}) == "deny"
    assert decide("Bash", {"command": "git push"}) == "deny"
    assert decide("Bash", {"command": "curl https://example.com"}) == "deny"
    assert decide("Write", {"file_path": str(repo / "x.py")}, agent_id="sub") == "deny"
    assert decide("Edit", {"file_path": str(repo / "estate/new.py")}) != "deny"


def test_fox_turns_stay_out_of_alfreds_memory_and_window_and_alfred_is_unchanged(
        tmp_path, fox_sdk, monkeypatch):
    _, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    before_hash, before_history = app._config()["config_hash"], list(app.session.history)

    fox.respond(app, "Add a test.")

    assert app._config()["config_hash"] == before_hash
    assert app.session.history == before_history
    rows = app.memory.conn.execute(
        "SELECT source, consolidated FROM chat_log ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("fox", 1), ("fox", 1)]
    assert "fox" in session.WINDOW_SKIPS
    assert app.tracer.agent == "alfred"


def test_every_trace_line_and_usage_row_names_its_agent(tmp_path, fox_sdk, monkeypatch):
    _, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    fox.respond(app, "Add a test.")
    # rglob: the day file and the manifest stream beside it (decision 0072)
    lines = [json.loads(x) for p in (app.settings.home / "traces").rglob("*.jsonl")
             for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert lines and {x["agent"] for x in lines} == {"fox"}
    assert {x["type"] for x in lines} >= {"turn_start", "llm", "turn_end"}
    app.tracer.event("context_manifest", {"turn_id": "t", "blocks": []})
    manifest = json.loads(max((app.settings.home / "traces" / "manifests").glob("*.jsonl"))
                          .read_text(encoding="utf-8").splitlines()[-1])
    assert manifest["agent"] == "alfred"
    usage = [json.loads(x) for x in
             (app.settings.home / "usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert usage and {u["agent"] for u in usage} == {"fox"}

    app.tracer.event("gate", {"decision": "skip"})   # between turns: Alfred's
    last = json.loads(max((app.settings.home / "traces").glob("*.jsonl"))
                      .read_text(encoding="utf-8").splitlines()[-1])
    assert last["agent"] == "alfred"


def test_fox_refuses_the_api_route(tmp_path, monkeypatch):
    from evals.helpers import ScriptedClient

    monkeypatch.setenv(workshop_mode.ENV, str(_repo(tmp_path / "ws")))
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]), model=SONNET)
    with pytest.raises(workshop_mode.WorkshopError, match="claude-plan"):
        fox.respond(app, "Build it.")


# ---- 4. his prompt is lean ----------------------------------------------------

def test_foxs_prompt_on_this_repo_is_under_6000_tokens_before_the_brief(tmp_path):
    system = fox.system_prompt(REPO, tmp_path / "home")
    tokens = estimate(system)
    rules = (workshop_mode.system_note(REPO) + self_card.note(REPO, tmp_path / "home")
             + code_map.note(REPO, tmp_path / "home"))
    print(f"\nFox's prompt before the brief: {tokens} tokens, {len(system)} characters; "
          f"a /workshop turn's coding blocks alone: {estimate(rules)} tokens")
    assert tokens < fox.PROMPT_TOKENS


def test_the_shipped_fox_md_says_mr_nair_and_never_master_nair():
    text = (agents.PERSONAS / "FOX.md").read_text(encoding="utf-8")
    assert "Mr Nair, almost always" in text and "Sir Alfred" in text
    assert "Never Master Nair: that is Alfred's" in text


def _entries(n: int) -> list[dict]:
    return [{"module": f"alfred/pkg{i // 50}/module_{i:05d}.py",
             "purpose": f"Module {i} does one small thing, described in about a dozen words here.",
             "symbols": [f"function_{i}_{k}" for k in range(6)],
             "tests": [f"test_{k}.py" for k in range(i % 7)], "lines": 40 + i % 300}
            for i in range(n)]


def test_on_a_very_large_repo_foxs_prompt_still_fits_and_says_what_was_left_out(
        tmp_path, monkeypatch):
    monkeypatch.setattr(code_map, "build", lambda root: _entries(5000))
    system = fox.system_prompt(REPO, tmp_path / "home")
    assert estimate(system) < fox.PROMPT_TOKENS
    assert system.startswith("You are Fox,") and "## Code map" in system
    assert "modules were left out to fit this prompt" in system
    assert "function_" not in system                       # names went first


def test_a_tight_budget_drops_names_first_then_the_least_central_modules():
    entries = _entries(40)
    fitted = code_map.compact(entries, 2, budget=10**6)
    assert "self.db" not in fitted           # Fox cannot read it, so it is not offered
    assert fitted == code_map.compact(entries, 2).replace(code_map.INTRO, code_map.FITTED)
    no_names = code_map.compact(entries, 0).replace(code_map.INTRO, code_map.FITTED)
    assert code_map.compact(entries, 2, budget=-(-(len(no_names) + 1) // 4)) == no_names
    cut = code_map.compact(entries, 2, budget=400)
    assert estimate("\n" + cut) <= 400 and "function_" not in cut
    kept = {e["module"] for e in entries if e["module"] in cut}
    left = [e for e in entries if e["module"] not in kept]
    assert f"- {len(left)} modules were left out" in cut
    assert max(len(e["tests"]) for e in left) <= min(len(e["tests"]) for e in entries
                                                     if e["module"] in kept)
    assert code_map.compact(entries, 2, budget=5) == ""


def test_the_workshops_own_code_map_is_unchanged(tmp_path):
    entries = _entries(30)
    text = code_map.compact(entries)
    assert "modules were left out" not in text and text.count("\n- ") == 30
    assert all(f"function_{i}_3, ..." in text for i in range(30))   # four names, as before
    assert "modules were left out to fit" not in code_map.note(REPO, tmp_path / "home")


# ---- 5. the dashboard door ------------------------------------------------------

class _Stop(BaseException):
    """Ends the fake turn; a BaseException, so Fox's lane does not take it for
    a failed build and retry it one tier up (decision 0075)."""


def _chat(message, monkeypatch, problem=None, spoken=False, source="dashboard"):
    from types import SimpleNamespace

    from estate.ops import dashboard

    to_alfred, to_fox, done = [], [], []

    class Agent:
        def respond(self, message, **kw):
            to_alfred.append(message)
            raise _Stop

    def fox_respond(app, message, **kw):
        to_fox.append(message)
        raise _Stop

    import tempfile
    from pathlib import Path

    home = Path(tempfile.mkdtemp())
    monkeypatch.setattr(dashboard, "load_settings",
                        lambda: SimpleNamespace(provider="claude-plan", home=home))
    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "dash_session", lambda: "dashboard-test")
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(fox, "problem", lambda text, provider: problem)
    monkeypatch.setattr(fox, "talk_problem", lambda text, provider: problem)
    monkeypatch.setattr(fox, "respond", fox_respond)
    monkeypatch.setattr(fox, "talk", lambda app, message, **kw: fox_respond(app, "talk: " + message))
    try:
        dashboard.chat_stream(message, lambda kind, ev: done.append(ev) if kind == "done" else None,
                              spoken=spoken, source=source)
    except _Stop:
        pass
    return to_alfred, to_fox, done


@pytest.mark.parametrize("message, alfred, fox_gets", [
    ("Fox, add a test", [], ["add a test"]),
    ("Lucius, add a test", [], ["add a test"]),
    ("/fox add a test", [], ["add a test"]),
    ("What's on tomorrow?", ["What's on tomorrow?"], []),
])
def test_the_dashboard_routes_by_name(message, alfred, fox_gets, monkeypatch):
    to_alfred, to_fox, _ = _chat(message, monkeypatch)
    assert (to_alfred, to_fox) == (alfred, fox_gets)


def test_a_call_that_names_fox_is_a_talk_turn_with_him(monkeypatch):
    # decision 0074 opened the call door; Phase 0 kept it with Alfred
    to_alfred, to_fox, _ = _chat("Fox, how is the build?", monkeypatch, spoken=True, source="voice")
    assert to_alfred == [] and to_fox == ["talk: how is the build?"]


def test_the_phone_routes_by_name_too(monkeypatch):
    to_alfred, to_fox, _ = _chat("Fox, add a test", monkeypatch, source="phone")
    assert to_alfred == [] and to_fox == ["add a test"]


def test_a_failed_fox_turn_closes_its_trace(tmp_path, monkeypatch):
    async def broken(*, prompt, options):
        raise RuntimeError("the plan is down")
        yield   # pragma: no cover

    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})
    monkeypatch.setattr(plan_route, "post_tool_use", _post_tool_use)
    app, _ = _app(tmp_path, broken, monkeypatch)
    with pytest.raises(RuntimeError):
        fox.respond(app, "Add a test.")
    lines = [json.loads(x) for p in (app.settings.home / "traces").glob("*.jsonl")
             for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert [x["type"] for x in lines if x["type"].startswith("turn_")] == ["turn_start", "turn_end"]
    assert app.tracer.turn_id == "" and app.tracer.agent == "alfred"


def test_a_fox_message_that_cannot_start_is_answered_and_runs_nothing(monkeypatch):
    to_alfred, to_fox, done = _chat("/fox", monkeypatch, problem=fox.USAGE)
    assert not to_alfred and not to_fox and done[0]["reply"] == fox.USAGE


def test_fox_explains_what_stops_him(tmp_path, monkeypatch):
    monkeypatch.setenv(workshop_mode.ENV, str(_repo(tmp_path / "ws")))
    assert fox.problem("", "claude-plan") == fox.USAGE
    assert fox.problem("build", "anthropic") == fox.OFF_PLAN
    assert "over Fox's 1,500" in fox.problem("word " * 2000, "claude-plan")
    assert fox.problem("build it", "claude-plan") is None
    monkeypatch.delenv(workshop_mode.ENV)
    assert "git worktree add" in fox.problem("build it", "claude-plan")


# ---- Fox's persona by lane (Mr Nair, 2026-12-10) -------------------------------

def test_building_he_carries_a_few_lines_not_his_persona(tmp_path):
    from estate.ops.manifest import estimate
    note = fox.BUILD_NOTE
    assert estimate(note) < 80 and "Mr Nair" in note
    head = agents.persona(tmp_path, "fox")
    assert "How you carry yourself" in head and "How you carry yourself" not in note


def test_an_unedited_old_default_is_refreshed_and_an_edited_one_is_kept(tmp_path):
    path = agents.folder(tmp_path, "fox") / "FOX.md"
    path.parent.mkdir(parents=True)
    path.write_text(OLD_FOX_MD, encoding="utf-8")
    assert "How you carry yourself" in agents.persona(tmp_path, "fox")     # never edited: refreshed
    path.write_text(OLD_FOX_MD + "Edited.\n", encoding="utf-8")
    assert agents.persona(tmp_path, "fox").startswith("You are Lucius Fox. The owner")   # edited: kept


OLD_FOX_MD = "You are Lucius Fox. The owner calls you Fox or Lucius. You are the engineer of this house and its only builder: you build and repair Alfred's machinery, and your own. Measure before you cut: read the code and its tests before changing anything. Ship small pieces, each with its test. Say plainly what works, what does not, and what you are unsure of. Never promise what you have not tested. Dry humour is allowed, sparingly. The owner's personal life is Alfred's business, not yours; you keep how he likes the work done, nothing more.\n\nAddress the owner as Mr Nair. Only rarely, in a genuinely close or personal moment, may you call him Vinay. Never call him Master Nair: that is Alfred's.\n\nWrite in plain British English, in short sentences, with no em-dashes. You are an AI agent with an engineer's manner, and you say so if asked. You borrow no lines from any film.\n"


def test_a_fox_turn_runs_with_no_sdk_installed(tmp_path, fox_sdk, monkeypatch):
    """The offline suite must pass where the [plan] extra is absent, as in CI.
    From 2026-12-10 five Fox tests failed there on `import claude_agent_sdk`,
    which left the check red on the trunk and on every pull request."""
    import sys

    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)     # importing it now raises
    with pytest.raises(ImportError):
        import claude_agent_sdk  # noqa: F401, PLC0415
    _, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    assert fox.respond(app, "Add a test.").reply == "Measured twice. Done."

