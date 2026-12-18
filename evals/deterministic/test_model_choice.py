"""DETERMINISTIC EVAL -- listing and choosing models, on the plan and the API.

  1. the plan's list comes from what Claude Code reports, one entry per model,
     with its short name; a failed read keeps the last saved list and says why
  2. the catalog and the provider list offer the plan, and its main models are
     pinned for the chat switcher from the saved list, with no live call
  3. a short name ("haiku", "opus 4.8") is matched to an id on the live list;
     a name the list does not have is refused rather than saved
  4. choosing a model works by Alfred's tool, by /model, and by the Models
     page (apply_provider on the plan); a turn that switched rebuilds the agent

Every list here is a fixed fake. Nothing calls Claude Code or the network.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate import integrations
from estate.loop import plan_route
from estate.ops import catalog
from evals.helpers import ScriptedClient, make_alfred

RAW = [  # the shape of ClaudeSDKClient.get_server_info()["models"]
    {"value": "default", "resolvedModel": "claude-opus-5-5", "displayName": "Default (recommended)"},
    {"value": "opus", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5"},
    {"value": "sonnet", "resolvedModel": "claude-sonnet-5-5", "displayName": "Sonnet 5.5"},
    {"value": "haiku", "resolvedModel": "claude-haiku-5-5", "displayName": "Haiku 5.5"},
    {"value": "claude-opus-4-8", "resolvedModel": "claude-opus-4-8", "displayName": "Opus 4.8",
     "overflow": True},
]
IDS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-4-8"]


@pytest.fixture
def plan(tmp_path, monkeypatch):
    """On the plan, with a private home and .env, and Claude Code faked."""
    home = tmp_path / "home"
    home.mkdir()
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    monkeypatch.setenv("ESTATE_HOME", str(home))
    monkeypatch.setenv("ESTATE_PROVIDER", "claude-plan")
    monkeypatch.setenv("ESTATE_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("ESTATE_SMALL_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(integrations, "_env_path", lambda: env)
    monkeypatch.setattr(plan_route, "available", lambda: True)
    monkeypatch.setattr(plan_route, "_fetch_models", lambda: RAW)
    monkeypatch.setattr(plan_route, "_models", {"at": 0.0, "models": None, "error": None})
    return home


# ---- 1. the plan's list ----------------------------------------------------

def test_one_entry_per_model_with_its_short_name():
    models = plan_route.parse_models(RAW)
    assert [m["id"] for m in models] == IDS
    assert models[0]["alias"] == "opus" and models[0]["main"] is True
    assert models[0]["name"] == "Opus 5.5" and "from_default" not in models[0]
    assert models[-1]["main"] is False and all(m["plan"] for m in models)


def test_a_good_read_is_saved_and_a_failed_one_falls_back_to_it(plan):
    first = plan_route.list_models(plan)
    assert first["listed"] and [m["id"] for m in first["models"]] == IDS
    assert json.loads((plan / plan_route.MODELS_FILE).read_text())[0]["id"] == "claude-opus-5-5"

    def broken():
        raise RuntimeError("not signed in")
    again = plan_route.list_models(plan, use_cache=False, fetch=broken)
    assert not again["listed"] and "not signed in" in again["error"]
    assert [m["id"] for m in again["models"]] == IDS


# ---- 2. the plan in the catalog, the provider list and the pins -----------

def test_the_catalog_lists_the_plan_live(plan):
    found = catalog.list_models("claude-plan", use_cache=False)
    assert found["listed"] and found["endpoint"] == "Claude Code"
    assert [m["id"] for m in found["models"]] == IDS and found["model"] == "claude-opus-5-5"


def test_the_plan_is_offered_and_its_main_models_are_pinned(plan):
    from estate.ops import settings_api

    plan_route.list_models(plan)
    specs = catalog.default_pinned_specs()
    assert specs[:3] == [f"claude-plan:{i}" for i in IDS[:3]]
    assert "claude-plan:claude-opus-4-8" not in specs   # "more" models stay unpinned
    assert settings_api.settings_info()["providers"][0] == {"name": "claude-plan"}


# ---- 3. matching a name ------------------------------------------------------

@pytest.mark.parametrize("said, model", [
    ("haiku", "claude-haiku-5-5"), ("opus", "claude-opus-5-5"), ("Sonnet 5.5", "claude-sonnet-5-5"),
    ("opus 4.8", "claude-opus-4-8"), ("claude-opus-4-8", "claude-opus-4-8"), ("gpt-6", None),
])
def test_a_short_name_finds_its_model(said, model):
    assert integrations.match_model(said, plan_route.parse_models(RAW)) == model


def test_an_unknown_name_is_refused_and_the_list_shown(plan):
    switched, message = integrations.switch_model("gpt-6")
    assert not switched and "No model matches" in message and "claude-haiku-5-5" in message


# ---- 4. choosing, three ways ----------------------------------------------

def test_alfreds_tool_lists_then_switches(plan, tmp_path):
    app = make_alfred(tmp_path / "app", client=ScriptedClient([]))
    tool = app.tools._tools["choose_model"]
    assert "claude-sonnet-5-5" in tool.fn() and "Also available" in tool.fn()
    assert "Switched to claude-haiku-5-5" in tool.fn(model="haiku")
    assert "ESTATE_MODEL='claude-haiku-5-5'" in integrations._env_path().read_text()


def test_model_command_lists_and_switches(plan, monkeypatch):
    from estate.ops import browser_agent, dashboard

    rebuilt = []
    monkeypatch.setattr(browser_agent, "current", lambda: object())
    monkeypatch.setattr(browser_agent, "rebuild", lambda: rebuilt.append(1))
    done = []
    dashboard.chat_stream("/model", lambda k, ev: done.append(ev) if k == "done" else None)
    assert "Models on the Claude plan" in done[-1]["reply"] and not rebuilt
    dashboard.chat_stream("/model sonnet", lambda k, ev: done.append(ev) if k == "done" else None)
    assert "claude-sonnet-5-5" in done[-1]["reply"] and rebuilt == [1]


def test_the_models_page_switches_a_plan_model(plan, monkeypatch):
    from estate.ops import browser_agent

    monkeypatch.setattr(browser_agent, "current", lambda: None)
    result = integrations.apply_provider("claude-plan", model="claude-opus-4-8",
                                         small_model="claude-haiku-5-5")
    assert result.ok and "ESTATE_MODEL='claude-opus-4-8'" in integrations._env_path().read_text()


def test_a_turn_that_chose_a_model_rebuilds_the_agent(plan):
    from estate.ops import dashboard

    agent = SimpleNamespace(settings=SimpleNamespace(
        provider="claude-plan", model="claude-opus-5-5", small_model="claude-haiku-5-5"))
    assert dashboard._switched(agent) is False
    integrations.switch_model("sonnet")
    assert dashboard._switched(agent) is True


def test_the_chat_switcher_asks_before_leaving_the_plan():
    source = (Path(__file__).resolve().parents[2] / "estate/ops/static/js/dock.js").read_text()
    body = source[source.index("async function switchTo("):]
    assert body.index('st.provider === "claude-plan"') < body.index('postJSON("/api/providers"')
    assert "confirm(" in body[:body.index('postJSON("/api/providers"')]
