"""DETERMINISTIC EVAL: each agent's talk model (decision 0158, item 2).

A pick made on the dashboard is saved, read by that agent's talk turn on the
plan route, and read by nothing that routes a build.
"""

from __future__ import annotations

import inspect
import json
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from estate.loop import plan_route
from estate.ops import dashboard
from estate.runtime import agents, fox, jobs, peers, talk_models, tree
from evals.helpers import serve


@pytest.mark.parametrize("agent", talk_models.AGENTS)
def test_a_pick_is_saved_read_back_and_cleared(tmp_path, agent):
    assert talk_models.read(tmp_path) == {name: None for name in talk_models.AGENTS}
    saved = talk_models.save(tmp_path, agent, jobs.FABLE)
    assert saved == talk_models.read(tmp_path)
    assert saved == {name: jobs.FABLE if name == agent else None for name in talk_models.AGENTS}
    assert talk_models.model_for(tmp_path, agent, "the-default") == jobs.FABLE
    assert talk_models.save(tmp_path, agent, "")[agent] is None
    assert talk_models.model_for(tmp_path, agent, "the-default") == "the-default"


def test_the_file_is_in_the_agents_folder_and_nothing_else_is_written(tmp_path):
    talk_models.save(tmp_path, agents.FOX, tree.HAIKU)
    written = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file())
    assert written == ["agents/talk_models.json"]


@pytest.mark.parametrize("agent, model", [("nobody", jobs.OPUS), (None, jobs.OPUS),
                                          (agents.FOX, "made-up-model"), (agents.FOX, None)])
def test_an_unknown_agent_or_model_is_refused(tmp_path, agent, model):
    with pytest.raises(ValueError):
        talk_models.save(tmp_path, agent, model)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", '{"fox": ["x"]}', ""])
def test_a_corrupt_file_reads_as_no_picks(tmp_path, text):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / talk_models.FILE).write_text(text, encoding="utf-8")
    assert talk_models.read(tmp_path) == {name: None for name in talk_models.AGENTS}


def _build_routing() -> list:
    """Every model choice a build makes (decision 0150)."""
    slices = [{"size": "tiny"}, {"size": "small"}, {"size": "large"},
              {"size": "large", "why_large": "a made-up reason"}]
    return [*(tree.pick(sl) for sl in slices),
            *(tree.step_up(model) for model in tree.LADDER),
            jobs.pick_model("fix a typo"),
            jobs.pick_model("build a made-up feature " * 40)]


def test_a_talk_pick_does_not_change_how_fox_builds(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    before = _build_routing()
    for agent in talk_models.AGENTS:
        talk_models.save(tmp_path, agent, jobs.FABLE)
    assert _build_routing() == before
    for module in (tree, jobs):
        assert "talk_models" not in inspect.getsource(module)
    assert "talk_models" not in inspect.getsource(fox.respond)


class _Reached(Exception):
    pass


def _app(home, provider=plan_route.PROVIDER):
    tracer = SimpleNamespace(event=lambda *a, **k: None, end_turn=lambda *a: None, agent="")
    return SimpleNamespace(settings=SimpleNamespace(home=home, provider=provider, model="own-model"),
                           tracer=tracer, client=None)


@pytest.mark.parametrize("module, talk", [
    (fox, lambda app: fox.talk(app, "hello")),
    (peers, lambda app: peers.respond(app, agents.ORACLE, "hello")),
    (peers, lambda app: peers.respond(app, agents.GORDON, "hello")),
])
def test_a_talk_turn_runs_on_the_saved_pick(tmp_path, monkeypatch, module, talk):
    from contextlib import nullcontext

    ran_on = []

    def run_turn(client, *, model, **kwargs):
        ran_on.append(model)
        raise _Reached

    monkeypatch.setattr(module.plan_route, "run_turn", run_turn)
    monkeypatch.setattr(module, "talk_prompt", lambda *a: "a made-up prompt")
    if module is peers:
        monkeypatch.setattr(peers, "act", lambda *a: None)
    app = _app(tmp_path)
    app.tracer.turn = lambda *a, **k: nullcontext()
    for agent in talk_models.AGENTS:
        talk_models.save(tmp_path, agent, tree.HAIKU)
    with pytest.raises(_Reached):
        talk(app)
    assert ran_on == [tree.HAIKU]


def test_alfred_takes_his_pick_for_one_turn_on_the_plan_route_only(tmp_path):
    talk_models.save(tmp_path, agents.ALFRED, jobs.FABLE)
    app = _app(tmp_path)
    with dashboard._talk_pick(app):
        assert app.settings.model == jobs.FABLE
    assert app.settings.model == "own-model"
    with pytest.raises(_Reached), dashboard._talk_pick(app):
        raise _Reached
    assert app.settings.model == "own-model"
    other = _app(tmp_path, provider="anthropic")
    with dashboard._talk_pick(other):
        assert other.settings.model == "own-model"
    assert "with _talk_pick(agent):" in inspect.getsource(dashboard._chat_turn)


def _post(server, body: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_address[1]}/api/talk-model",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test_the_route_saves_lists_the_change_and_refuses_a_bad_model(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    noted = []
    from estate.ops import switchboard

    monkeypatch.setattr(switchboard, "note_change", lambda home, what, by="you": noted.append(what))
    server = serve(dashboard.Handler)
    try:
        status, out = _post(server, {"agent": "fox", "model": jobs.OPUS})
        assert status == 200 and out["ok"] is True
        assert out["talk"]["agents"]["fox"]["model"] == jobs.OPUS
        assert out["talk"]["note"] == talk_models.NOTE
        status, out = _post(server, {"agent": "fox", "model": "made-up-model"})
        assert status == 400 and out["ok"] is False and out["error"]
    finally:
        server.shutdown()
        server.server_close()
    assert talk_models.read(tmp_path)["fox"] == jobs.OPUS
    assert noted == [f"Models: Fox talks on {jobs.OPUS}"]


def test_the_command_page_is_sent_the_picks(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    assert dashboard.command_data()["talk"] == talk_models.payload(tmp_path)

    def broken(home):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(talk_models, "payload", broken)
    assert dashboard.command_data()["talk"] is None
