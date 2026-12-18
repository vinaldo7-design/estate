"""DETERMINISTIC EVAL: sticky routing keeps the last turn's model for 30
minutes in the same session, unless the sizer asks for a bigger one; shadow
mode never holds (decision 0010). A fake clock, no model calls."""

from __future__ import annotations

import json
import time

import pytest

from estate.runtime import model_router as mr

DEEP_ASK = "Please design the architecture for the new sync service"
THANKS = "thanks"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)


def _deep_turn(home, session="s1", mode="on"):
    """One deep turn the pick answered, written to the ledger now."""
    decision = mr.decide(DEEP_ASK, home=home, provider="claude-plan", session=session)
    decision.applied = mode == "on"
    mr.record(home, decision)
    return decision


def test_a_small_ask_after_a_deep_turn_keeps_the_deep_model(tmp_path, on):
    assert _deep_turn(tmp_path).size == "deep"
    d = mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s1")
    assert (d.size, d.pick, d.sticky) == ("deep", mr.TABLE["deep"], True)
    assert "prompt cache" in d.reason
    row = mr.record(tmp_path, d)
    assert row["sticky"] is True and row["session"] == "s1"
    assert json.loads((tmp_path / mr.LEDGER).read_text().splitlines()[-1])["sticky"] is True
    assert mr.receipt(d)["sticky"] is True


def test_after_thirty_minutes_it_lets_go(tmp_path, on):
    _deep_turn(tmp_path)
    later = time.time() + (mr.STICKY_MINUTES + 1) * 60
    d = mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s1", now=later)
    assert (d.size, d.sticky) == ("quick", False)
    soon = time.time() + (mr.STICKY_MINUTES - 1) * 60
    assert mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s1", now=soon).sticky


def test_another_session_is_not_held(tmp_path, on):
    _deep_turn(tmp_path, session="s1")
    d = mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s2")
    assert (d.size, d.sticky) == ("quick", False)


def test_a_bigger_size_always_wins(tmp_path, on):
    mr.record(tmp_path, mr.Decision("quick", "chat", mr.TABLE["quick"], "hi", "on",
                                    applied=True, session="s1"))
    d = mr.decide(DEEP_ASK, home=tmp_path, provider="claude-plan", session="s1")
    assert (d.size, d.sticky) == ("deep", False)


def test_shadow_mode_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "shadow")
    _deep_turn(tmp_path, mode="shadow")
    d = mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s1")
    assert (d.size, d.sticky, mr.applies(d)) == ("quick", False, False)


def test_a_turn_the_pick_did_not_answer_holds_nothing(tmp_path, on):
    mr.record(tmp_path, mr.Decision("deep", "code", mr.TABLE["deep"], "x", "on",
                                    manual=True, applied=False, session="s1"))
    assert not mr.decide(THANKS, home=tmp_path, provider="claude-plan", session="s1").sticky
