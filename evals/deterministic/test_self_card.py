"""DETERMINISTIC EVAL — the self card (estate/runtime/self_card.py).

The card is a short summary of Alfred's own code: what the repo is and its hard
rules from AGENTS.md, what is known-broken from docs/status.md, and the lessons
the owner confirmed. It is built each time it is read and never stored, and
every workshop turn gets it in the system prompt. No other turn does.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from estate.loop.plan_route import PlanClient
from estate.runtime import self_card, workshop
from estate.runtime.selfmem import SelfMemory
from estate.tools.registry import Tool
from evals.deterministic import test_plan_route as _plan_tests
from evals.deterministic.test_plan_route import SONNET
from evals.deterministic.test_workshop import _repo
from evals.helpers import make_alfred

plan_sdk = _plan_tests.plan_sdk   # the plan route's scripted SDK, as a fixture here too

ROOT = Path(__file__).resolve().parents[2]
OWNER = ("Morgan", "Vale")
EVIDENCE = "Commit 125785c."

AGENTS = """# AGENTS.md

Alfred is Morgan's personal agent harness: one loop,
one memory and one dashboard.

## Hard rules

1. **Never wipe runtime data without asking.** Anything that clears the home
   needs a yes.
2. **No new default dependency.** The core is the standard library.
3. **Fix the doc your change makes false,** in the same commit.

## Commands

`make eval`
"""
STATUS = """# Status

**Last updated:** 2026-12-08

## What works

Everything that is not below.

## Known broken

| What | Where | Fix in flight |
|---|---|---|
| The model picker offers models that 404 | #137 | #178 |
| Zen fails with a rate-limit error | #112 | #113 |

## What is deliberately not built

Not a framework.
"""


def _root(path: Path, agents: str = AGENTS, status: str = STATUS) -> Path:
    (path / "docs").mkdir(parents=True)
    (path / "AGENTS.md").write_text(agents, encoding="utf-8")
    (path / "docs" / "status.md").write_text(status, encoding="utf-8")
    return path


def _lesson(text: str, confidence: float, status: str = "confirmed") -> dict:
    return {"text": text, "confidence": confidence, "status": status}


def test_the_card_is_built_from_the_rulebook_the_status_and_the_lessons(tmp_path):
    card = self_card.build(_root(tmp_path / "repo"), [
        _lesson("Run make lint before each commit.", 0.6),
        _lesson("Pin the provider in the evals.", 0.9)])
    assert card == """## Self card

Alfred is Morgan's personal agent harness: one loop, one memory and one dashboard.

Lessons the owner confirmed:
- Pin the provider in the evals. (confidence 0.9)
- Run make lint before each commit. (confidence 0.6)

Hard rules (AGENTS.md has each in full):
1. Never wipe runtime data without asking.
2. No new default dependency.
3. Fix the doc your change makes false.

Known broken (docs/status.md, last updated 2026-12-08):
- The model picker offers models that 404
- Zen fails with a rate-limit error
"""


def test_only_lessons_in_use_reach_the_card_and_only_the_top_five(tmp_path):
    lessons = [_lesson(f"Confirmed lesson {n}.", n / 10) for n in range(1, 8)]
    lessons += [_lesson("A candidate lesson.", 1.0, "candidate"),
                _lesson("A retired lesson.", 1.0, "retired"),
                _lesson("A promoted lesson.", 0.8, "promoted")]
    card = self_card.build(_root(tmp_path / "repo"), lessons)
    assert "A candidate lesson." not in card and "A retired lesson." not in card
    shown = [line for line in card.splitlines() if "lesson" in line and line.startswith("- ")]
    assert shown == ["- A promoted lesson. (confidence 0.8)",
                     "- Confirmed lesson 7. (confidence 0.7)",
                     "- Confirmed lesson 6. (confidence 0.6)",
                     "- Confirmed lesson 5. (confidence 0.5)",
                     "- Confirmed lesson 4. (confidence 0.4)"]


def test_with_no_lessons_and_no_files_there_is_still_a_card(tmp_path):
    assert self_card.build(tmp_path, []) == "## Self card\n"
    card = self_card.build(_root(tmp_path / "repo"), [])
    assert "Lessons" not in card and "1. Never wipe runtime data without asking." in card


def test_a_card_over_its_cap_loses_status_lines_and_keeps_its_lessons(tmp_path):
    rows = "\n".join(f"| Broken thing number {n} with a long description | — | — |"
                     for n in range(200))
    status = STATUS.replace("| The model picker offers models that 404 | #137 | #178 |", rows)
    card = self_card.build(_root(tmp_path / "repo", status=status),
                           [_lesson("Pin the provider in the evals.", 0.9)])
    assert len(card) <= 2400 + 1
    assert "- Pin the provider in the evals. (confidence 0.9)" in card
    assert "3. Fix the doc your change makes false." in card
    assert "Broken thing number 0 " in card and "Broken thing number 199 " not in card


def test_this_repos_own_card_has_its_nine_rules_and_its_status():
    card = self_card.build(ROOT, [])
    assert "1. Never wipe runtime data without asking." in card
    assert "9. Fix the doc your change makes false." in card
    assert "10. " not in card
    assert "Known broken (docs/status.md, last updated 20" in card
    assert len(card) <= 2400 + 1


# ---- never stored

def test_reading_the_card_stores_none_of_it(tmp_path):
    """AGENTS.md names the owner, so the card must not land in self.db."""
    home = tmp_path / "home"
    home.mkdir()
    store = SelfMemory(home, journal_dir=None, owner=OWNER)
    store.set_lesson_status(
        store.add_lesson("Pin the provider in the evals.", EVIDENCE, "commit", 0.9), "confirmed")
    note = self_card.note(_root(tmp_path / "repo"), home)
    assert "Alfred is Morgan's personal agent harness" in note
    conn = sqlite3.connect(home / "self" / "self.db")
    tables = sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    cells = [str(c) for t in tables for row in conn.execute(f'SELECT * FROM "{t}"') for c in row]
    conn.close()
    assert tables == ["eval_runs", "journal", "lessons", "retros", "skills", "test_results"]
    assert not [c for c in cells if "Morgan" in c or "Self card" in c or "Hard rules" in c]


# ---- the workshop turn

def test_the_note_is_the_card_then_the_journal_rule(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    store = SelfMemory(home, journal_dir=None, owner=OWNER)
    store.set_lesson_status(
        store.add_lesson("Pin the provider in the evals.", EVIDENCE, "commit", 0.9), "confirmed")
    store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.9)
    note = self_card.note(_root(tmp_path / "repo"), home)
    assert "- Pin the provider in the evals. (confidence 0.9)" in note
    assert "Run make lint before each commit." not in note   # still a candidate
    assert note.index("## Self card") < note.index("docs/journal/YYYY-MM-DD-what-was-built.json")
    assert 'Write "the owner", never a name' in note


def test_a_self_memory_that_cannot_be_opened_costs_the_lessons_not_the_turn(tmp_path):
    home = tmp_path / "home"
    (home / "self").mkdir(parents=True)
    (home / "self" / "self.db").write_bytes(b"this is not a database" * 100)
    note = self_card.note(_root(tmp_path / "repo"), home)
    assert "1. Never wipe runtime data without asking." in note
    assert "Lessons the owner confirmed" not in note


# ---- the playbook (decision 0011)

PLAYBOOK = """# Workshop playbook

The long form.

## On every turn

1. Frame the task first.
2. Write the failing test before the code.

## Why

Not on the card.
"""


def test_the_note_carries_the_playbook_between_the_card_and_the_journal_rule(tmp_path):
    root = _root(tmp_path / "repo")
    (root / "docs" / "workshop-playbook.md").write_text(PLAYBOOK, encoding="utf-8")
    note = self_card.note(root, tmp_path / "home")
    assert "2. Write the failing test before the code." in note
    assert "Not on the card." not in note and "The long form." not in note
    assert (note.index("## Self card") < note.index("## Workshop playbook")
            < note.index("docs/journal/YYYY-MM-DD-what-was-built.json"))


def test_a_missing_playbook_costs_only_the_playbook(tmp_path):
    note = self_card.note(_root(tmp_path / "repo"), tmp_path / "home")
    assert "Workshop playbook" not in note
    assert "1. Never wipe runtime data without asking." in note


def test_a_long_playbook_is_cut_to_its_own_cap(tmp_path):
    root = _root(tmp_path / "repo")
    steps = "\n".join(f"{n}. Step number {n} of a very long checklist." for n in range(1, 200))
    (root / "docs" / "workshop-playbook.md").write_text(
        f"# P\n\n## On every turn\n\n{steps}\n", encoding="utf-8")
    part = self_card.playbook(root)
    assert len(part) <= self_card.PLAYBOOK_MAX_CHARS + 1
    assert "1. Step number 1 " in part and "199. Step number" not in part


def test_this_repos_note_carries_all_six_steps_of_the_playbook(tmp_path):
    note = self_card.note(ROOT, tmp_path / "home")
    for step in ("Frame", "Slice", "Red, green, refactor", "Lean context", "Small diffs",
                 "Review"):
        assert step in note, step
    assert "docs/workshop-playbook.md" in note
    assert len(self_card.playbook(ROOT)) <= self_card.PLAYBOOK_MAX_CHARS + 1


def _plan_app(home: Path, query):
    app = make_alfred(home, client=PlanClient(query=query), provider="claude-plan", model=SONNET)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    return app


def test_a_workshop_turn_gets_the_card_of_the_workshop_copy(tmp_path, request, monkeypatch):
    seen, query = request.getfixturevalue("plan_sdk")
    repo = _repo(tmp_path / "ws")
    (repo / "AGENTS.md").write_text(AGENTS, encoding="utf-8")
    monkeypatch.setenv(workshop.ENV, str(repo))
    app = _plan_app(tmp_path / "home", query)
    store = SelfMemory(app.settings.home, journal_dir=None, owner=OWNER)
    store.set_lesson_status(
        store.add_lesson("Pin the provider in the evals.", EVIDENCE, "commit", 0.9), "confirmed")

    app.respond("Build the scoreboard.", source=workshop.SOURCE, workshop=True)

    system = next(q for q in seen if q.get("server") is not None)["system"]
    assert system.index("## Workshop mode") < system.index("## Self card")
    assert "2. No new default dependency." in system
    assert "- Pin the provider in the evals. (confidence 0.9)" in system
    assert "docs/journal/YYYY-MM-DD-what-was-built.json" in system


def test_a_normal_turn_gets_no_card(tmp_path, request):
    seen, query = request.getfixturevalue("plan_sdk")
    app = _plan_app(tmp_path / "home", query)
    app.respond("What's on tomorrow?", source="dashboard")
    system = next(q for q in seen if q.get("server") is not None)["system"]
    assert "Self card" not in system and "docs/journal" not in system
    assert not (app.settings.home / "self").exists()
