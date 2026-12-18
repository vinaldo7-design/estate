"""DETERMINISTIC EVAL: search_memory, so a wrong gate skip can be recovered (decision 0019).

The gate decides from the message alone, before the model sees it. When it
says skip and the model then finds it needs memory, the model had only
manage_memory's search, which reads facts and not episodes. search_memory
reads both, takes the same time words as the gate, and is a read: it never
waits for the owner's approval.
"""

from __future__ import annotations

from datetime import date

from estate.config import Settings
from estate.db import connect
from estate.memory import Memory
from estate.memory import retrieval_gate as rg
from estate.runtime import approvals
from estate.tools import build_registry, memory_admin


def _memory(tmp_path) -> Memory:
    settings = Settings(home=tmp_path)
    settings.ensure_home()
    memory = Memory(connect(tmp_path), settings, client=None)
    memory.facts.add("raj", "Raj's number is 07700 900123")
    memory.episodes.add("Dinner with Priya, talked about Lisbon", "2026-12-02")
    memory.episodes.add("Lunch with Priya at the office", "2026-10-01")
    return memory


def test_it_is_registered_and_is_a_read(tmp_path):
    memory = _memory(tmp_path)
    names = [s["name"] for s in build_registry(memory.conn, memory.settings, memory=memory).schemas()]
    assert "search_memory" in names
    assert not approvals.is_write("search_memory", {"query": "Raj"})


def test_it_reads_facts_and_episodes(tmp_path):
    out = memory_admin.make_search_memory_tool(_memory(tmp_path)).fn(query="Raj number")
    assert "07700 900123" in out
    out = memory_admin.make_search_memory_tool(_memory(tmp_path / "b")).fn(query="Priya")
    assert "Lisbon" in out and "office" in out


def test_time_words_keep_the_episodes_to_their_dates(tmp_path, monkeypatch):
    monkeypatch.setattr(rg, "_today", lambda: date(2026, 12, 8))
    tool = memory_admin.make_search_memory_tool(_memory(tmp_path))
    out = tool.fn(query="Priya", when="last week")
    assert "Lisbon" in out and "office" not in out
    assert "2026-11-30 to 2026-12-07" in out


def test_nothing_found_says_so(tmp_path):
    out = memory_admin.make_search_memory_tool(_memory(tmp_path)).fn(query="zebra")
    assert out.startswith("Nothing in memory matches")
