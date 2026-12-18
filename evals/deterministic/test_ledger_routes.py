"""DETERMINISTIC EVAL -- the dashboard v2 routes, over real HTTP.

Each view's data comes from one read-only GET. The two POST routes are the
skill-miss flag and ablation, and ablation without `confirm` only estimates.
The turn behind these is the scripted tool turn: three tool calls, a trim, a
forced final answer and one consolidation.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from estate.ops import ablation, dashboard, manifest
from evals.helpers import serve
from evals.manifest_turn import LONG_RESULT, TOOL_MESSAGE, memory_turn, tool_turn


@pytest.fixture
def site(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("ESTATE_HOME", str(home))
    monkeypatch.setenv("ESTATE_CONSOLIDATE_EVERY", "3")
    turn = tool_turn(home)
    httpd = serve(dashboard.Handler)
    yield SimpleNamespace(base=f"http://127.0.0.1:{httpd.server_address[1]}", turn=turn)
    httpd.shutdown()
    httpd.server_close()


def _get(site, target: str) -> dict:
    with urllib.request.urlopen(site.base + target, timeout=10) as reply:
        return json.loads(reply.read())


def _post(site, target: str, payload: dict) -> dict:
    request = urllib.request.Request(site.base + target, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def test_turns_lists_the_turn_with_its_exit_and_gate(site):
    out = _get(site, "/api/turns")
    (row,) = out["turns"]
    assert row["turn_id"] == site.turn.turn_id and row["user_message"] == TOOL_MESSAGE
    assert row["exit"]["reason"] == "max_iterations_final_answer"
    assert row["gate"] == "skip" and row["skills"] == []
    assert row["calls"] == 6 and row["loop_calls"] == 4 and row["tokens_in"] == 6000
    assert row["peak_total"] == 1000 and sum(row["peak"].values()) == 1000


def test_turn_context_holds_every_call_in_order(site):
    out = _get(site, f"/api/turn-context?turn={site.turn.turn_id}")
    assert out["found"] is True and out["recorded"] is True
    assert [c["kind"] for c in out["calls"]] == ["gate", "loop", "loop", "loop", "final",
                                                 "consolidation"]
    assert [c["call_index"] for c in out["calls"]] == [1, 2, 3, 4, 5, 6]
    assert out["exit"]["reason"] == "max_iterations_final_answer"
    assert out["gate"]["decision"] == "skip" and out["gate"]["reason"] == "small talk"
    assert out["skill_match"]["threshold"] == 2
    assert out["consolidation"]["new_facts"] == 1
    for call in out["calls"]:
        assert sum(b["tokens"] for b in call["blocks"]) == call["input_total"] == 1000
        assert {b["type"] for b in call["blocks"]} <= set(manifest.BLOCK_TYPES)
        assert all(b["rule"] != "unattributed" for b in call["blocks"])
        assert call["usd"] >= 0


def test_the_diff_between_calls_names_what_was_appended_and_trimmed(site):
    calls = _get(site, f"/api/turn-context?turn={site.turn.turn_id}")["calls"]
    gate, first, second, third, final, summary = calls
    assert gate["diff"] is None and first["diff"] is None and summary["diff"] is None

    diff = second["diff"]
    assert (diff["from_call"], diff["to_call"]) == (2, 3)
    assert diff["before_total"] == 1000 and diff["after_total"] == 1000
    assert [(r["type"], r["rule"]) for r in diff["appended"]] == [
        ("tool_use", "loop.assistant"), ("tool_result", "loop.tool_result")]
    assert diff["trimmed"] == [] and diff["dropped"] == []
    states = [b.get("state") for b in second["blocks"]]
    assert states.count("appended") == 2 and set(states) == {"stable", "appended"}

    (cut,) = third["diff"]["trimmed"]
    assert cut["rule"] == "trim.shrink_seen" and cut["type"] == "tool_result"
    assert cut["tool"] == "big"
    assert cut["before_chars"] == len(LONG_RESULT) > cut["after_chars"]
    assert third["diff"]["trimmed_saved_tokens"] == cut["before_tokens"] - cut["tokens"]
    assert third["blocks"][cut["index"]]["state"] == "trimmed"
    assert third["blocks"][cut["index"]]["rule_detail"]["original_block_id"] == \
        cut["before_block_id"]

    # the forced final answer adds the limit note to the system prompt
    assert "loop.limit_note" in {r["rule"] for r in final["diff"]["appended"]}
    assert final["diff"]["dropped"] == []
    assert second["stable_prefix_tokens"] > 0


def test_an_unknown_turn_is_not_found(site):
    out = _get(site, "/api/turn-context?turn=t_nope")
    assert out == {"turn_id": "t_nope", "found": False}


def test_blob_returns_one_block_body_and_nothing_else(site):
    call = site.turn.loop[2]
    soul = next(b for b in call["blocks"] if b["type"] == "soul")
    out = _get(site, f"/api/blob?id={soul['block_id']}")
    assert out["found"] is True and out["chars"] == len(out["text"]) == soul["chars"]
    assert out["text"] in site.turn.client.calls[1]["system"]
    for bad in ("..%2F..%2Fusage.jsonl", "nope", "", "0" * 24):
        assert _get(site, f"/api/blob?id={bad}")["found"] is False


def test_memory_ledger_shows_the_counter_and_the_batch(site):
    out = _get(site, "/api/memory-ledger")
    assert out["pending"] == {"exchanges": 0, "rows": 0, "every": 3, "left": 3, "turns": []}
    (batch,) = out["consolidations"]
    assert batch["new_facts"] == 1 and batch["episode"] == "Talked about food."
    assert [s["turn_id"] for s in batch["sources"]] == [site.turn.turn_id]
    assert [p["verdict"] for p in batch["proposed"]] == ["kept"]


def test_gate_audit_counts_the_no_turn(site):
    out = _get(site, "/api/gate-audit?window=all")
    assert out["window"] == "all"
    assert out["summary"]["turns"] == 1 and out["summary"]["no"] == 1
    assert out["summary"]["no_with_shadow"] == 1 and out["summary"]["yes"] == 0
    (row,) = out["turns"]
    assert row["gate"]["injected"] is False and row["gate"]["recorded"] is True
    assert _get(site, "/api/gate-audit?window=nonsense")["window"] == "all"


def test_cost_blocks_adds_up_to_the_input_total(site):
    out = _get(site, "/api/cost-blocks")
    assert out["total"]["calls"] == 6 and out["total"]["input_tokens"] == 6000
    assert out["total"]["output_tokens"] == 120 and out["total"]["turns"] == 1
    assert sum(row["tokens"] for row in out["by_type"]) == 6000
    assert sum(row["tokens"] for row in out["by_rule"]) == 6000
    # a rule lists every block type it inserted, not only the first one
    assert all(row["type"] in row["types"] for row in out["by_rule"])
    assert sum(row["tokens"] for row in out["by_kind"]) == 6000
    assert abs(sum(row["share"] for row in out["by_type"]) - 1) < 0.01
    assert abs(sum(r["usd"] for r in out["by_type"]) - out["total"]["usd_in"]) < 1e-4
    assert {row["kind"] for row in out["by_kind"]} == {"gate", "loop", "final", "consolidation"}
    loop = out["loop"]
    assert loop["calls"] == 4 and loop["input_tokens"] == 4000
    assert 0 < loop["stable_prefix_share"] < 1
    # nothing in estate/ sends cache_control, so the API reports no cache reads
    assert loop["cache_hit_rate"] == 0 and loop["caching_on"] is False
    assert out["residual_calls"] == 6 and out["residual_median"] is not None
    assert out["block_types"] == list(manifest.BLOCK_TYPES)


def test_a_skill_miss_is_set_listed_and_cleared(site):
    assert _get(site, "/api/skill-misses")["misses"] == []
    skill = _get(site, f"/api/turn-context?turn={site.turn.turn_id}")["skill_match"]["skills"][0]
    flag = {"turn_id": site.turn.turn_id, "skill": skill["name"], "flagged": True}
    assert _post(site, "/api/skill-miss", flag)["flagged"] is True
    (row,) = _get(site, "/api/skill-misses")["misses"]
    assert row["skill"] == skill["name"] and row["message"] == TOOL_MESSAGE
    assert _get(site, f"/api/turn-context?turn={site.turn.turn_id}")["misses"] == [skill["name"]]
    assert _post(site, "/api/skill-miss", {**flag, "flagged": False})["flagged"] is False
    assert _get(site, "/api/skill-misses")["misses"] == []
    assert "error" in _post(site, "/api/skill-miss", {**flag, "skill": "no-such-skill"})


def test_ablation_over_http_estimates_without_calling_a_model(site, monkeypatch):
    def no_client(settings):
        raise AssertionError("an estimate must not build a client")

    monkeypatch.setattr(ablation, "get_client", no_client)
    call = site.turn.loop[0]
    index = next(i for i, b in enumerate(call["blocks"]) if b["type"] == "soul")
    out = _post(site, "/api/ablation", {"turn_id": site.turn.turn_id,
                                        "call_index": call["call_index"], "block": index})
    assert out["ran"] is False and out["removable"] is True
    assert out["estimate"]["removed_tokens"] == call["blocks"][index]["tokens"]
    assert len(site.turn.client.calls) == 6


def test_the_get_routes_never_write(site):
    home = site.turn.home
    before = {p: p.stat().st_mtime_ns for p in home.rglob("*") if p.is_file()
              and "-wal" not in p.name and "-shm" not in p.name}
    for target in ("/api/turns", f"/api/turn-context?turn={site.turn.turn_id}",
                   "/api/memory-ledger", "/api/gate-audit", "/api/cost-blocks",
                   "/api/skill-misses"):
        _get(site, target)
    after = {p: p.stat().st_mtime_ns for p in home.rglob("*") if p.is_file()
             and "-wal" not in p.name and "-shm" not in p.name}
    assert after == before


def test_a_yes_turn_shows_what_was_injected(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("ESTATE_HOME", str(home))
    turn = memory_turn(home)
    out = dashboard.ledger_data("turn-context", {"turn": [turn.turn_id]})
    assert out["gate"]["decision"] == "retrieve" and out["gate"]["injected"] is True
    assert out["gate"]["facts"] == ["[pets] Vinay adopted Stripe the zebra in 2021"]
    assert out["exit"]["reason"] == "no_tool_call"
    loaded = [s["name"] for s in out["skill_match"]["skills"] if s["loaded"]]
    assert loaded == ["zebra-care"]
