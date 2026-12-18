"""Wild cards (decision 0108): Alfred passes the Oracle themes from the
owner's chats as research requests. The topic crosses, the chat never does.

Every chat read and every model turn is a fake; nothing reads the Mac's
Messages or WhatsApp, and nothing calls a model.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from estate.runtime import scheduler
from estate.runtime.oracle import requests, store, turns, wildcards

EVENING = datetime(2026, 12, 10, 19, 0)
CHAT = "conversation 4: the family\n2026-12-10  Priya: CANARY-CHAT-7731 we should go see the Northern Lights in Tromso"


class Spot:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, home, **kw):
        self.calls.append(kw)
        return turns.Turn(self.reply, tokens=900)


def _topics(*items):
    return json.dumps([{"topic": t, "angle": a} for t, a in items])


def _run(home, runner, now=EVENING, words=frozenset({"priya"}), env=None, read=lambda: CHAT):
    return wildcards.run(home, now, runner=runner, read=read, words=lambda: set(words), env=env or {})


def test_a_theme_becomes_a_research_request_from_alfred(tmp_path):
    spot = Spot(_topics(("The Northern Lights in northern Norway", "when and where to see them")))
    got = _run(tmp_path, spot)
    assert len(got) == 1 and got[0]["asker"] == "alfred" and got[0]["why"] == wildcards.WHY
    assert got[0]["question"].startswith("Wild card: The Northern Lights")
    assert got[0]["kind"] == "tonight" and got[0]["status"] == "queued"


def test_the_spotting_turn_has_no_tools_and_sees_the_chats_as_data(tmp_path):
    spot = Spot("[]")
    _run(tmp_path, spot)
    call = spot.calls[0]
    assert call["builtin"] == () and call["hook"] is None and call["model"] == turns.MODEL
    assert "BEGIN DATA" in call["prompt"] and "CANARY-CHAT-7731" in call["prompt"]


def test_the_chat_never_reaches_the_oracle_store(tmp_path):
    _run(tmp_path, Spot(_topics(("Aurora forecasting", ""))))
    for f in store.folder(tmp_path).rglob("*"):
        if f.is_file():
            assert b"CANARY-CHAT-7731" not in f.read_bytes(), f


def test_a_topic_naming_a_contact_is_dropped(tmp_path):
    got = _run(tmp_path, Spot(_topics(("Priya's trip to Norway", ""), ("Fjords", ""))))
    assert [r["question"] for r in got] == ["Wild card: Fjords."]
    record = json.loads(store.path(tmp_path, "wildcards/2026-12-10.json").read_text())
    assert record[0] == {"status": "dropped", "reason": "names a contact"}
    assert "Priya" not in json.dumps(record)


def test_a_private_topic_is_refused_by_the_outbound_check(tmp_path):
    got = _run(tmp_path, Spot(_topics(("Call +44 7700 900123 about the flat", ""))))
    assert got == []
    rows = store.rows(tmp_path, "SELECT status, question FROM requests")
    assert rows[0]["status"] == "refused" and "7700" not in rows[0]["question"]


def test_at_most_two_a_day_and_once_a_day(tmp_path):
    spot = Spot(_topics(("Fjords", ""), ("Sourdough", ""), ("Chess openings", "")))
    assert len(_run(tmp_path, spot)) == 2
    assert _run(tmp_path, spot, EVENING + timedelta(hours=2)) == []
    assert len(spot.calls) == 1


def test_not_before_the_evening_and_not_when_switched_off(tmp_path):
    spot = Spot(_topics(("Fjords", "")))
    assert _run(tmp_path, spot, EVENING.replace(hour=10)) == []
    assert _run(tmp_path, spot, env={"ORACLE_WILDCARDS": "off"}) == []
    assert spot.calls == []


def test_a_topic_is_not_asked_again_within_a_month(tmp_path):
    _run(tmp_path, Spot(_topics(("Fjords", ""))))
    again = _run(tmp_path, Spot(_topics(("fjords", ""))), EVENING + timedelta(days=3))
    assert again == []
    later = _run(tmp_path, Spot(_topics(("Fjords", ""))), EVENING + timedelta(days=40))
    assert len(later) == 1


def test_no_chats_means_no_model_call(tmp_path):
    spot = Spot(_topics(("Fjords", "")))
    assert _run(tmp_path, spot, read=lambda: "") == [] and spot.calls == []


def test_a_bad_reply_files_nothing(tmp_path):
    assert _run(tmp_path, Spot("I would suggest the fjords.")) == []


def test_a_filed_wild_card_is_listed_in_the_brief(tmp_path):
    row = _run(tmp_path, Spot(_topics(("Fjords", "how they formed"))))[0]
    requests.file_result(tmp_path, row["id"], "## Fjords\n- Carved by glaciers.")
    section = wildcards.brief_section(tmp_path, {row["id"]: "filed"})
    assert "## Wild cards" in section and "Fjords. how they formed" in section
    assert "inbox/alfred/request-" in section
    assert wildcards.brief_section(tmp_path, {}) == ""


def test_the_scheduler_runs_it_hourly():
    assert scheduler.BUILTINS["oracle_wildcards"][0] == 60
