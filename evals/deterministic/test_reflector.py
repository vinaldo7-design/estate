"""DETERMINISTIC EVAL — the reflector: lessons from what a workshop turn did.

Decision 0004. After a workshop turn, estate/runtime/reflector.py reads the turn
back from the trace (workshop_stats.summarize) with the eval runs recorded while
it ran, and four plain rules propose candidate lessons. Each goes through
SelfMemory.add_lesson, so a lesson that names a person is still refused.
Everything runs on a temp home with a fake trace.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from estate.app import Alfred
from estate.runtime import reflector
from evals.helpers import self_store as _store

DAY = "2026-12-08"


def _bash(command: str, turn: str) -> dict:
    return {"type": "tool", "tool": "Bash", "turn_id": turn, "args": {"command": command}}


def _turn(turn: str, hour: int, tools: list[dict], steps: int = 4) -> list[dict]:
    events = [{"type": "turn_start", "turn_id": turn, "user_message": "build the thing",
               "ts": f"{DAY}T{hour:02d}:00:00+00:00"}]
    events += [{"type": "llm", "turn_id": turn} for _ in range(steps)]
    events += tools
    events.append({"type": "turn_end", "turn_id": turn, "ts": f"{DAY}T{hour:02d}:30:00+00:00"})
    return events


def _write_trace(home: Path, events: list[dict]) -> None:
    folder = home / "traces"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{DAY}.jsonl").open("a", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")


def _messy(turn: str, hour: int) -> list[dict]:
    """Three full evals, an edit, and no commit."""
    edit = {"type": "tool", "tool": "Edit", "turn_id": turn, "args": {"file_path": "a.py"}}
    return _turn(turn, hour, [edit] + [_bash("make eval", turn)] * 3, steps=9)


def test_a_messy_turn_proposes_its_lessons_as_candidates(tmp_path):
    store = _store(tmp_path)
    _write_trace(tmp_path, _messy("t_a", 1))
    store.record_eval_run(3, 2, failing=["evals/deterministic/test_x.py::test_y"],
                          ran_at=f"{DAY}T01:10:00+00:00")
    store.record_eval_run(5, 0, ran_at=f"{DAY}T01:20:00+00:00")
    kept = reflector.reflect(tmp_path, "t_a", limit_reached=True, store=store)
    texts = {item["text"] for item in kept}
    assert texts == {reflector.MANY_FULL, reflector.RED_GREEN, reflector.STEP_CAP,
                     reflector.NO_COMMIT}
    lessons = {item["text"]: item for item in store.lessons()}
    assert all(item["status"] == "candidate" for item in lessons.values())
    assert lessons[reflector.MANY_FULL]["source"] == "test_result"
    assert "ran the full make eval 3 times in 9 steps" in lessons[reflector.MANY_FULL]["evidence"]
    red_green = lessons[reflector.RED_GREEN]
    assert "2 failures" in red_green["evidence"]
    assert red_green["relates_to"] == ["evals/deterministic/test_x.py"]
    assert lessons[reflector.NO_COMMIT]["source"] == "commit"
    assert "stopped at its step cap after 9 steps" in lessons[reflector.STEP_CAP]["evidence"]


def test_a_clean_turn_proposes_nothing(tmp_path):
    store = _store(tmp_path)
    tools = [{"type": "tool", "tool": "Edit", "turn_id": "t_b", "args": {}},
             _bash("make eval-changed", "t_b"), _bash("make eval", "t_b"),
             _bash("git commit -m done", "t_b")]
    _write_trace(tmp_path, _turn("t_b", 2, tools))
    store.record_eval_run(5, 0, ran_at=f"{DAY}T02:10:00+00:00")
    assert reflector.reflect(tmp_path, "t_b", store=store) == []
    assert store.lessons() == []


def test_eval_runs_outside_the_turn_do_not_count(tmp_path):
    store = _store(tmp_path)
    _write_trace(tmp_path, _turn("t_c", 3, [_bash("git commit -m x", "t_c")]))
    store.record_eval_run(3, 2, ran_at=f"{DAY}T02:59:00+00:00")   # before the turn
    store.record_eval_run(5, 0, ran_at=f"{DAY}T03:10:00+00:00")
    assert reflector.reflect(tmp_path, "t_c", store=store) == []


def test_a_run_in_the_turns_first_second_counts(tmp_path):
    store = _store(tmp_path)
    events = _turn("t_s", 5, [_bash("git commit -m x", "t_s")])
    events[0]["ts"] = f"{DAY}T05:00:00.400+00:00"   # the trace keeps milliseconds
    _write_trace(tmp_path, events)
    store.record_eval_run(3, 1, ran_at=f"{DAY}T05:00:00+00:00")   # self.db keeps seconds
    store.record_eval_run(4, 0, ran_at=f"{DAY}T05:10:00+00:00")
    kept = reflector.reflect(tmp_path, "t_s", store=store)
    assert [item["text"] for item in kept] == [reflector.RED_GREEN]


def test_a_retired_lesson_stays_retired(tmp_path):
    store = _store(tmp_path)
    _write_trace(tmp_path, _messy("t_a", 1) + _messy("t_d", 4))
    reflector.reflect(tmp_path, "t_a", store=store)
    lesson = next(i for i in store.lessons() if i["text"] == reflector.NO_COMMIT)
    store.set_lesson_status(lesson["id"], "retired", reason="the owner disagreed")
    kept = reflector.reflect(tmp_path, "t_d", store=store)
    assert reflector.NO_COMMIT not in {item["text"] for item in kept}
    after = next(i for i in store.lessons() if i["id"] == lesson["id"])
    assert after["status"] == "retired" and after["evidence"] == lesson["evidence"]


def test_a_turn_not_in_the_trace_proposes_nothing(tmp_path):
    _write_trace(tmp_path, _messy("t_a", 1))
    assert reflector.reflect(tmp_path, "t_missing", store=_store(tmp_path)) == []


def test_a_rule_that_fires_again_adds_evidence_to_the_same_lesson(tmp_path):
    store = _store(tmp_path)
    _write_trace(tmp_path, _messy("t_a", 1) + _messy("t_d", 4))
    first = reflector.reflect(tmp_path, "t_a", store=store)
    second = reflector.reflect(tmp_path, "t_d", store=store)
    assert {i["id"] for i in first} == {i["id"] for i in second}
    lesson = next(i for i in store.lessons() if i["text"] == reflector.MANY_FULL)
    assert lesson["evidence"].splitlines() == [
        "Workshop turn t_a ran the full make eval 3 times in 9 steps.",
        "Workshop turn t_d ran the full make eval 3 times in 9 steps."]
    reflector.reflect(tmp_path, "t_d", store=store)   # the same turn again adds nothing
    lesson = next(i for i in store.lessons() if i["text"] == reflector.MANY_FULL)
    assert len(lesson["evidence"].splitlines()) == 2


def test_a_lesson_that_names_a_person_is_still_refused(tmp_path):
    store = _store(tmp_path)
    good = {"text": reflector.NO_COMMIT, "evidence": "Turn t_e made 2 edits.",
            "source": "commit", "confidence": 0.5, "relates_to": []}
    named = {**good, "text": "Ask Morgan before each commit."}
    leaky = {**good, "text": reflector.STEP_CAP, "evidence": "Morgan said so."}
    kept = reflector.propose(store, [named, good, leaky])
    assert [item["text"] for item in kept] == [reflector.NO_COMMIT]
    assert [item["text"] for item in store.lessons()] == [reflector.NO_COMMIT]


def test_the_rules_only_use_the_closed_set_of_sources():
    turn = {"turn_id": "t", "full_evals": 5, "steps": 3, "edits": 1, "commits": 0}
    runs = [{"id": 1, "failed": 1, "failing": []}, {"id": 2, "failed": 0, "failing": []}]
    found = reflector.candidates(turn, runs, limit_reached=True)
    assert len(found) == 4
    assert {item["source"] for item in found} <= {"test_result", "commit"}


def test_a_reflector_failure_never_fails_the_turn(tmp_path, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("trace unreadable")
    monkeypatch.setattr(reflector, "reflect", boom)
    alfred = Alfred.__new__(Alfred)
    alfred.settings = SimpleNamespace(home=tmp_path)
    alfred._reflect("t_x", False)   # logs, does not raise
    assert "the reflector failed" in caplog.text
