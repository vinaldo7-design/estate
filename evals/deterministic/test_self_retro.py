"""DETERMINISTIC EVAL: a workshop turn's retro joins its journal entry (decision 0014).

When a workshop turn ends, the reflector keeps its steps, minutes and eval
counts in self.db (`retros`). The turn's journal file is written in the
workshop copy and imported only once merged, so the join is by time: the
earliest entry with no retro, imported after the turn started, dated within
a day of it. Either side may arrive second.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from estate.runtime import reflector
from estate.runtime.selfmem import SelfMemory

OWNER = ("Morgan",)
ENTRY = {"asked": "The owner asked for a retro.", "changed": "Added retros.", "outcome": "Committed."}


def _iso(delta_hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=delta_hours)).isoformat(timespec="milliseconds")


def _turn(turn_id="t_r", start_hours=-1.0):
    return {"turn_id": turn_id, "start": _iso(start_hours), "steps": 42, "minutes": 31.5,
            "full_evals": 1, "quick_evals": 3, "commits": 2}


def _file(folder, key, **extra):
    folder.mkdir(exist_ok=True)
    (folder / f"{key}.json").write_text(json.dumps({**ENTRY, **extra}), encoding="utf-8")


def test_a_retro_kept_before_the_entry_is_attached_when_it_is_imported(tmp_path):
    SelfMemory(tmp_path, journal_dir=None, owner=OWNER).add_retro(
        _turn(), [{"passed": 10, "failed": 1}, {"passed": 11, "failed": 0}])
    _file(tmp_path / "journal", "2026-12-08-retro", date=datetime.now(UTC).date().isoformat())
    (entry,) = SelfMemory(tmp_path, journal_dir=tmp_path / "journal", owner=OWNER).journal()
    retro = entry["retro"]
    assert (retro["steps"], retro["minutes"], retro["commits"]) == (42, 31.5, 2)
    assert (retro["eval_runs"], retro["eval_passed"], retro["eval_failed"]) == (2, 11, 0)
    assert (retro["full_evals"], retro["quick_evals"]) == (1, 3)


def test_an_entry_imported_first_takes_the_retro_that_follows(tmp_path):
    _file(tmp_path / "journal", "2026-12-08-retro")
    store = SelfMemory(tmp_path, journal_dir=tmp_path / "journal", owner=OWNER)
    # The entry was imported just now; a turn that started an hour ago owns it.
    store.add_retro(_turn())
    assert store.journal()[0]["retro"]["turn_id"] == "t_r"


def test_an_older_entry_or_another_day_takes_no_retro(tmp_path):
    _file(tmp_path / "journal", "2026-12-01-old", date="2026-12-01")
    store = SelfMemory(tmp_path, journal_dir=tmp_path / "journal", owner=OWNER)
    store.add_retro(_turn("t_later", start_hours=+1))    # started after the import
    store.add_retro(_turn("t_now"))                        # the entry is dated a week back
    assert store.journal()[0]["retro"] is None


def test_the_reflector_keeps_the_retro_from_the_trace(tmp_path):
    start = datetime.now(UTC) - timedelta(minutes=30)
    events = [{"type": "turn_start", "turn_id": "t_w", "ts": start.isoformat(), "user_message": "build"},
              {"type": "llm", "turn_id": "t_w", "ts": (start + timedelta(minutes=1)).isoformat()},
              {"type": "tool", "turn_id": "t_w", "tool": "Edit", "args": {},
               "ts": (start + timedelta(minutes=2)).isoformat()},
              {"type": "turn_end", "turn_id": "t_w", "ts": (start + timedelta(minutes=20)).isoformat()}]
    (tmp_path / "traces").mkdir()
    # every line ends in a newline, as the tracer writes it: the shared reader
    # waits for a line's newline (decision 0042)
    (tmp_path / "traces" / "t.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events),
                                                 encoding="utf-8")
    store = SelfMemory(tmp_path, journal_dir=None, owner=OWNER)
    reflector.reflect(tmp_path, "t_w", store=store)
    _file(tmp_path / "journal", "2026-12-08-w")
    (entry,) = SelfMemory(tmp_path, journal_dir=tmp_path / "journal", owner=OWNER).journal()
    assert entry["retro"]["steps"] == 1 and entry["retro"]["minutes"] == 20.0
