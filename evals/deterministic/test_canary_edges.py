"""DETERMINISTIC EVAL: the canary's edges (decision 0043).

test_canary.py pins the replay itself. This pins what happens around it: a
scripted model that runs out of steps, an empty or broken fixture folder, the
rendered list, and the exit code a script stops on.
"""

from __future__ import annotations

import json

from estate.ops import canary, golden

SWIM = {"turn_id": "t_0123456789abcdef", "message": "Book a swim", "approvals": False,
        "calls": [{"tool": "list_events", "args": {}, "outcome": "ran"},
                  {"tool": "create_event", "args": {"title": "Swim", "start": "2026-03-07T08:00"},
                   "outcome": "ran"}],
        "reply": {"report": False, "waiting_for_approval": False}}


def test_a_script_that_runs_out_of_steps_says_so():
    out = canary._Script([]).messages.create(model="x")
    assert out.stop_reason == "end_turn"
    assert "ran out of steps" in out.content[0].text


def test_the_script_asks_for_the_recorded_calls_in_order():
    script = canary._script(SWIM)
    steps = [script.messages.create() for _ in range(4)]
    assert steps[0].content[0].text == canary.GATE
    assert [s.content[0].name for s in steps[1:3]] == ["list_events", "create_event"]
    assert [s.stop_reason for s in steps[1:3]] == ["tool_use", "tool_use"]
    assert steps[3].content[0].text == "Here it is."


def test_a_report_reply_carries_the_report_mark():
    fixture = {**SWIM, "reply": {"report": True, "waiting_for_approval": False}}
    script = canary._script(fixture)
    last = [script.messages.create() for _ in range(4)][-1]
    assert golden.REPORT_MARK in last.content[0].text


def test_render_says_when_there_is_nothing_to_replay():
    assert canary.render([]) == "canary: no golden fixtures to replay."


def test_render_names_a_reply_change_and_its_note():
    rows = [{"fixture": "f", "calls": 0, "changed": [
        {"call": None, "was": {"report": False}, "now": {"report": True}, "note": "the reply's shape"}]}]
    text = canary.render(rows)
    assert "f: 0 calls, 1 changed" in text
    assert "  reply: was" in text and "(the reply's shape)" in text


def test_render_says_none_changed_for_a_clean_fixture():
    text = canary.render([{"fixture": "f", "calls": 2, "changed": []}])
    assert "f: 2 calls, none changed" in text and "0 changed." in text


def test_a_broken_fixture_is_named_and_the_rest_still_replay(tmp_path):
    """One unreadable file used to stop the whole canary with a traceback that
    named no fixture. Now it is a row of its own, and the others replay."""
    (tmp_path / "a_broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "b_partial.json").write_text(json.dumps({"message": "hi"}), encoding="utf-8")
    (tmp_path / "c_list.json").write_text("[]", encoding="utf-8")
    (tmp_path / "d_swim.json").write_text(json.dumps(SWIM), encoding="utf-8")
    shapes = {"e_reply_text": {**SWIM, "reply": "x"}, "f_calls_object": {**SWIM, "calls": {}},
              "g_call_no_args": {**SWIM, "calls": [{"tool": "list_events", "outcome": "ran"}]}}
    for name, body in shapes.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(body), encoding="utf-8")
    rows = {r["fixture"]: r for r in canary.run(tmp_path)}
    assert rows["d_swim"]["changed"] == [] and not rows["d_swim"].get("error")
    for name in ("a_broken", "b_partial", "c_list", *shapes):
        assert rows[name]["error"].startswith("could not be read"), rows[name]
    assert "calls" in rows["b_partial"]["error"]
    text = canary.render(list(rows.values()))
    assert "a_broken: could not be read" in text
    assert "canary: 1 fixtures replayed with writes stubbed, 0 changed, 6 unreadable." in text


def test_main_exits_1_on_a_change_or_an_unreadable_fixture(monkeypatch, capsys):
    change = {"call": 1, "was": None, "now": None, "note": ""}
    cases = [([], 0),
             ([{"fixture": "f", "calls": 1, "changed": []}], 0),
             ([{"fixture": "f", "calls": 1, "changed": [change]}], 1),
             ([{"fixture": "f", "calls": 0, "changed": [], "error": "could not be read: x"}], 1)]
    for rows, code in cases:
        monkeypatch.setattr(canary, "run", lambda rows=rows: rows)
        assert canary.main() == code, rows
    capsys.readouterr()
