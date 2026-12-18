"""DETERMINISTIC EVAL: "Promote to eval" keeps a turn as a golden fixture candidate (decision 0013).

POST /api/turns/<id>/promote writes the turn's input, tool calls and reply to
evals/deterministic/golden/pending/, with the same refusals as
`estate golden save`. The replay eval reads only golden/*.json, so a
candidate is never replayed until the owner moves it up.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from estate.ops import dashboard, golden
from evals.helpers import ScriptedClient, make_alfred, response, serve, text_block, tool_block

GATE = '{"retrieve": false, "query": "", "reason": "x"}'


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("ESTATE_HOME", str(home))
    monkeypatch.setattr(golden, "PENDING_DIR", tmp_path / "golden" / "pending")
    script = [response([text_block(GATE)]),
              response([tool_block("create_event", {"title": "Swim", "start": "2026-03-07T08:00"}, "tu_1")],
                       "tool_use"),
              response([text_block("Booked your swim.")])]
    make_alfred(home, client=ScriptedClient(script), approvals=False).respond("Book a swim on Saturday at 8")
    return home


def _turn_id(home):
    return json.loads(next((home / "traces").glob("*.jsonl")).read_text().splitlines()[0])["turn_id"]


def test_promote_writes_a_candidate_with_input_calls_and_reply(home, tmp_path):
    out = dashboard.promote_turn(_turn_id(home))
    assert out["ok"] is True
    fixture = json.loads((tmp_path / "golden" / "pending" / f"{_turn_id(home)}.json").read_text())
    assert fixture["message"] == "Book a swim on Saturday at 8"
    assert [(c["tool"], c["outcome"]) for c in fixture["calls"]] == [("create_event", "ran")]
    assert fixture["candidate"] is True and fixture["reply_text"] == "Booked your swim."


def test_a_refusal_is_an_answer_and_writes_nothing(home, tmp_path):
    out = dashboard.promote_turn("t_0000000000000000")
    assert out["ok"] is False and "No turn" in out["error"]
    assert not (tmp_path / "golden" / "pending").exists()


def test_the_post_route_answers(home, tmp_path):
    httpd = serve(dashboard.Handler)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/turns/{_turn_id(home)}/promote"
        req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=10) as answer:
            assert json.loads(answer.read())["ok"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert (tmp_path / "golden" / "pending" / f"{_turn_id(home)}.json").exists()


def test_the_replay_never_reads_a_pending_candidate():
    assert golden.PENDING_DIR.parent == golden.GOLDEN_DIR
    from evals.deterministic import test_golden_trajectories as replay

    assert all(p.parent == replay.GOLDEN for p in replay.FIXTURES)
