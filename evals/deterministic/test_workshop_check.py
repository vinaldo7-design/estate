"""DETERMINISTIC EVAL: the workshop checker (estate/runtime/workshop_check.py).

Decision 0011. After a workshop turn the checker reads the turn's tool calls
back from the trace and flags four breaks of docs/workshop-playbook.md: code
edited before any test, a file read twice with the same range, more than one
full make eval, and a commit of code with no test. The reflector turns each
flag into a candidate lesson; a flag is never a failure. Everything runs on a
temp home with a fake trace.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.runtime import reflector, workshop_check
from estate.runtime.selfmem import SelfMemory

DAY = "2026-12-08"


def _tool(name: str, **args) -> dict:
    return {"type": "tool", "tool": name, "args": args}


def _bash(command: str) -> dict:
    return _tool("Bash", command=command)


def _turn(turn: str, tools: list[dict]) -> list[dict]:
    events = [{"type": "turn_start", "turn_id": turn, "user_message": "build it",
               "ts": f"{DAY}T01:00:00+00:00"}, {"type": "llm", "turn_id": turn}]
    events += [{**tool, "turn_id": turn} for tool in tools]
    events.append({"type": "turn_end", "turn_id": turn, "ts": f"{DAY}T01:30:00+00:00"})
    return events


CLEAN = [
    _tool("Write", file_path="docs/decisions/0011-x.md"),          # docs first is fine
    _tool("Read", file_path="estate/runtime/x.py", offset=1, limit=40),
    _tool("Read", file_path="estate/runtime/x.py", offset=80, limit=40),   # another range
    _tool("Write", file_path="evals/deterministic/test_x.py"),
    _bash("make eval-changed"),
    _tool("Edit", file_path="estate/runtime/x.py"),
    _bash("make eval-changed"),
    _bash("git add estate/runtime/x.py evals/deterministic/test_x.py"),
    _bash("git commit -m 'x with its test'"),
    _tool("Edit", file_path="docs/status.md"),
    _bash("make eval"),
    _bash("git commit -m 'docs'"),                                 # a docs-only commit
]


def _rules(flags: list[dict]) -> list[str]:
    return [flag["rule"] for flag in flags]


def test_a_clean_turn_gives_no_flag():
    assert workshop_check.check(_turn("t", CLEAN), "t") == []


def test_code_before_any_test_is_flagged_once_with_the_file():
    tools = [_tool("Edit", file_path="estate/app.py"), _tool("Edit", file_path="estate/db.py"),
             _tool("Write", file_path="evals/deterministic/test_app.py"),
             _bash("git commit -m x")]
    flags = workshop_check.check(_turn("t", tools), "t")
    assert _rules(flags) == [workshop_check.CODE_BEFORE_TEST]
    assert "estate/app.py" in flags[0]["detail"]


def test_a_file_read_twice_with_the_same_range_is_flagged():
    read = _tool("Read", file_path="estate/app.py")
    flags = workshop_check.check(_turn("t", [read, _tool("Grep", pattern="x"), read]), "t")
    assert _rules(flags) == [workshop_check.READ_TWICE]
    assert "estate/app.py" in flags[0]["detail"]


def test_more_than_one_full_eval_is_flagged():
    tools = [_bash("make eval"), _bash("make eval-changed"),
             _bash(".venv/bin/python -m pytest -q evals/deterministic")]
    flags = workshop_check.check(_turn("t", tools), "t")
    assert _rules(flags) == [workshop_check.MANY_FULL]
    assert "2 times" in flags[0]["detail"]


def test_a_commit_of_code_with_no_test_is_flagged():
    tools = [_tool("Write", file_path="evals/deterministic/test_a.py"),
             _tool("Edit", file_path="estate/a.py"), _bash("git commit -m 'a and its test'"),
             _tool("Edit", file_path="estate/b.py"), _bash("git commit -m 'b alone'")]
    flags = workshop_check.check(_turn("t", tools), "t")
    assert _rules(flags) == [workshop_check.UNTESTED_COMMIT]
    assert "estate/b.py" in flags[0]["detail"] and "estate/a.py" not in flags[0]["detail"]


def test_only_the_named_turn_is_read():
    other = _turn("other", [_tool("Edit", file_path="estate/app.py"), _bash("make eval"),
                            _bash("make eval")])
    assert workshop_check.check(other + _turn("t", CLEAN), "t") == []


def test_args_cut_off_in_the_trace_still_give_the_path():
    cut = {"type": "tool", "tool": "Edit",
           "args": '{"file_path": "estate/app.py", "old_string": "a very long stri'}
    flags = workshop_check.check(_turn("t", [cut, _bash("git commit -m x")]), "t")
    assert _rules(flags) == [workshop_check.CODE_BEFORE_TEST, workshop_check.UNTESTED_COMMIT]


def test_a_workshop_copy_path_counts_as_the_repo_path():
    root = "/tmp/alfred-workshop"
    tools = [_tool("Edit", file_path=f"{root}/evals/deterministic/test_a.py"),
             _tool("Edit", file_path=f"{root}/estate/a.py"), _bash("git commit -m a")]
    assert workshop_check.check(_turn("t", tools), "t") == []


def test_a_checkout_inside_a_folder_named_alfred_keeps_its_test_files():
    root = "/tmp/code/alfred"
    tools = [_tool("Edit", file_path=f"{root}/evals/deterministic/test_a.py"),
             _tool("Edit", file_path=f"{root}/estate/a.py"), _bash("git commit -m a")]
    assert workshop_check.repo_path(f"{root}/estate/a.py") == "estate/a.py"
    assert workshop_check.repo_path(f"{root}/evals/x.py") == "evals/x.py"
    assert workshop_check.check(_turn("t", tools), "t") == []


def test_a_cut_off_read_is_not_counted_as_a_repeat():
    cut = {"type": "tool", "tool": "Read", "args": '{"file_path": "estate/app.py", "offs'}
    assert workshop_check.check(_turn("t", [cut, cut]), "t") == []


def test_a_chained_commit_still_counts_as_a_commit():
    tools = [_tool("Edit", file_path="evals/deterministic/test_a.py"),
             _tool("Edit", file_path="estate/a.py"), _bash("git add -A && git commit -m a"),
             _tool("Edit", file_path="estate/b.py"), _bash("git add -A && git commit -m b")]
    flags = workshop_check.check(_turn("t", tools), "t")
    assert _rules(flags) == [workshop_check.UNTESTED_COMMIT]
    assert "estate/b.py" in flags[0]["detail"] and "estate/a.py" not in flags[0]["detail"]


# ---- through the reflector

def _write_trace(home: Path, events: list[dict]) -> None:
    (home / "traces").mkdir(parents=True, exist_ok=True)
    (home / "traces" / f"{DAY}.jsonl").write_text(
        "".join(json.dumps(ev) + "\n" for ev in events), encoding="utf-8")


def test_the_reflector_stores_each_flag_as_a_candidate_lesson(tmp_path):
    store = SelfMemory(tmp_path, journal_dir=None, owner=("Morgan", "Vale"))
    read = _tool("Read", file_path="estate/app.py")
    tools = [read, read, _tool("Edit", file_path="estate/app.py"), _bash("make eval"),
             _bash("make eval"), _bash("git commit -m x")]
    _write_trace(tmp_path, _turn("t_w", tools))
    kept = reflector.reflect(tmp_path, "t_w", store=store)
    texts = {item["text"] for item in kept}
    assert {workshop_check.LESSONS[rule] for rule in
            (workshop_check.CODE_BEFORE_TEST, workshop_check.READ_TWICE,
             workshop_check.MANY_FULL, workshop_check.UNTESTED_COMMIT)} <= texts
    lessons = store.lessons()
    assert lessons and all(item["status"] == "candidate" for item in lessons)
    assert {item["source"] for item in lessons} <= {"test_result", "commit"}
    assert any("t_w" in item["evidence"] and "estate/app.py" in item["evidence"]
               for item in lessons)


def test_a_clean_turn_adds_no_lesson_through_the_reflector(tmp_path):
    store = SelfMemory(tmp_path, journal_dir=None, owner=("Morgan", "Vale"))
    _write_trace(tmp_path, _turn("t_c", CLEAN))
    assert reflector.reflect(tmp_path, "t_c", store=store) == []


def test_a_checker_that_raises_costs_only_its_own_lessons(tmp_path, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("bad trace")
    monkeypatch.setattr(workshop_check, "check", boom)
    store = SelfMemory(tmp_path, journal_dir=None, owner=("Morgan", "Vale"))
    _write_trace(tmp_path, _turn("t_x", [_tool("Edit", file_path="a.py")]))
    kept = reflector.reflect(tmp_path, "t_x", store=store)
    assert [item["text"] for item in kept] == [reflector.NO_COMMIT]
    assert "the workshop checker failed" in caplog.text
