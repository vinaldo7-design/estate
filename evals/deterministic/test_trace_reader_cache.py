"""DETERMINISTIC EVAL: the shared trace reader parses only what is new.

observability.read_events keeps each file's parsed events between reads
(2026-12-08 audit: every dashboard refresh re-parsed every trace file). These
pin that a cached read answers exactly what a fresh parse would: appended
lines appear, a half-written line waits, a replaced file is read again, and a
file that is not UTF-8 is reported, not read.
"""

from __future__ import annotations

import json
import os

from estate.ops import observability


def _write(path, events, mode="a"):
    with path.open(mode, encoding="utf-8") as trace:
        for ev in events:
            trace.write(json.dumps(ev) + "\n")


def _fresh(home):
    out = []
    for path in sorted((home / "traces").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(ev, dict):
                out.append(ev)
    return out


def test_appended_events_appear_and_old_ones_are_not_parsed_again(tmp_path, monkeypatch):
    (tmp_path / "traces").mkdir()
    old, today = tmp_path / "traces" / "2026-12-07.jsonl", tmp_path / "traces" / "2026-12-08.jsonl"
    _write(old, [{"type": "turn_start", "n": 1}, {"type": "turn_end", "n": 2}])
    _write(today, [{"type": "turn_start", "n": 3}])
    first, errors, names = observability.read_events(tmp_path)
    assert first == _fresh(tmp_path) and errors == [] and names == [old.name, today.name]

    parsed = []
    real = observability._parse
    monkeypatch.setattr(observability, "_parse", lambda raw, events: (parsed.append(raw), real(raw, events)))
    _write(today, [{"type": "turn_end", "n": 4}])
    second, _, _ = observability.read_events(tmp_path)
    assert second == _fresh(tmp_path)
    assert [ev["n"] for ev in second] == [1, 2, 3, 4]
    assert parsed == [b'{"type": "turn_end", "n": 4}\n']   # only the new line, only today's file

    parsed.clear()
    assert observability.read_events(tmp_path)[0] == second
    assert parsed == []                                       # nothing new: nothing parsed


def test_a_half_written_line_waits_for_its_newline(tmp_path):
    (tmp_path / "traces").mkdir()
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    _write(path, [{"type": "turn_start", "n": 1}])
    with path.open("a", encoding="utf-8") as trace:
        trace.write('{"type": "turn_end", ')
    assert [ev["n"] for ev in observability.read_events(tmp_path)[0]] == [1]
    with path.open("a", encoding="utf-8") as trace:
        trace.write('"n": 2}\n')
    assert [ev["n"] for ev in observability.read_events(tmp_path)[0]] == [1, 2]


def test_a_replaced_or_shrunk_file_is_read_again(tmp_path):
    (tmp_path / "traces").mkdir()
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    _write(path, [{"type": "a", "n": n} for n in range(5)])
    assert len(observability.read_events(tmp_path)[0]) == 5
    _write(path, [{"type": "b", "n": 9}], mode="w")             # shorter: read from the start
    assert observability.read_events(tmp_path)[0] == [{"type": "b", "n": 9}]
    other = tmp_path / "other.jsonl"
    _write(other, [{"type": "c", "n": n} for n in range(3)])
    os.replace(other, path)                                       # a new file, longer than the old offset
    assert observability.read_events(tmp_path)[0] == _fresh(tmp_path)


def test_a_file_that_is_not_utf8_is_reported(tmp_path):
    (tmp_path / "traces").mkdir()
    good, bad = tmp_path / "traces" / "2026-12-08.jsonl", tmp_path / "traces" / "2026-01-01.jsonl"
    _write(good, [{"type": "turn_start"}])
    bad.write_bytes(b'{"type": "x", "text": "\xff\xfe"}\n')
    events, errors, _ = observability.read_events(tmp_path)
    assert events == [{"type": "turn_start"}]
    assert [e["file"] for e in errors] == [bad.name]
    assert observability.read_events(tmp_path)[1] == errors     # still reported on the next read
