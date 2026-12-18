"""Workshop stats read the trace through the shared reader (decision 0042).

`workshop_stats.read` used to parse every trace file itself. It now calls
`observability.read_events`, the incremental reader the dashboard uses, and
the rows it gives must not change.
"""

from __future__ import annotations

import json

from estate.ops import observability, workshop_stats

EVENTS = [
    {"type": "turn_start", "turn_id": "t1", "ts": "2026-12-08T01:00:00+00:00",
     "user_message": "Build the thing."},
    {"type": "llm", "turn_id": "t1"},
    {"type": "tool", "tool": "Edit", "args": {"file_path": "a.py"}},
    {"type": "tool", "tool": "Bash", "args": {"command": "make eval"}},
    {"type": "turn_end", "turn_id": "t1", "ts": "2026-12-08T01:06:00+00:00"},
    {"type": "turn_start", "turn_id": "t2", "ts": "2026-12-09T02:00:00+00:00",
     "user_message": "Fix the other thing."},
    {"type": "llm", "turn_id": "t2"},
    {"type": "tool", "tool": "Read", "args": {"file_path": "b.py"}},
    {"type": "tool", "tool": "Bash", "args": {"command": "git commit -m x"}},
]


def _write(home, events, day, extra=""):
    traces = home / "traces"
    traces.mkdir(exist_ok=True)
    (traces / f"{day}.jsonl").write_text(
        "\n".join(json.dumps(e) for e in events) + "\n" + extra, encoding="utf-8")


def test_workshop_stats_are_the_same_through_the_shared_reader(tmp_path):
    _write(tmp_path, EVENTS[:5], "2026-12-08", extra="not json\n42\n")
    _write(tmp_path, EVENTS[5:], "2026-12-09")
    expected = workshop_stats.summarize(EVENTS)
    assert [r["turn_id"] for r in expected] == ["t1", "t2"]
    assert workshop_stats.read(tmp_path) == observability.read_events(tmp_path)[0] == EVENTS
    assert workshop_stats.summarize(workshop_stats.read(tmp_path)) == expected
    page = workshop_stats.payload(tmp_path)["rows"]
    assert [{k: v for k, v in r.items() if k != "steps_per_minute"} for r in page] == expected


def test_a_line_without_its_newline_waits_for_the_next_read(tmp_path):
    """The one difference from the old reader: a last line still being
    written is read once its newline lands. The tracer ends every line."""
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    _write(tmp_path, EVENTS[:4], "2026-12-08", extra=json.dumps(EVENTS[4]))
    (row,) = workshop_stats.summarize(workshop_stats.read(tmp_path))
    assert not row["finished"]
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    (row,) = workshop_stats.summarize(workshop_stats.read(tmp_path))
    assert row["finished"] and row["minutes"] == 6.0


def test_a_second_read_reuses_the_shared_cache(tmp_path):
    _write(tmp_path, EVENTS, "2026-12-08")
    first = workshop_stats.read(tmp_path)
    key = str(tmp_path / "traces" / "2026-12-08.jsonl")
    assert key in observability._FILES
    assert observability._FILES[key]["events"] == first
    second = workshop_stats.read(tmp_path)
    assert second == first
    assert workshop_stats.summarize(second) == workshop_stats.summarize(EVENTS)
