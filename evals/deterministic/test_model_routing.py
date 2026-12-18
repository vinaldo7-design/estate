"""DETERMINISTIC EVAL -- model routing (estate/runtime/model_router.py).

  1. the sizer: a greeting is quick, an everyday ask standard, design, code or
     a long message deep, a /workshop turn workshop; the table maps each size
     to the model Vinay approved
  2. it escalates once, one size up, on a retry or a hard signal from the
     last turn, and never twice in a row
  3. shadow mode, the default, records the pick and changes nothing
  4. with routing on the pick answers, unless a model was chosen by hand;
     /model auto hands the choice back; the model is put back after the turn
  5. the receipt and the stored turn carry the pick and why, and each turn's
     outcome is one line of <home>/routing.jsonl
  6. no routing on a provider that is not Claude, or with routing off
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate import integrations
from estate.runtime import model_router as mr
from evals.helpers import ScriptedClient, make_alfred, response, text_block


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv(mr.MODE_ENV, raising=False)
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr(integrations, "_env_path", lambda: path)


def _decide(message, home, **kw):
    return mr.decide(message, home=home, provider=kw.pop("provider", "claude-plan"), **kw)


# ---- 1. the sizer and the table ---------------------------------------------

@pytest.mark.parametrize("message, size", [
    ("hi", "quick"),
    ("thanks, that was great", "quick"),
    ("what's on my calendar tomorrow afternoon please", "standard"),
    ("can you remind me who I met in London last week", "standard"),
    ("design a better retrieval gate for my memory", "deep"),
    ("debug why the dashboard hangs", "deep"),
    ("here:\n```\nprint(1)\n```", "deep"),
    ("word " * 200, "deep"),
])
def test_the_sizer(message, size, tmp_path):
    assert _decide(message, tmp_path).size == size


def test_the_table_is_the_one_vinay_approved():
    assert mr.TABLE == {"quick": "claude-haiku-5-5", "standard": "claude-sonnet-5-5",
                        "deep": "claude-opus-5-5", "workshop": "claude-opus-5-5"}


def test_a_workshop_turn_is_workshop(tmp_path):
    d = _decide("hi", tmp_path, workshop=True)
    assert d.size == "workshop" and d.pick == mr.TABLE["workshop"]


def test_every_pick_says_why(tmp_path):
    assert _decide("hi", tmp_path).reason


# ---- 2. escalation ------------------------------------------------------------

def _last(home, **row):
    path = home / mr.LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")


def test_try_again_goes_one_size_up_from_the_last_pick(tmp_path):
    _last(tmp_path, size="standard", escalated=False)
    d = _decide("try again", tmp_path)
    assert d.size == "deep" and d.escalated and "try again" in d.reason


def test_a_step_limit_last_turn_escalates_the_next(tmp_path):
    _last(tmp_path, size="quick", escalated=False, limit_reached=True)
    d = _decide("ok and the rest", tmp_path)
    assert d.size == "standard" and d.escalated


def test_two_failed_tools_escalate(tmp_path):
    _last(tmp_path, size="standard", escalated=False, tool_failures=2)
    assert _decide("go on then", tmp_path).escalated


def test_never_twice_in_a_row(tmp_path):
    _last(tmp_path, size="standard", escalated=True)
    d = _decide("try again", tmp_path)
    assert not d.escalated and d.size == "quick"


def test_no_signal_no_escalation(tmp_path):
    _last(tmp_path, size="standard", escalated=False)
    assert not _decide("hi", tmp_path).escalated


# ---- 3. shadow mode -------------------------------------------------------------

def _turn(tmp_path, message="hi", **kw):
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block("Hello.")])])
    app = make_alfred(tmp_path / "home", client=client, model="my-model", **kw)
    result = app.respond(message)
    return app, result


def test_shadow_records_the_pick_and_changes_nothing(tmp_path):
    _, result = _turn(tmp_path)
    routing = result.receipt["routing"]
    assert routing["mode"] == "shadow" and routing["pick"] == "claude-haiku-5-5"
    assert routing["applied"] is False and routing["used"] == "my-model"
    assert result.receipt["model"]["id"] == "my-model"


# ---- 4. routing on, and the manual choice ------------------------------------------

def test_with_routing_on_the_pick_answers_and_is_put_back(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    app, result = _turn(tmp_path)
    assert result.receipt["routing"]["applied"] is True
    assert result.receipt["model"]["id"] == "claude-haiku-5-5"
    assert app.settings.model == "my-model"


def test_a_model_chosen_by_hand_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    monkeypatch.setattr(integrations, "route_models", lambda: {"models": []})
    integrations.switch_model("my-model")
    assert mr.manual()
    _, result = _turn(tmp_path)
    assert result.receipt["routing"]["applied"] is False
    assert result.receipt["routing"]["manual"] is True


def test_model_auto_hands_it_back(monkeypatch):
    monkeypatch.setenv(mr.MANUAL_ENV, "1")
    _, message = integrations.switch_model("auto")
    assert not mr.manual() and "Model routing is shadow mode" in message


def test_a_gate_model_choice_does_not_pin(monkeypatch):
    monkeypatch.setattr(integrations, "route_models", lambda: {"models": []})
    integrations.switch_model("small-one", small=True)
    assert not mr.manual()


# ---- 5. the record --------------------------------------------------------------

def test_each_turn_is_one_line_of_the_ledger(tmp_path):
    app, _ = _turn(tmp_path)
    _turn(tmp_path, message="try again")
    rows = [json.loads(line) for line in
            (tmp_path / "home" / mr.LEDGER).read_text().splitlines()]
    assert len(rows) == 2
    assert {"size", "kind", "pick", "reason", "latency_ms", "iterations",
            "tool_failures", "limit_reached", "escalated", "retries", "thumbs"} <= set(rows[0])
    assert rows[1]["retries"] == 1
    meta = json.loads(app.memory.conn.execute(
        "SELECT meta FROM chat_log WHERE role='assistant'").fetchone()[0])
    assert meta["routing"]["pick"] == "claude-haiku-5-5"


# ---- 6. when routing stays out ----------------------------------------------------

def test_no_routing_off_claude(tmp_path):
    assert _decide("hi", tmp_path, provider="openai") is None


def test_no_routing_when_off(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "off")
    assert _decide("hi", tmp_path) is None


def test_the_ledger_stays_out_of_alfreds_own_self_store(tmp_path):
    _turn(tmp_path)
    assert (tmp_path / "home" / "routing.jsonl").exists()
    assert not (tmp_path / "home" / "self").exists()


# ---- 7. the receipt line names the model, the size and the kind ---------------------

@pytest.mark.parametrize("model_id, name", [
    ("claude-opus-5-5", "Opus 5.5"), ("claude-haiku-5-5", "Haiku 5.5"),
    ("claude-sonnet-5", "Sonnet 5"), ("claude-haiku-4-5-20251001", "Haiku 4.5"),
])
def test_model_names(model_id, name):
    assert mr.model_name(model_id) == name


def test_the_receipt_line_says_model_size_and_kind(tmp_path):
    d = _decide("debug why the dashboard hangs", tmp_path)
    assert mr.receipt(d)["summary"] == "would pick Opus 5.5 · deep · code"
    d.applied = True
    assert mr.summary(d).startswith("routed to Opus 5.5")
    js = (Path(__file__).resolve().parents[2] / "estate/ops/static/js/render.js").read_text()
    assert "rt.summary" in js
