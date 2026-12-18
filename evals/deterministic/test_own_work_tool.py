"""DETERMINISTIC EVAL: Alfred can say what he built (decision 0027).

The owner asked in chat "hey Alfred what have you built last night?" and
was told there was no record: the gate and search_memory read the owner's
facts and episodes only, and a workshop turn writes no episode. The build
journal and the decision records are Alfred's record of his own work.
own_work reads them, and only them. Pinned here:

  1. it is registered on every turn and is a read
  2. "last night" keeps it to yesterday and today; entries come grouped by
     date, newest first, journal entries and decision titles together
  3. nothing from the owner's facts or episodes comes back, though the same
     home holds them (decision 0001: the two memories stay apart)
  4. it pages under the character budget with offset (decision 0015), and
     key= returns one entry whole
  5. search_memory's empty answer points at it
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from estate.config import Settings
from estate.db import connect
from estate.memory import Memory
from estate.memory import retrieval_gate as rg
from estate.runtime import approvals, selfmem
from estate.tools import build_registry, memory_admin, own_work
from estate.tools.paging import BUDGET

QUESTION = "hey Alfred what have you built last night?"


def _entry(folder, key, day, asked, changed="Changed one file.", outcome="Committed."):
    (folder / f"{key}.json").write_text(json.dumps(
        {"date": day, "asked": asked, "changed": changed, "outcome": outcome,
         "commit": "abc1234"}), encoding="utf-8")


def _decision(folder, name, title, day):
    (folder / name).write_text(f"# {title}\n\n**Date:** {day} · **Status:** accepted\n\n"
                               "## Chosen\n\nx\n\n## Why\n\ny\n\n## Second choice\n\nz\n",
                               encoding="utf-8")


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(rg, "_today", lambda: date(2026, 12, 8))
    home, journal, decisions = tmp_path / "home", tmp_path / "journal", tmp_path / "decisions"
    for folder in (home, journal, decisions):
        folder.mkdir()
    _entry(journal, "2026-12-08-sonar-font-swap", "2026-12-08", "The owner asked for new fonts.")
    _entry(journal, "2026-12-07-phone-door", "2026-12-07", "The owner asked for a phone door.")
    _entry(journal, "2026-11-20-old-work", "2026-11-20", "The owner asked for an old thing.")
    _decision(decisions, "0026-api-equivalent-estimate.md", "0026: API-equivalent estimate", "2026-12-08")
    _decision(decisions, "0009-phone-door.md", "0009: The phone door", "2026-11-02")
    settings = Settings(home=home)
    settings.ensure_home()
    memory = Memory(connect(home), settings, client=None)
    memory.facts.add("raj", "Raj's number is 07700 900123")
    memory.episodes.add("Dinner with Priya, talked about Lisbon", "2026-12-07")
    tool = own_work.make_tool(home, journal_dir=journal, decisions_dir=decisions,
                              reports_dir=tmp_path / "reports")   # none until a test writes one
    return memory, tool


def test_it_is_registered_and_is_a_read(tmp_path):
    settings = Settings(home=tmp_path)
    settings.ensure_home()
    memory = Memory(connect(tmp_path), settings, client=None)
    names = [s["name"] for s in build_registry(memory.conn, settings, memory=memory).schemas()]
    assert "own_work" in names
    assert not approvals.is_write("own_work", {"when": "last night"})


def test_last_night_returns_those_entries_grouped_by_date_and_no_facts(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    out = tool.fn(when=QUESTION)
    assert "2026-12-07 to 2026-12-08" in out
    assert "new fonts" in out and "phone door" in out and "API-equivalent estimate" in out
    assert "old thing" not in out and "0009" not in out
    # grouped by date, newest first: each date heads its own group once
    assert out.count("\n2026-12-08\n") == 1 and out.count("\n2026-12-07\n") == 1
    assert out.index("\n2026-12-08\n") < out.index("new fonts") < out.index("\n2026-12-07\n") \
        < out.index("phone door")
    for personal in ("07700", "Raj", "Priya", "Lisbon"):
        assert personal not in out


def test_without_time_words_it_gives_the_latest(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    out = tool.fn()
    assert "new fonts" in out and "old thing" in out and "The phone door" in out
    assert tool.fn(query="fonts").count("- journal") == 1


def test_it_pages_under_the_budget_and_key_reads_one_whole(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    journal = tmp_path / "journal"
    for i in range(12):
        _entry(journal, f"2026-12-08-big-{i:02d}", "2026-12-08", f"Task {i:02d}. " + "word " * 120,
               changed="A long change. " * 40)
    tool = own_work.make_tool(tmp_path / "home2", journal_dir=journal, decisions_dir=tmp_path / "decisions",
                              reports_dir=tmp_path / "reports")   # no report: a report's overview page is larger
    first = tool.fn(when="today")
    assert len(first) <= BUDGET + 200
    assert "call it again with offset=" in first
    offset = int(first.rsplit("offset=", 1)[1].split(".")[0])
    second = tool.fn(when="today", offset=offset)
    assert second != first and "2026-12-08" in second
    whole = tool.fn(key="2026-12-08-big-03")
    assert "Task 03." in whole and whole.count("A long change.") >= 10


def test_it_reads_self_db_read_only_and_never_the_owners_facts(tmp_path, monkeypatch):
    """Unmerged workshop work reaches self.db through make eval, so it is read
    there; and the tool never builds SelfMemory, whose privacy check reads facts."""
    _, tool = _setup(tmp_path, monkeypatch)
    home = tmp_path / "home"
    selfmem.SelfMemory(home, journal_dir=None, owner=()).add_journal(
        key="2026-12-08-only-in-db", asked="The owner asked for a db-only thing.",
        changed="x", outcome="y", happened_on="2026-12-08")
    before = (home / "self" / "self.db").stat().st_mtime_ns

    def no(*a, **k):
        raise AssertionError("own_work must not open SelfMemory or read facts")
    monkeypatch.setattr(selfmem, "private_terms", no)
    monkeypatch.setattr(selfmem.SelfMemory, "__init__", no)
    out = tool.fn(when="last night")
    assert "db-only thing" in out and "new fonts" in out
    assert (home / "self" / "self.db").stat().st_mtime_ns == before
    assert "db-only thing" in tool.fn(query="last night db-only")


def test_key_reads_a_decision_whole(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    out = tool.fn(key="docs/decisions/0009-phone-door.md")
    assert "The phone door" in out and "Chosen: x" in out and "Why: y" in out


def test_nothing_found_says_so(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    assert tool.fn(when="in March").startswith("Nothing in the build record")
    assert "0009: The phone door" in tool.fn(when="last month")   # 2026-11, decisions included


def test_last_night_is_a_time_window():
    assert rg.date_window("what did you build last night?", today=date(2026, 12, 8))[:2] == \
        ("2026-12-07", "2026-12-09")


REPORT = """> A note on what changed since.

# Overnight build report

## Summary

Alfred built two features overnight.

## What's built

| # | Feature | Component | What it does | Why this design | Decision |
|---|---|---|---|---|---|
| 1 | Rules-first gate | Retrieval gate | Greetings skip the gate model call: 29 of 50 need a call | Rules cost nothing and can be named, measured before and after | 0019 |
| 2 | Bi-temporal facts | Semantic memory | A changed fact is closed and kept, never deleted | Zep's bi-temporal model: current answers, full history | 0020 |

## Before and after

| Area | Before | After |
|---|---|---|
| Gate model calls on 50 labelled messages | 50 | 29 |
| Multi-session set | 16 of 25 | 25 of 25 |
"""


def _with_report(tmp_path, monkeypatch):
    _, tool = _setup(tmp_path, monkeypatch)
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "2026-12-08-overnight-build.md").write_text(REPORT, encoding="utf-8")
    return tool


def test_a_feature_query_returns_its_report_row_with_what_why_and_decision(tmp_path, monkeypatch):
    tool = _with_report(tmp_path, monkeypatch)
    out = tool.fn(query="retrieval gate")
    assert "Rules-first gate" in out and "What it does: Greetings skip" in out
    assert "Why this design: Rules cost nothing" in out and "Decision: 0019" in out
    assert "Bi-temporal" not in out
    why = tool.fn(query="why bi-temporal")
    assert "Zep's bi-temporal model" in why and "Decision: 0020" in why
    for personal in ("07700", "Raj", "Priya", "Lisbon"):
        assert personal not in out + why


def test_a_before_and_after_query_returns_the_numbers_table_first(tmp_path, monkeypatch):
    tool = _with_report(tmp_path, monkeypatch)
    out = tool.fn(query="before and after")
    assert "Before: 50; After: 29" in out and "Before: 16 of 25; After: 25 of 25" in out
    assert out.index("Before: 50") < out.index("Before: 16 of 25")   # table order kept
    # the Rules-first row matches too, but the section named by the query leads
    first = out[out.index("- report "):].split("\n", 1)[0]
    assert first.startswith("- report docs/reports/2026-12-08-overnight-build.md#before-and-after-1:")
    assert "Rules-first gate" in out


def test_a_second_table_under_one_heading_gets_its_own_keys(tmp_path, monkeypatch):
    tool = _with_report(tmp_path, monkeypatch)
    path = tmp_path / "reports" / "2026-12-08-overnight-build.md"
    path.write_text(REPORT + "\n| Area | Before | After |\n|---|---|---|\n| Backups | 0 of 50 | 50 of 50 |\n",
                    encoding="utf-8")
    assert "Before: 0 of 50" in tool.fn(key="docs/reports/2026-12-08-overnight-build.md#before-and-after-3")


def test_a_report_row_reads_whole_by_key_and_last_night_includes_reports(tmp_path, monkeypatch):
    tool = _with_report(tmp_path, monkeypatch)
    whole = tool.fn(key="docs/reports/2026-12-08-overnight-build.md#whats-built-2")
    assert "Feature: Bi-temporal facts" in whole and "Decision: 0020" in whole
    assert "- report docs/reports/" in tool.fn(when="last night", limit=20)


def test_the_shipped_overnight_report_answers_why(tmp_path):
    tool = own_work.make_tool(tmp_path, journal_dir=None, decisions_dir=tmp_path)
    out = tool.fn(query="why bi-temporal")
    assert "Bi-temporal facts" in out and "0020" in out


# ---- follow-up: the report comes first (decision 0027, item 4) --------------

NIGHT = """> Snapshot as read in the morning. Since then: PR 4 was merged into main.

# Overnight build report

## Summary

Alfred built five features overnight in three components. Nothing has been merged to main.

## What's built

| # | Feature | Component | What it does | Why this design | Decision |
|---|---|---|---|---|---|
| 1 | Reflector | Self | Proposes lessons after a workshop turn | Rules, not a model call | 0004 |
| 2 | Rules-first gate | Retrieval gate | Greetings skip the gate model call: 29 of 50 labelled messages now need a call, down from 50 | Adaptive retrieval: rules cost nothing | 0019 |
| 3 | Gate cache | Retrieval gate | The same message within an hour reuses its decision: 2 calls became 1 | Cheap win on repeated asks | 0019 |
| 4 | Time words | Retrieval gate | "Last week" filters episodes by date | Similarity search fails on time | 0019 |
| 5 | Bi-temporal facts | Semantic memory | A changed fact is closed and kept | Current answers, full history | 0020 |

## Before and after

| Area | Before | After |
|---|---|---|
| Gate model calls on 50 labelled messages | 50 | 29 |
"""


def _night(tmp_path, monkeypatch):
    """The report plus a busy journal that mentions the retrieval gate in passing."""
    _, tool = _setup(tmp_path, monkeypatch)
    journal = tmp_path / "journal"
    for i in range(12):
        _entry(journal, f"2026-12-08-turn-{i:02d}", "2026-12-08",
               f"The owner asked for task {i:02d}, near the retrieval gate. " + "word " * 40,
               outcome="Committed on alfred/scoreboard, not pushed, waiting for review.")
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "2026-12-08-overnight-build.md").write_text(NIGHT, encoding="utf-8")
    return tool


def test_last_night_leads_with_the_summary_the_note_and_every_component(tmp_path, monkeypatch):
    tool = _night(tmp_path, monkeypatch)
    out = tool.fn(when="last night")
    first_journal = out.index("- journal ")
    assert out.index("Summary: Alfred built five features") < first_journal
    assert out.index("PR 4 was merged into main") < first_journal     # the newer note, up front
    for name in ("Self", "Retrieval gate", "Semantic memory", "Reflector", "Rules-first gate",
                 "Gate cache", "Time words", "Bi-temporal facts"):
        assert name in out[:first_journal]
    assert "call it again with offset=" in out                         # the journal still pages
    whole = tool.fn(key="docs/reports/2026-12-08-overnight-build.md#features")   # its listed key opens
    assert "Retrieval gate (3): Rules-first gate, Gate cache, Time words" in whole


def test_retrieval_gate_returns_the_report_rows_with_numbers_on_page_one(tmp_path, monkeypatch):
    out = _night(tmp_path, monkeypatch).fn(query="retrieval gate")
    page_one = out.split("\n[Items", 1)[0]
    for row in ("Rules-first gate", "29 of 50 labelled messages", "Gate cache", "2 calls became 1",
                "Time words", "Decision: 0019", "Why this design: Adaptive retrieval"):
        assert row in page_one
    assert page_one.index("Rules-first gate") < page_one.index("- journal ")


def test_the_description_says_a_later_merge_outranks_an_older_line():
    tool = own_work.make_tool(Path("/nonexistent"))
    assert "merged" in tool.description and len(tool.description) <= 400


def test_the_shipped_report_fits_the_whole_night_on_page_one(tmp_path, monkeypatch):
    monkeypatch.setattr(rg, "_today", lambda: date(2026, 12, 8))
    tool = own_work.make_tool(tmp_path, journal_dir=None, decisions_dir=tmp_path)
    out = tool.fn(when="last night")
    components = {r["cells"]["Component"] for r in own_work._reports(own_work.REPORTS_DIR)
                  if "Component" in r.get("cells", {}) and "Feature" in r["cells"]}
    assert len(components) >= 10 and "Summary: " in out and "PR 4 was merged into main" in out
    for c in components:
        assert f"{c} (" in out
    gate = tool.fn(query="retrieval gate").split("\n[Items", 1)[0]
    assert "29 of 50 labelled messages" in gate and "2 calls became 1" in gate


def test_search_memory_points_at_it_when_empty(tmp_path):
    settings = Settings(home=tmp_path)
    settings.ensure_home()
    memory = Memory(connect(tmp_path), settings, client=None)
    out = memory_admin.make_search_memory_tool(memory).fn(query="what you built")
    assert out.startswith("Nothing in memory matches") and "own_work" in out
