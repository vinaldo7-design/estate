"""DETERMINISTIC EVAL: the gate and memory retrieval are trace events (decision 0013).

A bad answer is often a missed or a wrong memory. So the trace records the
gate's decision with its query, one `memory_query` per store with the ids of
what it found, and one `memory_injected` with what entered the prompt, on
every turn, whether or not the context manifest is on. A hit id is a short
hash of the memory's text, so the same memory has the same id in every turn
and the new events copy no memory text.
"""

from __future__ import annotations

import json

from estate.ops import observability as obs
from evals.helpers import ScriptedClient, make_alfred, response, text_block

YES = '{"retrieve": true, "query": "swim", "reason": "asks about a habit"}'
NO = '{"retrieve": false, "query": "", "reason": "small talk"}'


def _events(home):
    path = next((home / "traces").glob("*.jsonl"))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_retrieving_turn_records_queries_hit_ids_and_what_was_injected(tmp_path):
    home = tmp_path / "home"
    app = make_alfred(home, client=ScriptedClient([response([text_block(YES)]),
                                                   response([text_block("Saturdays at 8.")])]),
                      context_manifest=False)
    app.memory.facts.add("swim", "The owner swims on Saturdays at 8")
    app.respond("When do I swim?")
    events = _events(home)
    turn_id = events[0]["turn_id"]

    gate = next(e for e in events if e["type"] == "gate")
    assert (gate["decision"], gate["query"], gate["turn_id"]) == ("retrieve", "swim", turn_id)

    queries = {e["store"]: e for e in events if e["type"] == "memory_query"}
    assert set(queries) == {"facts", "episodes"}
    facts = queries["facts"]
    assert facts["query"] == "swim" and facts["hits"] == 1 and facts["turn_id"] == turn_id
    assert facts["hit_ids"] == [obs.hit_id(app.memory.facts.search("swim")[0])]

    (injected,) = [e for e in events if e["type"] == "memory_injected"]
    assert facts["hit_ids"][0] in injected["hit_ids"]
    assert injected["facts"] == 1 and injected["chars"] > 0
    # ids, never the memory's text
    assert "Saturdays" not in json.dumps([facts, injected])


def test_a_skipped_turn_says_nothing_entered_the_prompt(tmp_path):
    home = tmp_path / "home"
    app = make_alfred(home, client=ScriptedClient([response([text_block(NO)]),
                                                   response([text_block("Hello.")])]),
                      context_manifest=False)
    app.respond("Hi there")
    events = _events(home)
    assert next(e for e in events if e["type"] == "gate")["decision"] == "skip"
    assert not [e for e in events if e["type"] == "memory_query"]
    (injected,) = [e for e in events if e["type"] == "memory_injected"]
    assert (injected["hit_ids"], injected["chars"]) == ([], 0)


def test_a_hit_id_is_stable_and_short():
    assert obs.hit_id("a fact") == obs.hit_id("a fact") != obs.hit_id("another fact")
    assert len(obs.hit_id("a fact")) == 10
