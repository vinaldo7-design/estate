"""DETERMINISTIC EVAL: the retrieval gate's rule path, cache and date window (decision 0019).

Before this, every message paid for one small-model call, even "hi" and
"/model haiku", and the same question asked twice paid twice. Rules now skip
the obvious ones, a cache reuses a decision for an hour, and time words turn
into a date window on the episode search.

The rule may only ever say skip, and it must never skip a message the
labelled set says needs memory: that is the one way a rule can hurt.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.db import connect
from estate.memory import Memory
from estate.memory import retrieval_gate as rg
from estate.memory.episodic.store import SqliteEpisodeStore
from evals.helpers import response, text_block

TODAY = date(2026, 12, 8)   # a Tuesday


def _client(reply='{"retrieve": true, "query": "Alex meeting", "reason": "personal"}'):
    calls = []

    def create(**kw):
        calls.append(kw)
        return response([text_block(reply)])
    return SimpleNamespace(messages=SimpleNamespace(create=create)), calls


class _Explodes:
    messages = SimpleNamespace(create=lambda **kw: pytest.fail("the rule path made a model call"))


# ---- 1. rules first ---------------------------------------------------------


@pytest.mark.parametrize("message", ["hi", "Hello Alfred!", "/model haiku", "Thanks, appreciate it",
                                     "make it shorter", "sounds good", "how are you?"])
def test_the_rule_path_skips_without_a_model_call(message):
    retrieve, query, reason, by = rg.decide(_Explodes(), "small", message)
    assert (retrieve, query, by) == (False, "", "rule")
    assert reason.startswith("rule: ")


def test_the_rule_never_skips_a_labelled_retrieve_message():
    wrongly_skipped = [m for m, needs in rg.LABELLED if needs and rg.by_rule(m)]
    assert wrongly_skipped == []


def test_the_labelled_set_is_big_enough_and_has_both_labels():
    labels = [needs for _, needs in rg.LABELLED]
    assert len(labels) >= 40 and labels.count(True) >= 15 and labels.count(False) >= 15


def test_rule_accuracy_on_the_labelled_set():
    acc = rg.rule_accuracy()
    assert acc["cases"] == len(rg.LABELLED)
    assert acc["wrong"] == [] and acc["right"] == acc["ruled"]
    assert acc["ruled"] >= 15, "most courtesy messages should never reach the model"


def test_the_gate_audit_carries_both_accuracies(tmp_path):
    from estate.ops import ledger

    acc = ledger.gate_audit(tmp_path)["accuracy"]
    assert acc["rule"] == rg.rule_accuracy() and acc["model"] is None
    (tmp_path / "self").mkdir()
    (tmp_path / "self" / "gate_accuracy.json").write_text('{"cases": 30, "right": 27, "accuracy": 0.9}')
    assert ledger.gate_audit(tmp_path)["accuracy"]["model"]["right"] == 27


# ---- 2. the cache -----------------------------------------------------------


def test_the_same_message_within_an_hour_reuses_the_decision():
    client, calls = _client()
    cache: dict = {}
    first = rg.decide(client, "small", "When is my meeting with Alex?", cache=cache, now=0)
    again = rg.decide(client, "small", "  when is my meeting with alex ", cache=cache, now=1800)
    assert len(calls) == 1
    assert first[3] == "model" and again[3] == "cache"
    assert again[:3] == first[:3]
    rg.decide(client, "small", "When is my meeting with Alex?", cache=cache, now=3601)
    assert len(calls) == 2, "an hour later the gate asks again"


def test_a_fail_open_decision_is_never_cached():
    client, calls = _client("no json here")
    cache: dict = {}
    rg.decide(client, "small", "who is Raj?", cache=cache, now=0)
    rg.decide(client, "small", "who is Raj?", cache=cache, now=1)
    assert len(calls) == 2


# ---- 5. time words become a date window --------------------------------------


@pytest.mark.parametrize("message, window", [
    ("what happened yesterday?", ("2026-12-07", "2026-12-08")),
    ("anything today", ("2026-12-08", "2026-12-09")),
    ("What did I do last week?", ("2026-11-30", "2026-12-07")),
    ("plans this week", ("2026-12-07", "2026-12-14")),
    ("last month's dinners", ("2026-11-01", "2026-12-01")),
    ("How did my talk go in November?", ("2026-11-01", "2026-12-01")),
    ("what did we do in March", ("2026-03-01", "2026-04-01")),
    ("in December", ("2026-12-01", "2027-01-01")),
])
def test_time_words_become_a_window(message, window):
    assert rg.date_window(message, TODAY)[:2] == window


@pytest.mark.parametrize("message", ["What have I done since March?", "everything from October"])
def test_since_a_month_runs_to_today(message):
    since, until, _ = rg.date_window(message, TODAY)
    assert until == "2026-12-09" and since.endswith("-01")


@pytest.mark.parametrize("message", ["ok 田中", "thanks \N{BOUQUET}", "hi Jos\N{LATIN SMALL LETTER E WITH ACUTE}"])
def test_anything_beyond_plain_ascii_goes_to_the_model(message):
    assert rg.by_rule(message) == ""


def test_no_time_words_no_window():
    assert rg.date_window("When is my meeting with Alex?", TODAY) is None


def _episodes(tmp_path) -> SqliteEpisodeStore:
    store = SqliteEpisodeStore(connect(tmp_path))
    store.add("Lunch with Raj at the office", "2026-10-01")
    store.add("Dinner with Priya, talked about Lisbon", "2026-12-02")
    store.add("Called the landlord about the boiler", "2026-12-07")
    store.add("Gym session, then did the week's shopping", "2026-09-14")
    return store


def test_the_episode_search_keeps_to_the_window(tmp_path):
    store = _episodes(tmp_path)
    got = store.search("what did I do last week", 3, since="2026-11-30", until="2026-12-07")
    assert got == ["(2026-12-02) Dinner with Priya, talked about Lisbon"]
    assert store.search("Raj", 3, since="2026-11-30", until="2026-12-07") == [
        "(2026-12-02) Dinner with Priya, talked about Lisbon"], "no match in the window: the window's newest"


def test_gated_retrieve_records_how_it_decided_and_applies_the_window(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path)
    settings.ensure_home()
    client, calls = _client('{"retrieve": true, "query": "last week", "reason": "past events"}')
    memory = Memory(connect(tmp_path), settings, client)
    memory.episodes.add("Dinner with Priya, talked about Lisbon", "2026-12-02")
    memory.episodes.add("Gym session, then did the week's shopping", "2026-09-14")
    monkeypatch.setattr(rg, "_today", lambda: TODAY)
    events = []
    out = memory.gated_retrieve("What did I do last week?", notify=lambda k, e: events.append((k, e)))
    assert "Priya" in out and "Gym" not in out
    gate = next(e for k, e in events if k == "gate")
    assert gate["by"] == "model" and gate["window"] == ["2026-11-30", "2026-12-07"]
    memory.gated_retrieve("What did I do last week?", notify=lambda k, e: events.append((k, e)))
    memory.gated_retrieve("thanks", notify=lambda k, e: events.append((k, e)))
    assert [e["by"] for k, e in events if k == "gate"] == ["model", "cache", "rule"]
    assert len(calls) == 1
