"""DETERMINISTIC EVAL: each turn_start records a config hash and the model (decision 0013).

The hash covers the soul file, the tool schemas, every installed skill and the
model, and nothing that changes from turn to turn (the clock, the memory the
gate found). So two turns on the same config share a hash, and a change to
any of the four gives a new one: the Observability page groups turns by it.
"""

from __future__ import annotations

import json

from estate.ops import observability as obs
from evals.helpers import ScriptedClient, make_alfred, response, text_block

NO = '{"retrieve": false, "query": "", "reason": "small talk"}'


def _starts(home):
    out = []
    for path in sorted((home / "traces").glob("*.jsonl")):
        out += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [e for e in out if e["type"] == "turn_start"]


def _script(n):
    return ScriptedClient([r for _ in range(n) for r in (response([text_block(NO)]),
                                                          response([text_block("Hello.")]))])


def test_the_same_config_gives_the_same_hash_and_a_new_soul_a_new_one(tmp_path):
    home = tmp_path / "home"
    app = make_alfred(home, client=_script(3))
    app.respond("Hi")
    app.respond("Hello again")
    (home / "SOUL.md").write_text("You are a terse assistant.", encoding="utf-8")
    app.respond("Hi once more")
    first, second, third = _starts(home)
    assert len(first["config_hash"]) == 12
    assert first["config_hash"] == second["config_hash"] != third["config_hash"]
    assert first["model"] == app.settings.model


def test_the_hash_reads_soul_tools_skills_and_model():
    base = {"soul": "s", "schemas": [{"name": "a"}], "skills": [("k", "body")], "model": "m"}
    same = obs.config_hash(**base)
    assert same == obs.config_hash(**base)
    for key, value in (("soul", "t"), ("schemas", [{"name": "b"}]),
                       ("skills", [("k", "other")]), ("model", "n")):
        assert obs.config_hash(**{**base, key: value}) != same, key
