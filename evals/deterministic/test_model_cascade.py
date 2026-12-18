"""The model cascade (Mr Nair, 2026-12-11): a worker's ledger row keeps its
cache reads, so a slice's true cost shows."""
import json

from estate.runtime import pool


def test_a_worker_row_keeps_its_cache_reads(tmp_path):
    pool._usage_row(tmp_path, "claude-plan", "claude-sonnet-5-5", "api", {"in": 900, "out": 20, "cached": 700})
    pool._usage_row(tmp_path, "claude-plan", "claude-sonnet-5-5", "web", {"in": 50, "out": 5})
    a, b = (json.loads(x) for x in (tmp_path / "usage.jsonl").read_text().splitlines())
    assert a["cached"] == 700 and a["subagent"] == "writer:api"
    assert "cached" not in b
