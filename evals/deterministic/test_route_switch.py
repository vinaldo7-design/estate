"""DETERMINISTIC EVAL -- switching between the Claude plan and the API, and
the no-em-dash house style.

Switching (estate/integrations.py switch_route, estate/tools/route_switch.py):
  1. going to the API costs money, so it needs a confirmation; without one
     nothing changes and the reply carries the cost warning
  2. going back to the plan needs none, and remembers which API to return to
  3. a route that cannot answer (no key, no plan installed) is refused
  4. Alfred has the tool, and its description says to use it only when asked
  5. the dashboard's /route command and /api/route switch, and the agent is
     rebuilt so the next message runs on the new route; a turn in which Alfred
     switched also rebuilds it

Style (estate/runtime/style.py):
  6. no reply carries an em-dash, on any channel, but code keeps its own
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from estate import integrations
from estate.loop import plan_route
from estate.runtime import style
from estate.runtime.style import DASH, no_em_dashes
from evals.helpers import ScriptedClient, make_alfred, response, text_block

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A private .env, with every variable the switch writes restored after."""
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr(integrations, "_env_path", lambda: path)
    monkeypatch.setenv("ESTATE_PROVIDER", "claude-plan")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv(integrations.ROUTE_API_PROVIDER, "")
    monkeypatch.setattr(plan_route, "available", lambda: True)
    return path


# ---- 1. the API only with a yes ---------------------------------------------

def test_going_to_the_api_without_a_yes_changes_nothing(env):
    switched, message = integrations.switch_route("api")
    assert not switched and "costs real money" in message
    assert integrations.current_route() == "plan" and "ESTATE_PROVIDER" not in env.read_text()


def test_going_to_the_api_with_a_yes_switches_and_persists(env):
    switched, message = integrations.switch_route("api", confirmed=True)
    assert switched and "billed to your key" in message
    assert integrations.current_route() == "api"
    assert "ESTATE_PROVIDER='anthropic'" in env.read_text()


# ---- 2. back to the plan, no yes needed -------------------------------------

def test_back_to_the_plan_needs_no_yes_and_remembers_the_api(env, monkeypatch):
    monkeypatch.setenv("ESTATE_PROVIDER", "openai")
    switched, _ = integrations.switch_route("plan")
    assert switched and integrations.current_route() == "plan"
    assert "ESTATE_API_PROVIDER='openai'" in env.read_text()


def test_already_there_says_so(env):
    switched, message = integrations.switch_route("plan")
    assert not switched and "Already" in message


# ---- 3. a route that cannot answer is refused -------------------------------

def test_no_key_no_api(env, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    switched, message = integrations.switch_route("api", confirmed=True)
    assert not switched and "ANTHROPIC_API_KEY" in message


def test_no_plan_installed_no_plan(env, monkeypatch):
    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.setattr(plan_route, "available", lambda: False)
    switched, message = integrations.switch_route("plan")
    assert not switched and "not installed" in message


def test_an_unknown_route_is_refused(env):
    assert integrations.switch_route("gpt")[0] is False


# ---- 4. Alfred's tool ------------------------------------------------------

def test_alfred_has_the_tool_and_is_told_when_to_use_it(tmp_path, env):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    tool = app.tools._tools["switch_route"]
    assert "ONLY" in tool.description and "never on your own initiative" in tool.description
    assert "costs real money" in tool.fn(route="api")
    assert integrations.current_route() == "plan"            # the first call never switches
    assert "Switched" in tool.fn(route="api", confirmed=True)


# ---- 5. the dashboard ------------------------------------------------------

def _done(message: str, monkeypatch) -> tuple[dict, list]:
    from estate.ops import browser_agent, dashboard

    rebuilt = []
    monkeypatch.setattr(browser_agent, "current", lambda: object())
    monkeypatch.setattr(browser_agent, "rebuild", lambda: rebuilt.append(1))
    done = []
    dashboard.chat_stream(message, lambda kind, ev: done.append(ev) if kind == "done" else None)
    return done[-1], rebuilt


def test_route_command_reports_and_switches(env, monkeypatch):
    out, rebuilt = _done("/route", monkeypatch)
    assert "Claude plan" in out["reply"] and not rebuilt
    out, rebuilt = _done("/route api", monkeypatch)         # typed by Vinay: his yes
    assert "Switched to the API" in out["reply"] and rebuilt == [1]
    assert integrations.current_route() == "api"


def test_the_plan_card_switches_through_the_same_door(env, monkeypatch):
    from estate.ops import browser_agent, dashboard

    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.setattr(browser_agent, "current", lambda: None)
    out = dashboard.route_action({"route": "plan"})
    assert out["ok"] and integrations.current_route() == "plan"
    source = (ROOT / "estate/ops/static/js/models.js").read_text(encoding="utf-8")
    assert "function planCard(" in source and 'postJSON("/api/route"' in source


def test_a_turn_that_switched_rebuilds_the_agent(env, monkeypatch):
    from estate.ops import browser_agent, dashboard

    class Agent:
        settings = SimpleNamespace(provider="claude-plan")

        def respond(self, message, **kw):
            integrations.switch_route("api", confirmed=True)   # what the tool does
            return SimpleNamespace(reply="Done, switched.", tool_calls=[], iterations=1,
                                   read_first=[], used=[], receipt=None)

    rebuilt = []
    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(browser_agent, "current", lambda: object())
    monkeypatch.setattr(browser_agent, "rebuild", lambda: rebuilt.append(1))
    try:
        dashboard.chat_stream("switch to the API, yes", lambda kind, ev: None)
    except Exception:   # the stand-in result lacks fields the done card reads
        pass
    assert rebuilt == [1]


def test_settings_say_which_route_is_live(env):
    from estate.ops import settings_api

    info = settings_api.settings_info()
    assert info["route"] == "plan" and info["plan_available"] is True


# ---- 6. no em-dashes -------------------------------------------------------

@pytest.mark.parametrize("before, after", [
    (f"It works {DASH} mostly.", "It works, mostly."),
    (f"Done {DASH} The next step is X.", "Done. The next step is X."),
    (f"{DASH} first\n{DASH} second", "- first\n- second"),
    (f"word{DASH}word", "word, word"),
    (f"see `a {DASH} b` here", f"see `a {DASH} b` here"),
    (f"```\nx {DASH} y\n```\nok {DASH} fine", f"```\nx {DASH} y\n```\nok, fine"),
    ("no dash at all", "no dash at all"),
])
def test_the_rewrite(before, after):
    assert no_em_dashes(before) == after


def test_a_reply_never_reaches_any_channel_with_an_em_dash(tmp_path):
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block(f"Sure {DASH} it is done {DASH} enjoy.")])])
    app = make_alfred(tmp_path / "home", client=client)
    streamed = []
    result = app.respond("what can you do?", observer=lambda kind, ev: streamed.append((kind, ev)))
    assert DASH not in result.reply and result.reply == "Sure, it is done, enjoy."
    stored = app.memory.conn.execute(
        "SELECT content FROM chat_log WHERE role='assistant'").fetchone()[0]
    assert DASH not in stored
    assert all(DASH not in ev.get("delta", "") for kind, ev in streamed if kind == "text")


def test_the_prompt_asks_for_no_em_dashes(tmp_path):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    assert style.RULE.strip() in app.session.build_system("hi")


def test_a_streamed_piece_is_cleaned_too():
    assert style.streamed(f"a {DASH} b") == "a, b"


def test_command_replies_in_the_dashboard_are_cleaned(monkeypatch):
    from estate.ops import commands

    monkeypatch.setattr(commands, "describe", lambda: f"`/gather` {DASH} the morning gather")
    out, _ = _done("/help", monkeypatch)
    assert DASH not in out["reply"]
