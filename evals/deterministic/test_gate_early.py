"""DETERMINISTIC EVAL: the retrieval gate, off the critical path where it safely can be (decision 0044).

The gate's small-model call needs only the message. On a research turn with
Shared Memory connected, two Shared Memory searches run before the prompt is
built, and they do not need the gate either. So the gate's call now starts
before them and runs while they do. The prompt still waits for the gate's
decision, so memory the turn needs still reaches the model, and the gate's
events come out exactly as they did, in the same order.

Every other turn decides the gate inline, as before. A fake slow gate and fake
slow searches stand in for the network; nothing here reads ~/.estate.
"""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.db import connect
from estate.memory import Memory, brain
from estate.tools import shared_memory
from evals.helpers import ScriptedClient, make_alfred, response, text_block

RETRIEVE = '{"retrieve": true, "query": "meeting Alex", "reason": "personal"}'
QUESTION = "When is my meeting with Alex?"
RESEARCH = "research the competitors of mem0"


def _is_gate(kwargs) -> bool:
    return "retrieval gate" in str(kwargs.get("messages", [{}])[0].get("content", ""))


def _memory(tmp_path, create) -> Memory:
    settings = Settings(home=tmp_path)
    settings.ensure_home()
    memory = Memory(connect(tmp_path), settings,
                    SimpleNamespace(messages=SimpleNamespace(create=create)))
    memory.facts.add("alex", "Meeting with Alex on Friday at 3pm")
    return memory


# --- the Memory side: start early, collect later --------------------------------

def test_start_gate_returns_at_once_and_the_prompt_still_waits_for_it(tmp_path):
    started, release = threading.Event(), threading.Event()

    def create(**kwargs):
        started.set()
        assert release.wait(5), "the test never released the gate"
        return response([text_block(RETRIEVE)])
    memory = _memory(tmp_path, create)

    memory.start_gate(QUESTION)
    assert started.wait(5), "the gate's call started"
    assert not release.is_set(), "start_gate returned while the gate's call was still running"

    threading.Timer(0.2, release.set).start()
    events: list = []
    out = memory.gated_retrieve(QUESTION, notify=lambda k, e: events.append((k, e)))
    assert "Friday" in out, "the prompt waited for the gate and got the memory it needed"
    assert [e["decision"] for k, e in events if k == "gate"] == ["retrieve"]


def test_an_early_gate_reports_exactly_what_an_inline_gate_does(tmp_path):
    calls: list = []

    def create(**kwargs):
        calls.append(threading.current_thread().name)
        return response([text_block(RETRIEVE)])

    inline, early = _memory(tmp_path / "inline", create), _memory(tmp_path / "early", create)
    inline_events: list = []
    inline_out = inline.gated_retrieve(QUESTION, notify=lambda k, e: inline_events.append((k, e)))
    early_events: list = []
    early.start_gate(QUESTION)
    early_out = early.gated_retrieve(QUESTION, notify=lambda k, e: early_events.append((k, e)))

    assert early_out == inline_out
    assert early_events == inline_events, "same events, same payloads, same order"
    assert [k for k, _ in early_events][:2] == ["llm", "gate"]
    assert early_events[0][1]["kind"] == "gate", "the early call is still counted as the gate's"
    assert calls == ["MainThread", "retrieval-gate"]


def test_an_early_gate_for_another_message_is_counted_and_not_used(tmp_path):
    asked: list = []

    def create(**kwargs):
        asked.append(kwargs["messages"][0]["content"])
        return response([text_block(RETRIEVE)])
    memory = _memory(tmp_path, create)
    memory.start_gate("What is Raj's number?")
    events: list = []
    memory.gated_retrieve(QUESTION, notify=lambda k, e: events.append((k, e)))
    assert len(asked) == 2 and QUESTION in asked[1], "the turn's own message was decided"
    assert [e["kind"] for k, e in events if k == "llm"] == ["gate", "gate"], "both calls counted"
    events.clear()
    memory.gated_retrieve(QUESTION, notify=lambda k, e: events.append((k, e)))
    assert [e["by"] for k, e in events if k == "gate"] == ["cache"], "nothing early is left over"


def test_a_rule_message_started_early_still_costs_no_call(tmp_path):
    def create(**kwargs):
        raise AssertionError("the rule path made a model call")
    memory = _memory(tmp_path, create)
    memory.start_gate("thanks")
    events: list = []
    assert memory.gated_retrieve("thanks", notify=lambda k, e: events.append((k, e))) == ""
    assert [e["by"] for k, e in events if k == "gate"] == ["rule"]
    assert not [e for k, e in events if k == "llm"]


# --- the turn side: only the research read-first overlaps the gate -----------------

class SlowGateClient(ScriptedClient):
    """The scripted model. Its gate call takes `gate_s` seconds and notes the
    thread it ran on; every call keeps its system prompt."""

    def __init__(self, script, gate_s: float = 0.0):
        super().__init__(script)
        self.gate_s, self.gate_threads, self.systems = gate_s, [], []
        self.gate_started = threading.Event()

    def _create(self, **kwargs):
        if _is_gate(kwargs):
            self.gate_threads.append(threading.current_thread().name)
            self.gate_started.set()
            time.sleep(self.gate_s)
        self.systems.append(kwargs.get("system", ""))
        return super()._create(**kwargs)


class FakeBridge:
    def __init__(self, config_path, search):
        self.config_path, self.search, self.calls = config_path, search, []

    def connected(self, server):
        return server == "shared_memory"

    def call(self, server, tool, args):
        self.calls.append((tool, args))
        return self.search(args) if tool == "memory.search" else json.dumps({"memory": {}})

    def close(self):
        pass


def _app(tmp_path, monkeypatch, client, search):
    import estate.app

    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"servers": [
        {"name": "shared_memory", "url": shared_memory.URL, "auth_env": "ESTATE_MEMORY_API_KEY"}]}),
        encoding="utf-8")
    bridge = FakeBridge(path, search)
    real_build = estate.app.build_registry

    def build_with_bridge(*args, **kwargs):
        registry = real_build(*args, **kwargs)
        registry.mcp_bridge = bridge
        return registry

    monkeypatch.setattr(estate.app, "build_registry", build_with_bridge)
    app = make_alfred(tmp_path / "home", client=client, consolidate_every=50)
    app.memory.facts.add("mem0", "The owner last reviewed Mem0 competitors with Priya")
    return app


EMPTY = json.dumps({"entries": [], "scope_effective": "all", "degraded": []})
GATE_RETRIEVE = response([text_block(
    '{"retrieve": true, "query": "Mem0 competitors", "reason": "earlier work"}')])


def test_the_research_searches_run_while_the_gate_decides(tmp_path, monkeypatch):
    client = SlowGateClient([GATE_RETRIEVE, response([text_block("Two vendors.")])], gate_s=0.3)
    overlapped: list[bool] = []

    def search(args):
        # waits for the gate's call to start: before this change it could not,
        # because the gate ran only after both searches had finished
        overlapped.append(client.gate_started.wait(5))
        return EMPTY

    app = _app(tmp_path, monkeypatch, client, search)
    events: list = []
    result = app.respond(RESEARCH, observer=lambda k, e: events.append((k, e)))

    assert result.reply == "Two vendors."
    assert overlapped == [True, True], "both searches ran while the gate's call was in flight"
    assert client.gate_threads == ["retrieval-gate"]
    # the prompt waited for the gate: the memory it retrieved is in the loop's first call
    assert "Relevant memory" in client.systems[1] and "Priya" in client.systems[1]
    # and the trace reads as before: the searches, then the gate's call, then its decision
    kinds = [(k, e.get("kind") or e.get("tool")) for k, e in events
             if k in ("tool", "llm", "gate")]
    assert kinds[:4] == [("tool", brain.TOOL), ("tool", brain.TOOL), ("llm", "gate"),
                         ("gate", None)]


def test_a_turn_that_is_not_research_decides_the_gate_inline(tmp_path, monkeypatch):
    client = SlowGateClient([GATE_RETRIEVE, response([text_block("4pm.")])])
    app = _app(tmp_path, monkeypatch, client, lambda args: EMPTY)
    app.respond("what did I decide about Mem0?")
    assert client.gate_threads == ["MainThread"], "no other work to overlap, so nothing changes"
    assert "Priya" in client.systems[1], "and the prompt still has the memory it needs"


def test_a_slow_gate_and_slow_searches_now_overlap(tmp_path, monkeypatch, capsys):
    """The measurement in decision 0044: the same research turn, with the gate
    started inline (before) and early (after)."""
    gate_s, search_s = 0.5, 0.3

    def search(args):
        time.sleep(search_s)
        return EMPTY

    def timed(home, start_early: bool) -> float:
        client = SlowGateClient([GATE_RETRIEVE, response([text_block("Two vendors.")])],
                                gate_s=gate_s)
        app = _app(home, monkeypatch, client, search)
        if not start_early:
            monkeypatch.setattr(app.memory, "start_gate", lambda message: None)
        t0 = time.perf_counter()
        app.respond(RESEARCH)
        took = time.perf_counter() - t0
        assert "Priya" in client.systems[1]
        return took

    before = timed(tmp_path / "before", start_early=False)
    after = timed(tmp_path / "after", start_early=True)
    with capsys.disabled():
        print(f"\n[decision 0044] research turn: before {before:.2f} s, after {after:.2f} s "
              f"(gate {gate_s} s, searches 2 x {search_s} s)")
    assert before >= gate_s + 2 * search_s
    # the expected gap is 0.5 s; 0.2 s leaves room for a busy machine
    assert after < before - 0.2, "the gate's 0.5 s now hides behind the 0.6 s of searches"


def test_a_turn_that_fails_before_the_prompt_counts_its_early_gate_and_leaks_nothing(
        tmp_path, monkeypatch):
    import estate.app

    client = SlowGateClient([GATE_RETRIEVE, GATE_RETRIEVE, response([text_block("Fine.")])])
    app = _app(tmp_path, monkeypatch, client, lambda args: EMPTY)

    def broken(*args, **kwargs):
        raise RuntimeError("Shared Memory fell over")
    monkeypatch.setattr(estate.app.brain, "read_first", broken)
    events: list = []
    with pytest.raises(RuntimeError):
        app.respond(RESEARCH, observer=lambda k, e: events.append((k, e)))
    assert [e.get("kind") for k, e in events if k == "llm"] == ["gate"], "counted on its own turn"
    assert app.memory._early_gate is None, "nothing left for the next turn to collect"


def test_a_gate_that_raises_early_raises_once_as_it_would_inline(tmp_path, monkeypatch):
    from estate.memory import retrieval_gate

    calls: list = []

    def boom(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("gate broke")
    memory = _memory(tmp_path, lambda **kw: pytest.fail("no model call expected"))
    monkeypatch.setattr(retrieval_gate, "decide", boom)
    memory.start_gate(QUESTION)
    with pytest.raises(RuntimeError, match="gate broke"):
        memory.gated_retrieve(QUESTION, notify=lambda k, e: None)
    assert calls == [1], "not decided a second time inline"
