"""DETERMINISTIC EVAL: the Graph page's self map links journal entries to decisions and files (decision 0014).

Each journal entry is a node in its own column, joined by a `records` edge to
every decision and file in its `relates_to`. Only the newest JOURNAL_SHOWN
are drawn; the rest are counted.
"""

from __future__ import annotations

import json

from estate.ops import self_view

OWNER = ("Morgan",)


def _repo(tmp_path, entries: int = 1):
    repo = tmp_path / "repo"
    (repo / "docs" / "decisions").mkdir(parents=True)
    (repo / "docs" / "journal").mkdir()
    (repo / "estate").mkdir()
    (repo / "estate" / "gate.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "docs" / "decisions" / "0014-gate.md").write_text(
        "# 0014: The gate\n\n## Chosen\n\n`estate/gate.py`\n\n## Why\n\nx\n\n## Second choice\n\ny\n",
        encoding="utf-8")
    for n in range(entries):
        (repo / "docs" / "journal" / f"2026-12-{n + 1:02d}-e.json").write_text(json.dumps(
            {"asked": "The owner asked.", "changed": "Built the gate.", "outcome": "Committed.",
             "relates_to": ["estate/gate.py", "docs/decisions/0014-gate.md"]}), encoding="utf-8")
    return repo


def test_a_journal_entry_links_to_its_decision_and_its_file(tmp_path):
    g = self_view.graph(tmp_path / "home", repo=_repo(tmp_path), owner=OWNER)
    journal = [n for n in g["nodes"] if n["kind"] == "journal"]
    assert [n["label"] for n in journal] == ["2026-12-01-e"] and journal[0]["column"] == 0
    assert g["columns"][0]["label"] == "Journal"
    records = {(e["src"], e["dst"]) for e in g["edges"] if e["kind"] == "records"}
    assert records == {("journal:2026-12-01-e", "decision:0014"),
                       ("journal:2026-12-01-e", "file:estate/gate.py")}
    # The decision still cites the same file: entry, decision and file form one triangle.
    assert {"src": "decision:0014", "dst": "file:estate/gate.py", "kind": "cites"} in g["edges"]
    assert g["journal_not_drawn"] == 0


def test_only_the_newest_entries_are_drawn(tmp_path, monkeypatch):
    monkeypatch.setattr(self_view, "JOURNAL_SHOWN", 2)
    g = self_view.graph(tmp_path / "home", repo=_repo(tmp_path, entries=3), owner=OWNER)
    assert len([n for n in g["nodes"] if n["kind"] == "journal"]) == 2
    assert g["journal_not_drawn"] == 1
