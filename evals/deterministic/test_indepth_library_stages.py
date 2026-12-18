"""Donna's stage times on the Library page, derived at read time from what her night run keeps:
the run row's start and end, and the label on each trace `turn_start` line. Offline, a temp home."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import indepth_library
from estate.runtime.oracle import store

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
NOTE = "1 briefed; ai ran; 0 requests"


def _at(clock: str) -> str:
    return f"2026-12-10T{clock}+00:00"


def _home(tmp_path: Path, rows: list[dict]) -> Path:
    folder = tmp_path / store.FOLDER
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / store.DB)
    conn.executescript(store.SCHEMA)
    conn.execute("INSERT INTO runs (kind, desk, status, tokens, note, started_at, ended_at) "
                 "VALUES ('night', '2026-12-10', 'done', 1000, ?, ?, ?)",
                 (NOTE, _at("01:00:00"), _at("01:10:00")))
    conn.commit()
    conn.close()
    (tmp_path / "traces").mkdir()
    lines = "".join(json.dumps({"agent": "oracle", **r}) + "\n" for r in rows)
    (tmp_path / "traces" / "2026-12-10.jsonl").write_text(lines, encoding="utf-8")
    return tmp_path


def _did(home: Path) -> dict:
    return indepth_library.sections(home, NOW)["sections"]["did"]


def test_stages_come_from_the_turn_labels_and_the_run_row(tmp_path):
    usage = {"in": 1000, "out": 100, "cached": 400}
    home = _home(tmp_path, [
        {"type": "turn_start", "ts": _at("01:01:00"), "turn_id": "A", "oracle": "reader:ai"},
        {"type": "llm", "ts": _at("01:02:00"), "usage": usage},
        {"type": "turn_end", "ts": _at("01:04:00"), "turn_id": "A"},
        {"type": "turn_start", "ts": _at("01:05:00"), "turn_id": "E", "oracle": "editor"},
        {"type": "llm", "ts": _at("01:06:00"), "usage": {"in": 50, "out": 10}},
        {"type": "turn_end", "ts": _at("01:08:00"), "turn_id": "E"},
    ])
    did = _did(home)
    got = {s["key"]: s for s in did["stages"]}
    assert list(got) == ["plan", "read", "edit", "file"]
    assert (got["plan"]["from"], got["plan"]["to"], got["plan"]["minutes"]) == (
        _at("01:00:00"), _at("01:01:00"), 1.0)
    assert (got["read"]["from"], got["read"]["to"], got["read"]["minutes"], got["read"]["tokens"]) == (
        _at("01:01:00"), _at("01:04:00"), 3.0, 700)
    assert (got["edit"]["from"], got["edit"]["to"], got["edit"]["minutes"], got["edit"]["tokens"]) == (
        _at("01:05:00"), _at("01:08:00"), 3.0, 60)
    assert (got["file"]["from"], got["file"]["to"], got["file"]["minutes"], got["file"]["tokens"]) == (
        _at("01:08:00"), _at("01:10:00"), 2.0, None)
    stage_of = {row["at"]: row["stage"] for row in did["log"]}
    assert stage_of[_at("01:02:00")] == "Reading" and stage_of[_at("01:06:00")] == "Editing"
    assert stage_of[_at("01:08:00")] == "Filing"


def test_no_editor_turn_leaves_editing_unmeasured(tmp_path):
    home = _home(tmp_path, [
        {"type": "turn_start", "ts": _at("01:01:00"), "turn_id": "A", "oracle": "reader:ai"},
        {"type": "turn_end", "ts": _at("01:04:00"), "turn_id": "A"},
    ])
    got = {s["key"]: s for s in _did(home)["stages"]}
    assert "edit" not in got
    assert got["read"]["minutes"] == 3.0 and got["file"]["from"] == _at("01:04:00")


def test_unlabelled_turns_give_no_stages_and_say_so(tmp_path):
    home = _home(tmp_path, [{"type": "turn_start", "ts": _at("01:01:00"), "turn_id": "A"},
                            {"type": "turn_end", "ts": _at("01:04:00"), "turn_id": "A"}])
    out = indepth_library.sections(home, NOW)
    assert out["sections"]["did"]["stages"] is None
    assert all(row["stage"] is None for row in out["sections"]["did"]["log"])
    assert any("stage times are not recorded" in g for g in out["gaps"])


def test_derivation_writes_nothing(tmp_path):
    home = _home(tmp_path, [{"type": "turn_start", "ts": _at("01:01:00"), "oracle": "editor"}])
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    _did(home)
    assert before == {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
