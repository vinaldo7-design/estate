"""DETERMINISTIC EVAL: the Observability page's By config table (decision 0013).

One row per config hash: how many turns ran on it, the model, the median
latency, the median tokens and how many turns failed. Turns traced before the
hash existed share one row whose hash is None.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.ops import observability as obs


def _turn(tid, hour, config, ms, tokens, output="Nothing on."):
    start = f"2026-12-08T{hour:02d}:00:00+00:00"
    end = f"2026-12-08T{hour:02d}:00:{ms // 1000:02d}+00:00"
    head = {"type": "turn_start", "turn_id": tid, "ts": start, "user_message": "x"}
    if config:
        head.update(config_hash=config, model="claude-sonnet-5")
    return [head,
            {"type": "llm", "kind": "loop", "usage": {"in": tokens, "out": 0}, "stop_reason": "tool_use", "ts": start},
            {"type": "tool", "tool": "list_events", "args": {}, "output": output, "ts": start},
            {"type": "turn_end", "turn_id": tid, "ts": end, "reply": "ok"}]


def _home(tmp_path):
    lines = (_turn("t_1", 1, None, 9000, 50)
             + _turn("t_2", 2, "aaaaaaaaaaaa", 2000, 100)
             + _turn("t_3", 3, "aaaaaaaaaaaa", 4000, 300, output="search failed: timeout")
             + _turn("t_4", 4, "aaaaaaaaaaaa", 6000, 200)
             + _turn("t_5", 5, "bbbbbbbbbbbb", 1000, 10, output="Refused by the loop guard: 'list_events'"))
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return tmp_path


def test_one_row_per_config_with_medians_and_failures(tmp_path):
    rows = obs.payload(_home(tmp_path))["by_config"]
    assert [r["config_hash"] for r in rows] == ["bbbbbbbbbbbb", "aaaaaaaaaaaa", None]
    b, a, old = rows
    assert (a["turns"], a["median_latency_ms"], a["median_tokens"], a["failures"]) == (3, 4000, 200, 1)
    assert a["model"] == "claude-sonnet-5"
    assert (b["turns"], b["failures"]) == (1, 1)      # a loop-guard refusal is a failure
    assert (old["turns"], old["failures"], old["model"]) == (1, 0, None)


def test_the_page_draws_the_table():
    js = (Path(obs.__file__).parent / "static" / "js" / "observe.js").read_text(encoding="utf-8")
    assert "obsByConfig(d)" in js and "by_config" in js
