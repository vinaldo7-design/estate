"""DETERMINISTIC EVAL: a tool result over 6000 characters is saved to a file,
the model reads its first 1500, and read_result pages through the rest
(decision 0010)."""

from __future__ import annotations

import json

from estate.tools import results
from estate.tools.registry import Tool, ToolRegistry

BIG = "".join(f"{i:05d}," for i in range(2000))   # 12,000 characters


def _spill(home, text=BIG):
    reg = ToolRegistry()
    reg.register(Tool("fetch", "", {"type": "object"}, lambda **a: text))
    reg.register(results.make_tool(home))
    return results.Spill(reg, home, "turn/../7")


def test_a_big_result_is_saved_and_cut_to_its_head(tmp_path):
    spill = _spill(tmp_path)
    out = spill.execute("fetch", {})
    assert out.startswith(BIG[:results.HEAD]) and BIG[results.HEAD:results.HEAD + 20] not in out
    assert "12000 characters" in out
    saved = list((tmp_path / "results").iterdir())
    assert len(saved) == 1 and saved[0].read_text() == BIG
    assert "/" not in saved[0].stem.removesuffix(".txt")   # the turn id cannot leave the folder
    assert f"id=\"{saved[0].stem}\"" in out


def test_read_result_pages_through_the_rest(tmp_path):
    spill = _spill(tmp_path)
    spill.execute("fetch", {})
    result_id = next((tmp_path / "results").iterdir()).stem
    page = spill.execute("read_result", {"id": result_id, "offset": 1500, "limit": 100})
    assert page.endswith(BIG[1500:1600]) and "1500 to 1600 of 12000" in page
    last = spill.execute("read_result", {"id": result_id, "offset": 11990})
    assert last.endswith(BIG[11990:]) and "That is the end" in last
    whole = spill.execute("read_result", {"id": result_id, "limit": 99999})
    assert len(whole.split("\n", 1)[1]) == results.PAGE   # capped, and never spilled again


def test_a_big_json_result_stays_json_and_keeps_its_cost(tmp_path):
    """The receipt reads a treg call's cost from its output, so a spilled
    JSON object keeps its short top-level values."""
    from estate.ops import receipt

    big = json.dumps({"status": 200, "endpoint_id": "tomba.email.find", "cost_usd": 0.01,
                      "body": {"rows": ["x" * 50] * 300}})
    out = json.loads(_spill(tmp_path, big).execute("fetch", {}))
    assert (out["status"], out["endpoint_id"], out["cost_usd"]) == (200, "tomba.email.find", 0.01)
    assert "body" not in out and out["saved_result"]["characters"] == len(big)
    assert out["saved_result"]["head"] == big[:results.HEAD]
    assert receipt.tool_cost({"tool": "treg_catalog_call_read", "args": {},
                              "output": json.dumps(out)}) == (0.01, "tomba")


def test_a_kept_tool_stays_whole(tmp_path):
    reg = ToolRegistry()
    reg.register(Tool("memory_get", "", {"type": "object"}, lambda **a: BIG))
    assert results.Spill(reg, tmp_path, "t", keep=("memory_get", "")).execute("memory_get", {}) == BIG


def test_a_small_result_passes_through(tmp_path):
    assert _spill(tmp_path, "short").execute("fetch", {}) == "short"
    assert not (tmp_path / "results").exists()


def test_read_result_refuses_a_path(tmp_path):
    out = results.read(tmp_path, "../../etc/passwd")
    assert out.startswith("Error") and "root" not in out
    assert results.read(tmp_path, "nope-3").startswith("Error: no saved result")


def test_every_turn_registers_read_result(tmp_path):
    from evals.helpers import ScriptedClient, make_alfred

    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    assert app.tools.get(results.NAME) is not None
