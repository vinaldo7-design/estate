"""The dashboard parses the spend ledger once per change, not on every poll.

usage.jsonl reached 3 MB, and every 5-second /api/command poll parsed it twice
(spend and hours). The parsed rows are now kept until the file's size or
mtime changes.
"""

from __future__ import annotations

import json

from estate.ops import command


def _write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_second_read_reuses_the_parse(tmp_path, monkeypatch):
    _write(tmp_path / "usage.jsonl", [{"in": 1, "out": 2}])
    first = command._ledger(tmp_path)
    calls = []
    real = command.json.loads
    monkeypatch.setattr(command.json, "loads", lambda s: calls.append(s) or real(s))
    assert command._ledger(tmp_path) == first
    assert calls == []


def test_an_appended_row_is_seen(tmp_path):
    path = tmp_path / "usage.jsonl"
    _write(path, [{"in": 1, "out": 2}])
    assert len(command._ledger(tmp_path)) == 1
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"in": 3, "out": 4}) + "\n")
    assert [r["in"] for r in command._ledger(tmp_path)] == [1, 3]


def test_no_ledger_is_none(tmp_path):
    assert command._ledger(tmp_path) is None
