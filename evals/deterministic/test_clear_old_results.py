"""DETERMINISTIC EVAL: tool outputs older than the last 3 turns are cleared
from the history a new turn is sent (decision 0010). The call stays, the
output becomes a stub, and the current turn is never touched."""

from __future__ import annotations

import copy
from types import SimpleNamespace

from estate.memory import tool_note
from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, text_block


def _record(n: int) -> str:
    return "Done.\n" + tool_note.note([
        {"tool": "search_web", "args": {"q": f"q{n}"}, "output": "x" * 1000},
        {"tool": "create_event", "args": {"title": "Lunch; with Sam"}, "output": "Created; ok"}])


def _history(turns: int) -> list[dict]:
    out = []
    for n in range(turns):
        out += [{"role": "user", "content": f"ask {n}"},
                {"role": "assistant", "content": _record(n)}]
    return out


def test_one_record_keeps_the_calls_and_loses_the_outputs():
    record = tool_note.cleared(_record(0))
    assert record.startswith("Done.\n[tools used: search_web({'q': 'q0'}) -> ")
    assert "tool search_web returned 1000 characters, cleared" in record
    assert "create_event({'title': 'Lunch; with Sam'}) -> tool create_event returned 11 characters" in record
    assert "xxx" not in record and record.endswith("cleared]")
    assert tool_note.cleared(record) == record        # clearing twice changes nothing


def test_only_turns_older_than_the_last_three_are_cleared():
    history = _history(5)
    before = [dict(m) for m in history]
    out = tool_note.clear_old(history)
    assert history == before                          # the session's own list is untouched
    assistant = [m["content"] for m in out if m["role"] == "assistant"]
    assert all("cleared" in a for a in assistant[:2])
    assert assistant[2:] == [_record(2), _record(3), _record(4)]
    assert [m["content"] for m in out if m["role"] == "user"] == [f"ask {n}" for n in range(5)]


def test_a_reply_without_tools_is_left_alone():
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello."}] * 5
    assert tool_note.clear_old(history) == history


def test_a_turn_is_sent_cleared_history_and_its_own_results_whole(tmp_path):
    def response(blocks, stop="end_turn"):
        return SimpleNamespace(stop_reason=stop, content=blocks,
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    tool_use = SimpleNamespace(type="tool_use", id="t1", name="fetch", input={})

    class Recording(ScriptedClient):
        def __init__(self, script):
            super().__init__(script)
            self.calls = []

        def _create(self, **kwargs):
            self.calls.append(copy.deepcopy(kwargs))
            return super()._create(**kwargs)
    client = Recording([
        response([text_block('{"retrieve": false, "query": "", "reason": "chat"}')]),
        response([tool_use], "tool_use"),
        response([text_block("Here.")])])
    app = make_alfred(tmp_path / "home", client=client, history_turns=6)
    app.tools.register(Tool("fetch", "", {"type": "object"}, lambda: "y" * 900))
    app.session.history = _history(5)
    app.respond("and now?")
    last = client.calls[-1]["messages"]
    sent = [m["content"] for m in last if m["role"] == "assistant" and isinstance(m["content"], str)]
    assert "cleared" in sent[0] and "cleared" in sent[1] and sent[2] == _record(2)
    results = [b for m in last if isinstance(m["content"], list) for b in m["content"]
               if isinstance(b, dict) and b.get("type") == "tool_result"]
    assert results and "y" * 900 in str(results[0]["content"])   # this turn's result, whole
