"""DETERMINISTIC EVAL: every routing decision keeps its reason, and route-replay lists them (decision 0016).

Each ledger row keeps the reason, the signal, the owner's own model and the
sizer's size before escalation or stickiness. `make route-replay N=20`
(estate/ops/route_replay.py) lists the last N rows with the model that
answered and the other choice. It reads a file; no model is called.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from estate.ops import route_replay
from estate.runtime import model_router as mr
from evals.helpers import make_alfred, response, text_block


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(mr.MODE_ENV, raising=False)
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)


def _rows(home):
    return [json.loads(x) for x in (home / mr.LEDGER).read_text().splitlines()]


def _client():
    return SimpleNamespace(messages=SimpleNamespace(
        create=lambda **kw: response([text_block("ok")])))


def test_every_row_keeps_its_reason_own_model_and_size_alone(tmp_path, monkeypatch):
    app = make_alfred(tmp_path / "home", client=_client(), model="my-model")
    app.respond("hi")
    monkeypatch.setenv(mr.MODE_ENV, "on")
    app.respond("hi")
    shadow, on = _rows(tmp_path / "home")
    for row in (shadow, on):
        assert row["reason"] and row["own"] == "my-model" and row["alone"] == "quick"
    assert (shadow["used"], route_replay.other_choice(shadow)) == ("my-model", mr.TABLE["quick"])
    assert (on["used"], route_replay.other_choice(on)) == (mr.TABLE["quick"], "my-model")


def test_the_listing_shows_the_last_n_with_both_choices(tmp_path):
    rows = [{"ts": f"2026-12-08T09:{i:02d}:00+0800", "turn_id": f"t{i}", "mode": "shadow",
             "size": "standard", "alone": "standard", "pick": mr.TABLE["standard"],
             "used": mr.TABLE["deep"], "own": mr.TABLE["deep"], "applied": False,
             "reason": "an everyday ask", "signal": ""} for i in range(25)]
    rows[-1].update(size="deep", alone="standard", escalated=True,
                    reason="one size up from the last turn: the loop guard caught a repeat",
                    signal="the loop guard caught a repeated call last turn",
                    pick=mr.TABLE["deep"])
    (tmp_path / mr.LEDGER).write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")

    found = route_replay.rows(tmp_path, 20)
    assert len(found) == 20 and found[-1]["turn_id"] == "t24"
    text = route_replay.render(found)
    assert "t4 " not in text and "t5 " in text
    assert "answered Opus 5.5  other Sonnet 5.5" in text
    assert "deep (alone: standard)" in text and "other Opus 5.5 (same)" in text
    assert "signal: the loop guard" in text


def test_an_empty_ledger_says_so(tmp_path):
    assert "No routed turns yet" in route_replay.render(route_replay.rows(tmp_path))


def test_the_command_reads_n_and_calls_no_model(tmp_path, monkeypatch, capsys):
    from estate import config
    monkeypatch.setattr(config, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    (tmp_path / mr.LEDGER).write_text(json.dumps({"turn_id": "t9", "reason": "r"}) + "\n")
    assert route_replay.main(["5"]) == 0
    assert "t9" in capsys.readouterr().out
    assert route_replay.main(["five"]) == 2
