"""DETERMINISTIC EVAL: the slow-turn explainer (decision 0013).

GET /api/turns/<id>/time splits one turn's latency into gate, model, tools,
subagents and waiting (whatever is left: the harness, consolidation, the
receipt). The parts add up to the turn's latency.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime, timedelta

from estate.ops import observability as obs
from evals.helpers import serve

T0 = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)


def _at(ms):
    return (T0 + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds")


def _home(tmp_path):
    lines = [
        {"type": "turn_start", "turn_id": "t_aa", "ts": _at(0), "user_message": "plan my week"},
        {"type": "llm", "kind": "gate", "usage": {"in": 10, "out": 5}, "ts": _at(100)},
        {"type": "gate", "decision": "skip", "reason": "x", "ts": _at(110)},
        {"type": "llm", "kind": "loop", "usage": {"in": 10, "out": 5}, "stop_reason": "tool_use", "ts": _at(1110)},
        {"type": "tool", "tool": "list_events", "args": {}, "output": "Nothing on.", "v": 2,
         "duration_ms": 200, "ts": _at(1310)},
        {"type": "tool", "tool": "delegate_task", "args": {}, "output": "done", "v": 2,
         "duration_ms": 500, "ts": _at(1810)},
        {"type": "llm", "kind": "loop", "usage": {"in": 10, "out": 5}, "stop_reason": "end_turn", "ts": _at(2810)},
        {"type": "turn_end", "turn_id": "t_aa", "ts": _at(3000), "reply": "Done."},
    ]
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return tmp_path


def test_a_turn_splits_into_gate_model_tools_subagents_and_waiting(tmp_path):
    out = obs.turn_time(_home(tmp_path), "t_aa")
    assert out["found"] is True and out["total_ms"] == 3000
    assert out["parts"] == {"gate": 110, "model": 2000, "tools": 200, "subagents": 500, "waiting": 190}
    assert sum(out["parts"].values()) == out["total_ms"]


def test_an_unknown_turn_is_not_found(tmp_path):
    assert obs.turn_time(_home(tmp_path), "t_bb") == {"turn_id": "t_bb", "found": False}


def test_the_dashboard_serves_it(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(_home(tmp_path)))
    httpd = serve(dashboard.Handler)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/turns/t_aa/time"
        with urllib.request.urlopen(url, timeout=10) as answer:
            assert json.loads(answer.read())["parts"]["subagents"] == 500
    finally:
        httpd.shutdown()
        httpd.server_close()
