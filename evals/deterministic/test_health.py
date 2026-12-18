"""DETERMINISTIC EVAL: Fox's view of the house (decision 0078).

Offline: the trace is a fixture file.

Pinned here:
  - the health summary is numbers and names of code, with no message text
  - the logs show the text, marked as data, and record what they showed
  - nothing from the logs enters self.db
  - Fox has the six tools, and health and logs are his alone
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from estate.db import connect
from estate.ops import health
from estate.runtime import fox, quotes, selfmem

ASKED = "please move my dentist appointment with doctor Patel to next Thursday afternoon at three"
MAIL = "Dear tenant, the rent for the flat on Marlow Road goes up by forty pounds from January"
REPLY = "I have moved the dentist to Thursday at three and told nobody else about it, sir"
REASON = "the message names a person so memory about the dentist may help answer it well"
SECRETS = (ASKED, MAIL, REPLY, REASON, "dentist", "Patel", "Marlow", "tenant")


def _home(tmp_path):
    now = datetime.now(UTC)

    def at(seconds):
        return (now - timedelta(hours=1) + timedelta(seconds=seconds)).isoformat()

    events = [
        {"type": "turn_start", "turn_id": "t_1", "ts": at(0), "user_message": ASKED, "agent": "alfred"},
        {"type": "gate", "turn_id": "t_1", "ts": at(1), "decision": "retrieve", "by": "rule",
         "reason": REASON},
        {"type": "tool", "tool": "read_mail", "args": {"query": "rent Marlow Road"}, "output": MAIL,
         "ts": at(2)},
        {"type": "tool", "tool": "create_event", "args": {"title": "dentist with doctor Patel"},
         "output": "Refused by the loop guard: 'create_event' was already called", "ts": at(3)},
        {"type": "correction", "note": "Correction: nothing was booked this turn.", "ts": at(4)},
        {"type": "turn_end", "turn_id": "t_1", "ts": at(10), "reply": REPLY, "iterations": 2},
        {"type": "turn_start", "turn_id": "t_2", "ts": at(20), "user_message": "what is on today for me",
         "agent": "alfred"},
        {"type": "turn_end", "turn_id": "t_2", "ts": at(24),
         "reply": f"error: RuntimeError: the model said {ASKED}", "iterations": 0},
        {"type": "turn_start", "turn_id": "t_3", "ts": at(30), "user_message": "add a Builds page",
         "agent": "fox"},
        {"type": "turn_end", "turn_id": "t_3", "ts": at(90), "reply": "Built.", "iterations": 40},
    ]
    traces = tmp_path / "traces"
    traces.mkdir()
    (traces / f"{now:%Y-%m-%d}.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    scores = tmp_path / "self"
    scores.mkdir()
    (scores / "scoreboard.json").write_text(json.dumps({"run": {
        "id": 4, "ran_at": "2026-12-10T08:00:00+00:00", "commit_sha": "8dd0bae1", "branch": "b",
        "passed": 3291, "failed": 1, "skipped": 2,
        "failing": ["evals/deterministic/test_weather.py::test_celsius"]}, "tests": []}), encoding="utf-8")
    return tmp_path


def test_the_health_summary_counts_what_happened(tmp_path):
    found = health.summary(_home(tmp_path), "all")
    assert found["agents"]["alfred"] == {"turns": 2, "unfinished": 0, "p50_seconds": 10.0,
                                         "p95_seconds": 10.0}
    assert found["agents"]["fox"]["turns"] == 1 and found["agents"]["fox"]["p50_seconds"] == 60.0
    assert found["errors"] == {"RuntimeError": 1}
    assert found["tool_failures"] == {"create_event": {"failed": 1, "calls": 1}}
    assert found["tool_calls"] == 2
    assert found["gate_decisions"] == {"retrieve by rule": 1}
    assert found["events"] == {"correction": 1}
    assert (found["evals"]["passed"], found["evals"]["failed"]) == (3291, 1)


def test_the_health_summary_holds_no_message_text(tmp_path):
    found = health.summary(_home(tmp_path), "all")
    for text in (json.dumps(found), health.summary_text(found), health.tools(tmp_path)[0].fn(window="all")):
        for secret in SECRETS:
            assert secret not in text
    said = health.summary_text(found)
    assert "create_event 1/1" in said and "RuntimeError 1" in said
    assert "3291 passed, 1 failed: evals/deterministic/test_weather.py::test_celsius" in said


def test_an_empty_house_has_a_summary(tmp_path):
    found = health.summary(tmp_path)
    assert found["agents"] == {} and found["evals"] is None
    assert "No turns in the window." in health.summary_text(found)


def test_the_logs_show_the_text_marked_as_data_and_record_it(tmp_path):
    home = _home(tmp_path)
    logs = health.tools(home)[1].fn
    listed = logs(errors=True)
    assert "t_1" in listed and "t_3" not in listed
    one = logs(turn_id="t_1")
    assert ASKED in one and MAIL in one and REPLY in one
    assert "create_event [failed]" in one and "read_mail [ok]" in one
    assert one.startswith("<<<BEGIN DATA from Alfred's logs") and one.endswith(health.DIAGNOSE_ONLY)
    shown = [r[0] for r in connect(home).execute("SELECT text FROM fox_shown")]
    assert ASKED in shown and MAIL in shown and REPLY in shown
    assert "No turn t_404" in logs(turn_id="t_404")


def test_nothing_from_the_logs_enters_self_db(tmp_path):
    home = _home(tmp_path)
    mem = selfmem.SelfMemory(home, journal_dir=None, owner=())
    evidence = "make eval passed at commit 1a2b3c4."
    quoting = "A booking fails when asked to move my dentist appointment with doctor Patel to next Thursday"
    kept = mem.add_lesson(quoting, evidence, "test_result", 0.6)       # before Fox read the logs
    mem.set_lesson_status(kept, "retired", "a fixture")
    health.tools(home)[1].fn(turn_id="t_1")                            # now he has read them
    mem = selfmem.SelfMemory(home, journal_dir=None, owner=())
    refusals = (
        lambda: mem.add_lesson(quoting + " again", evidence, "test_result", 0.6),
        lambda: mem.add_lesson("A rent letter breaks the reader", f"The mail said: {MAIL}", "test_result", 0.6),
        lambda: mem.add_journal("2026-12-10-booking", asked="A fix to the booking tool.",
                                changed=f"He replied: {REPLY}", outcome="Committed."),
        lambda: mem.add_skill("fix-booking", "A booking fails.", [f"Read: {MAIL}"], evidence),
    )
    for write in refusals:
        with pytest.raises(selfmem.Refused, match="text read from the logs"):
            write()
    assert mem.journal() == [] and mem.skills() == []
    assert [row["id"] for row in mem.lessons()] == [kept]
    # what he learned, in his own words, is welcome
    mem.add_lesson("A refused create_event is counted as a failed tool call in the health summary.",
                   evidence, "test_result", 0.7)
    assert quotes.found(f"x {ASKED} y", quotes.sources(home))


def test_a_short_log_line_is_not_recorded(tmp_path):
    conn = connect(tmp_path)
    assert quotes.note_shown(conn, ["ok", "Built.", "", ASKED]) == 1
    assert not quotes.found("Built. And ok.", quotes.sources(tmp_path))


def test_fox_holds_his_seven_tools(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    assert list(fox.tools(tmp_path, repo)._tools) == [
        "ship_push", "ship_open_pr", "bind_check", "file_report", "health", "logs",
        "recipe",   # decision 0084
        "ask_oracle", "oracle_results"]   # decision 0105


def test_a_file_tools_output_is_not_recorded_as_shown(tmp_path):
    """Review of 0078: what Read or Bash showed is the repo's own code. If it
    were recorded, every later push keeping those lines would be refused."""
    events = [{"type": "turn_start", "turn_id": "t_9", "ts": "2026-12-10T10:00:00+00:00",
               "user_message": "Fox, read the gate"},
              {"type": "tool", "turn_id": "t_9", "tool": "Read",
               "args": {"file_path": "estate/memory/retrieval_gate.py"},
               "output": "def decide(message, history): return a verdict for every single turn"},
              {"type": "turn_end", "turn_id": "t_9", "reply": "Read it."}]
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "2026-12-10.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    text, shown = health.logs(tmp_path, turn_id="t_9")
    assert "a verdict for every single turn" in text
    assert not any("every single turn" in s for s in shown) and "Fox, read the gate" in shown
