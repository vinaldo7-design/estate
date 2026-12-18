"""DETERMINISTIC EVAL -- the training record's episode (estate/ops/corpus.py).

Every turn appends one line to <home>/corpus/YYYY-MM.jsonl. These checks pin
what that line promises, offline, with a scripted model:

  1. one line per turn, in the chat fine-tuning format: system, the owner's
     message, the assistant's tool call, the tool's result, the reply, and the
     tool definitions as functions
  2. nothing is cut: a 6,000 character tool result and a 2,000 character
     argument are on the line whole, where the trace keeps 500 of the argument
  3. every model call is on the line with the request as it was sent at the
     time (not as the loop left the list afterwards) and the whole response;
     the gate's small-model call is there too, with its own kind
  4. route, model, tokens and time are on the line, and the episode id is the
     turn id the receipt carries
  5. the wrapper hands the real client the very same arguments
  6. a call that fails and a turn that raises are still recorded
  7. a recorder that breaks never breaks a turn
  8. the folder and its files are readable by the owner only
"""

from __future__ import annotations

import json
import stat
from types import SimpleNamespace

import pytest

from estate.ops import corpus
from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, text_block, tool_block

SONNET = "claude-sonnet-5"
# long enough for the trace's cut, short enough to reach the model whole
# (a result over 6000 characters is saved to a file, decision 0010)
LONG_RESULT = "result " + "r" * 5900
LONG_ARG = "a" * 2000
GATE = '{"retrieve": false, "query": "", "reason": "chat"}'


def _response(blocks, n_in, n_out, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=blocks,
                           usage=SimpleNamespace(input_tokens=n_in, output_tokens=n_out))


def _script():
    return [_response([text_block(GATE)], 60, 6),                                    # the gate
            _response([text_block("Looking."), tool_block("lookup", {"q": LONG_ARG}, "tu_9")],
                      1000, 100, "tool_use"),                                        # loop 1
            _response([text_block("It says r.")], 2000, 30)]                         # loop 2


def _app(tmp_path, script):
    app = make_alfred(tmp_path / "home", client=ScriptedClient(script), model=SONNET,
                      small_model="claude-haiku-5")
    app.tools.register(Tool("lookup", "Look something up.",
                            {"type": "object", "properties": {"q": {"type": "string"}}},
                            lambda q: LONG_RESULT))
    return app


def _episodes(tmp_path) -> list[dict]:
    return list(corpus.episodes(tmp_path / "home"))


def test_a_turn_appends_one_line_in_the_chat_fine_tuning_format(tmp_path):
    app = _app(tmp_path, _script())
    result = app.respond("What does it say?", source="dashboard")

    files = corpus.months(tmp_path / "home")
    assert len(files) == 1 and len(files[0].read_text().splitlines()) == 1
    ep = _episodes(tmp_path)[0]
    roles = [m["role"] for m in ep["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant"]
    system, user, step, tool, reply = ep["messages"]
    assert system["content"] == ep["calls"][1]["request"]["system"]
    assert user["content"] == "What does it say?"
    assert step["content"] == "Looking."
    assert step["tool_calls"] == [{"id": "tu_9", "type": "function", "function": {
        "name": "lookup", "arguments": json.dumps({"q": LONG_ARG})}}]
    assert tool == {"role": "tool", "tool_call_id": "tu_9", "content": LONG_RESULT}
    assert reply["content"] == result.reply == "It says r."
    lookup = next(t for t in ep["tools"] if t["function"]["name"] == "lookup")
    assert lookup == {"type": "function", "function": {
        "name": "lookup", "description": "Look something up.",
        "parameters": {"type": "object", "properties": {"q": {"type": "string"}}}}}


def test_nothing_is_cut_where_the_trace_cuts_at_500(tmp_path):
    app = _app(tmp_path, _script())
    app.respond("What does it say?")

    call = _episodes(tmp_path)[0]["tool_calls"][0]
    assert call["tool"] == "lookup" and call["call_id"] == "tu_9"
    assert call["args"] == {"q": LONG_ARG}
    assert call["output"] == LONG_RESULT and len(call["output"]) == 5907
    assert isinstance(call["duration_ms"], int)
    traced = [json.loads(line) for f in (tmp_path / "home" / "traces").glob("*.jsonl")
              for line in f.read_text().splitlines()]
    args = next(e for e in traced if e["type"] == "tool")["args"]
    assert len(json.dumps(args)) < 600        # the trace still trims; the record does not


def test_every_model_call_is_recorded_as_sent_and_as_answered(tmp_path):
    app = _app(tmp_path, _script())
    app.respond("What does it say?")

    ep = _episodes(tmp_path)[0]
    assert [c["kind"] for c in ep["calls"]] == ["gate", "loop", "loop"]
    assert [c["n"] for c in ep["calls"]] == [1, 2, 3]
    gate, first, second = ep["calls"]
    assert gate["model"] == "claude-haiku-5" and gate["response"]["content"][0]["text"] == GATE
    # the first loop call was sent one message; the loop grew the list afterwards
    assert first["request"]["messages"] == [{"role": "user", "content": "What does it say?"}]
    assert first["request"]["model"] == SONNET and first["request"]["system"]
    assert any(t["name"] == "lookup" for t in first["request"]["tools"])
    assert first["response"]["stop_reason"] == "tool_use"
    assert first["response"]["usage"] == {"input_tokens": 1000, "output_tokens": 100}
    assert first["response"]["content"][1] == {"type": "tool_use", "id": "tu_9", "name": "lookup",
                                               "input": {"q": LONG_ARG}}
    # the second was sent the tool's result, whole
    sent = second["request"]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[2]["content"] == [{"type": "tool_result", "tool_use_id": "tu_9",
                                   "content": LONG_RESULT}]
    assert second["response"]["content"] == [{"type": "text", "text": "It says r."}]
    assert all(isinstance(c["ms"], int) and c["error"] is None for c in ep["calls"])


def test_route_model_tokens_and_time_are_on_the_line(tmp_path):
    app = _app(tmp_path, _script())
    result = app.respond("What does it say?", source="discord")

    ep = _episodes(tmp_path)[0]
    assert ep["v"] == 1
    assert ep["episode_id"] == result.receipt["turn_id"] and ep["episode_id"].startswith("t_")
    assert (ep["route"], ep["provider"], ep["model"]) == ("api", "anthropic", SONNET)
    assert (ep["source"], ep["workshop"]) == ("discord", False)
    assert ep["tokens"] == {"in": 3060, "out": 136, "by_kind": {
        "gate": {"calls": 1, "in": 60, "out": 6},
        "loop": {"calls": 2, "in": 3000, "out": 130}}}
    assert ep["ts"].endswith("+00:00") and isinstance(ep["latency_ms"], int)
    assert ep["iterations"] == 2 and ep["error"] is None and ep["history_len"] == 0
    assert ep["user"] == "What does it say?" and ep["reply"] == "It says r."


def test_a_second_turn_is_a_second_line_and_carries_the_first_as_history(tmp_path):
    app = _app(tmp_path, _script() + [_response([text_block(GATE)], 60, 6),
                                      _response([text_block("Again: r.")], 500, 5)])
    app.respond("What does it say?")
    app.respond("Say it again.")

    first, second = _episodes(tmp_path)
    assert first["episode_id"] != second["episode_id"]
    assert second["history_len"] == 2
    assert [m["role"] for m in second["messages"]] == ["system", "user", "assistant", "user",
                                                       "assistant"]
    assert second["messages"][1]["content"] == "What does it say?"
    assert second["messages"][-1]["content"] == "Again: r."
    index = [json.loads(line) for line in
             (tmp_path / "home" / "corpus" / "index.jsonl").read_text().splitlines()]
    assert [row["episode_id"] for row in index] == [first["episode_id"], second["episode_id"]]


class _Recording:
    """A client that keeps the arguments it was called with."""

    def __init__(self, fail: bool = False) -> None:
        self.seen: list[dict] = []
        self.fail = fail
        self.messages = SimpleNamespace(create=self._create, stream=self._stream)

    def _create(self, **kwargs):
        self.seen.append(kwargs)
        if self.fail:
            raise RuntimeError("the provider is down")
        return _response([text_block("ok")], 1, 1)

    def _stream(self, **kwargs):
        self.seen.append(kwargs)
        outer = self

        class Manager:
            def __enter__(self):
                return SimpleNamespace(text_stream=iter(["o", "k"]),
                                       get_final_message=lambda: _response([text_block("ok")], 1, 1))

            def __exit__(self, *exc):
                outer.closed = True
                return False
        return Manager()


def test_the_wrapper_hands_the_real_client_the_same_arguments(tmp_path):
    real = _Recording()
    episode = corpus.Episode(tmp_path, "hi")
    client = episode.wrap(real)
    messages, tools = [{"role": "user", "content": "hi"}], [{"name": "lookup"}]

    client.messages.create(model=SONNET, system="s", messages=messages, tools=tools, max_tokens=9)
    with client.messages.stream(model=SONNET, system="s", messages=messages, tools=tools,
                                max_tokens=9) as stream:
        assert list(stream.text_stream) == ["o", "k"]
        stream.get_final_message()

    for sent in real.seen:
        assert sent["messages"] is messages and sent["tools"] is tools
        assert sent == {"model": SONNET, "system": "s", "messages": messages, "tools": tools,
                        "max_tokens": 9}
    assert real.closed is True
    assert [(c["kind"], c["stream"]) for c in episode.calls] == [("loop", False), ("loop", True)]
    assert all(c["response"]["content"] == [{"type": "text", "text": "ok"}] for c in episode.calls)
    # a client with no stream is offered none, so the loop does not try to stream
    plain = SimpleNamespace(messages=SimpleNamespace(create=real.messages.create))
    assert not hasattr(episode.wrap(plain).messages, "stream")


def test_the_tools_off_call_after_the_step_limit_is_kind_final(tmp_path):
    episode = corpus.Episode(tmp_path, "hi")
    episode.wrap(_Recording()).messages.create(model=SONNET, messages=[],
                                               tool_choice={"type": "none"})
    assert episode.calls[0]["kind"] == "final"


def test_a_call_that_fails_is_on_the_record_with_its_error(tmp_path):
    episode = corpus.Episode(tmp_path, "hi")
    with pytest.raises(RuntimeError):
        episode.wrap(_Recording(fail=True)).messages.create(model=SONNET, messages=[])
    call = episode.calls[0]
    assert call["error"] == "RuntimeError: the provider is down" and call["response"] is None
    assert isinstance(call["ms"], int)


def test_a_turn_that_raises_is_written_with_its_error_and_no_reply(tmp_path):
    def broken(**kwargs):
        raise RuntimeError("the provider is down")

    app = make_alfred(tmp_path / "home", client=SimpleNamespace(
        messages=SimpleNamespace(create=broken)), model=SONNET)
    # the gate fails open, so the loop's own call is the one that raises
    with pytest.raises(RuntimeError):
        app.respond("Hello?")

    ep = _episodes(tmp_path)[0]
    assert ep["error"] == "RuntimeError: the provider is down" and ep["reply"] is None
    assert ep["messages"][-1] == {"role": "user", "content": "Hello?"}
    assert ep["calls"][-1]["error"] == "RuntimeError: the provider is down"
    assert app._episode is None and app.memory.recorder is None


def test_a_recorder_that_breaks_never_breaks_a_turn(tmp_path, monkeypatch):
    def refuse(path, record):
        raise OSError("disk full")

    monkeypatch.setattr(corpus, "_append", refuse)
    monkeypatch.setattr(corpus, "normalise", lambda kwargs: 1 / 0)
    app = _app(tmp_path, _script())

    assert app.respond("What does it say?").reply == "It says r."
    assert _episodes(tmp_path) == []


def test_the_record_is_readable_by_the_owner_only(tmp_path):
    app = _app(tmp_path, _script())
    app.respond("What does it say?")

    folder = tmp_path / "home" / "corpus"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for path in folder.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path.name
