"""DETERMINISTIC EVAL: the phone Estate page's data (estate/ops/phone_estate.py).

A home with nothing in it gives a resting page: every ground None except the
approvals count. Nothing is invented, and the call only reads."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from estate.ops import command, phone_estate
from estate.runtime import approvals

GROUNDS = ("facts", "schedule", "calendar", "recipes", "worktrees", "brief", "failing", "tokens", "post", "dome")
REST = {"room": None, "active": False, "doing": None}


@pytest.fixture(autouse=True)
def _bare_env(monkeypatch):
    for name in ("ESTATE_WORKSHOP_DIR", "ESTATE_SCHEDULER", "ESTATE_DAILY_TOKENS"):
        monkeypatch.delenv(name, raising=False)


def _state(home):
    from estate.db import connect

    conn = connect(home)
    conn.execute("INSERT INTO facts (subject, content) VALUES ('alex', 'made-up one')")
    conn.execute("INSERT INTO facts (subject, content) VALUES ('alex', 'made-up two')")
    conn.commit()
    conn.close()


def test_an_empty_home_rests_with_no_numbers(tmp_path):
    out = phone_estate.estate(tmp_path)
    # no approvals store is no source: the fountain rests and shows no number (spec 4)
    assert out["waiting"] is None and out["lines"] == [] and out["approvals"] == []
    assert out["grounds"]["approvals"] is None
    assert all(out["grounds"][k] is None for k in GROUNDS)
    assert out["agents"] == {a: REST for a in ("alfred", "fox", "donna", "gordon")}


def test_post_and_dome_are_always_none(tmp_path):
    _state(tmp_path)
    approvals.Store(tmp_path).queue("save_note", {"text": "x"}, said="Keep a note.")
    for home in (tmp_path, tmp_path / "nowhere"):
        grounds = phone_estate.estate(home)["grounds"]
        assert grounds["post"] is None and grounds["dome"] is None


def test_a_pending_approval_and_facts_come_through(tmp_path):
    _state(tmp_path)
    approvals.Store(tmp_path).queue("save_note", {"text": "A made-up note."}, said="Keep a made-up note.")
    out = phone_estate.estate(tmp_path)
    assert out["waiting"] == 1 and out["grounds"]["approvals"] == 1
    assert out["grounds"]["facts"] == 2
    (card,) = out["approvals"]
    assert card["tool"] == "save_note" and "Keep a made-up note." in card["summary"]
    assert set(card) == {"id", "tool", "summary", "who", "created_at"}


def test_the_agents_map_from_the_estate_and_donna_is_oracle(tmp_path, monkeypatch):
    places = {"agents": {"fox": {"room": "Workshop", "active": True, "doing": "building"},
                         "oracle": {"room": "The Library", "active": True}}}
    monkeypatch.setattr(command, "_estate", lambda *a, **k: places)
    agents = phone_estate.estate(tmp_path)["agents"]
    assert agents["fox"] == {"room": "Workshop", "active": True, "doing": "building"}
    assert agents["donna"] == {"room": "The Library", "active": True, "doing": None}
    assert agents["alfred"] == REST and agents["gordon"] == REST


def test_the_call_only_reads_state_db(tmp_path):
    _state(tmp_path)
    db = tmp_path / "state.db"
    before = os.stat(db).st_mtime_ns
    phone_estate.estate(tmp_path)
    assert os.stat(db).st_mtime_ns == before
    assert not (tmp_path / "oracle").exists() and not (tmp_path / "self").exists()


def test_a_failed_approvals_read_rests_the_fountain_never_in_tray_clear(tmp_path, monkeypatch):
    # Gordon's review of PR 159, Done means line 4: a failed read became 0, so
    # the fountain said "in-tray clear" instead of drawing its resting state.
    from estate.ops import phone_estate

    def broken(*a, **k):
        raise OSError("approvals.db unreadable")
    monkeypatch.setattr(command, "waiting_list", broken)
    out = phone_estate.estate(tmp_path)
    assert out["waiting"] is None and out["grounds"]["approvals"] is None
    js = (Path(__file__).resolve().parents[2] / "estate/ops/static/phone/estate_chat.js").read_text()
    assert 'data.waiting == null) return ""' in js


def test_a_send_moves_its_agent_at_the_turns_start_not_the_next_poll():
    # Gordon's review of PR 159, Done means line 5: the agents moved only on
    # the 15 s poll. The send's own turn_start now puts the agent to work.
    root = Path(__file__).resolve().parents[2] / "estate/ops/static/phone"
    chat = (root / "estate_chat.js").read_text()
    assert 'ev.kind === "turn_start"){ const w = phEstAtWork(reply.from)' in chat   # the agent of the turn, several in one send
    # a poll that replaces PH.estate mid-turn keeps the agent at work (Gordon's second review)
    assert "PH.estAnswering[who] =" in chat and "delete PH.estAnswering[w]" in chat
    assert "phEstAgents(data)" in (root / "phone.js").read_text()
    assert '"oracle" ? "donna"' in chat
    estate_js = (root / "estate.js").read_text()
    # each answering state maps to a room, so the agent walks there
    block = estate_js.split("const PH_EST_DOING", 1)[1].split("};", 1)[0]
    for doing in ("working:", '"at work":'):
        assert doing in block


def test_the_calendar_ground_counts_the_macs_day_not_utcs():
    # Gordon's second review, line 4: at 01:00 in Singapore the UTC date is yesterday's
    src = (Path(__file__).resolve().parents[2] / "estate/ops/phone_estate.py").read_text()
    assert "now.astimezone().replace(tzinfo=None)" in src


def test_the_collapsed_chat_gives_its_height_to_the_last_lines():
    # Gordon's second review, line 6: the chips, composer and call filled the 96px peek
    css = (Path(__file__).resolve().parents[2] / "estate/ops/static/phone/phone.css").read_text()
    assert "#ph-est-to,#ph-est-form,#ph-est-call,#ph-est-callnote{display:none}" in css
    assert ".ph-est-open #ph-est-to,.ph-est-open #ph-est-form,.ph-est-open #ph-est-model{display:flex}" in css
