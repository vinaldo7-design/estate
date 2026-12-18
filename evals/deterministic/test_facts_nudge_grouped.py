"""Waiting facts make one nudge, not one each.

On 11 December 27 facts waited for Vinay, mostly news that only third-party
text said, and each made its own nudge. facts_waiting now returns one finding
for all of them, keyed by the newest, so a new fact still nudges once.
"""

from __future__ import annotations

from datetime import UTC, datetime

from estate.db import connect
from estate.memory.semantic.store import SqliteFactStore
from estate.runtime import scheduler

NOW = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)


def _hold(tmp_path, *reasons):
    facts = SqliteFactStore(connect(tmp_path))
    for n, reason in enumerate(reasons):
        facts.hold(f"subject {n}", f"fact {n}", reason)
    return facts


def test_many_facts_make_one_nudge(tmp_path):
    facts = _hold(tmp_path, "third_party", "third_party", "contradicts")
    [finding] = scheduler.facts_waiting(tmp_path, NOW)
    newest = max(f["id"] for f in facts.pending())
    assert finding.key == f"facts:{newest}"
    assert finding.text.startswith("3 facts wait for you on the Memory page")
    assert "2 only third-party text said" in finding.text
    assert "1 contradicts a fact you confirmed" in finding.text
    assert "The newest is about subject 2." in finding.text


def test_a_new_fact_changes_the_key(tmp_path):
    _hold(tmp_path, "third_party", "third_party")
    [before] = scheduler.facts_waiting(tmp_path, NOW)
    SqliteFactStore(connect(tmp_path)).hold("later", "fact", "third_party")
    [after] = scheduler.facts_waiting(tmp_path, NOW)
    assert before.key != after.key


def test_one_fact_keeps_its_own_nudge(tmp_path):
    facts = _hold(tmp_path, "third_party")
    [finding] = scheduler.facts_waiting(tmp_path, NOW)
    assert finding.key == f"fact:{facts.pending()[0]['id']}"
    assert "only third-party text said it" in finding.text


def test_no_facts_no_nudge(tmp_path):
    assert scheduler.facts_waiting(tmp_path, NOW) == []
