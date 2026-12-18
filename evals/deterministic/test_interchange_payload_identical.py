"""DETERMINISTIC EVAL -- the Interchange map never changes a request.

The map is derived at read time, and a charter is audit only: nothing here
is loaded into a prompt, and nothing blocks a tool. This runs one scripted
turn twice (tool calls, a trim, the forced final answer, the gate call before
and the consolidation call after) and compares every request the fake client
was sent:

- once in a plain home, with the map never read;
- once in a home that already holds a charter, with the map read before the
  turn, again on every event the turn emits, and after it.

It mirrors test_manifest_payload_identical.py, which makes the same promise
for the context ledger's recorder.
"""

from __future__ import annotations

import datetime
import json
from types import SimpleNamespace

import pytest

from estate.app import Alfred
from estate.ops import interchange
from evals.manifest_turn import tool_turn

FLAGS = {"ESTATE_CONTEXT_MANIFEST": True, "shared_memory": True, "ESTATE_GRAPH_WORKFLOWS": True}
# The scripted turn's own route, so the charter binds to it: the audit finds
# the turn "on" a charter and still changes nothing.
CHARTER = {
    "charter": 1, "name": "Long answers", "slug": "long-answers",
    "created": "2026-11-10T09:00:00+00:00",
    "signature": "- | skip | - | big | max_iterations_final_answer",
    "head": {"triage": None, "gate": "skip", "skills": []}, "allowed_tools": [],
    "legs": [], "exit": "max_iterations_final_answer", "source_turns": ["t_earlier"],
    "window": "all",
}


def _plain(value):
    if isinstance(value, SimpleNamespace):
        return {"<object>": _plain(vars(value))}
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    return value


def _requests(turn) -> list[str]:
    """Each request as text, with the temp home's path taken out."""
    return [json.dumps(_plain(call), sort_keys=True, default=str)
            .replace(str(turn.home), "<home>") for call in turn.client.calls]


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    """The system prompt carries the time to the minute, so both runs see
    the same one."""
    class Fixed(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 10, 9, 30, tzinfo=tz)

    monkeypatch.setattr(datetime, "datetime", Fixed)


def _watched(home, monkeypatch) -> tuple[SimpleNamespace, list[dict]]:
    """The scripted tool turn in `home`, with the map read on every event."""
    folder = home / "charters"
    folder.mkdir(parents=True)
    (folder / "long-answers.md").write_text(interchange.render_charter(CHARTER), encoding="utf-8")
    seen: list[dict] = []

    def read_map() -> None:
        for window in interchange.WINDOWS:
            seen.append(interchange.payload(home, window=window, flags=FLAGS))
        interchange.charter_action(home, {"action": "propose", "signature": CHARTER["signature"]}, FLAGS)

    respond = Alfred.respond

    def respond_while_the_page_is_open(self, message, observer=None, **kwargs):
        def both(kind, event):
            if observer:
                observer(kind, event)
            read_map()
        return respond(self, message, observer=both, **kwargs)

    read_map()                                       # the page is open before the turn
    monkeypatch.setattr(Alfred, "respond", respond_while_the_page_is_open)
    turn = tool_turn(home)
    monkeypatch.setattr(Alfred, "respond", respond)
    read_map()                                       # and after it
    return turn, seen


def test_requests_are_identical_with_the_map_open_and_closed(tmp_path, monkeypatch):
    closed = tool_turn(tmp_path / "closed")
    opened, seen = _watched(tmp_path / "open", monkeypatch)
    assert len(closed.client.calls) == len(opened.client.calls) == 6
    for sent_closed, sent_open in zip(_requests(closed), _requests(opened), strict=True):
        assert sent_closed == sent_open
    # and the turn's own results are the same
    assert closed.result.reply == opened.result.reply == "final answer"
    assert closed.result.iterations == opened.result.iterations
    assert [kind for kind, _ in closed.events] == [kind for kind, _ in opened.events]
    # the comparison means something only if the map really was read mid-turn
    assert len(seen) > 3 * len(opened.events)
    assert any(data["turns"] and data["turns"][0]["unfinished"] for data in seen), "read while the turn ran"
    assert not (tmp_path / "closed" / "charters").exists()


def test_the_charter_was_in_force_and_blocked_nothing(tmp_path, monkeypatch):
    """The charter allows no tool, the turn calls one three times, and every
    call still runs: the audit reports the drift and stops there."""
    turn, seen = _watched(tmp_path / "open", monkeypatch)
    last = seen[-1]
    (derived,) = last["turns"]
    assert derived["signature"]["key"] == CHARTER["signature"]
    assert derived["audit"] == {"class": "drifted", "charter": "long-answers", "tool": "big",
                                "station": "big", "after": "model"}
    assert last["audit"] == {"drifted": 1} and [c["slug"] for c in last["charters"]] == ["long-answers"]
    tool_calls = [event for kind, event in turn.events if kind == "tool"]
    assert len(tool_calls) == 3 and all(event["tool"] == "big" for event in tool_calls)
    assert turn.result.reply == "final answer"
    # reading the map wrote no file of its own: the one charter is the one put there
    assert [p.name for p in (turn.home / "charters").iterdir()] == ["long-answers.md"]


def test_a_broken_charter_file_cannot_fail_or_change_a_turn(tmp_path, monkeypatch):
    clean = tool_turn(tmp_path / "clean")
    home = tmp_path / "broken"
    (home / "charters").mkdir(parents=True)
    (home / "charters" / "long-answers.md").write_text("---\nnot: [json\n---\n", encoding="utf-8")
    (home / "charters" / "empty.md").write_text("", encoding="utf-8")
    broken = tool_turn(home)
    assert broken.result.reply == "final answer" and _requests(broken) == _requests(clean)
    data = interchange.payload(home, window="all", flags=FLAGS)
    assert data["charters"] == [] and data["charter_files_unread"] == ["empty.md", "long-answers.md"]
    assert data["audit"] == {"unchartered": 1}
