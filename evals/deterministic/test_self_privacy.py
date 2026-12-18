"""DETERMINISTIC EVAL — nothing about the owner enters self.db.

Alfred's self-memory is about his own code. A name, an email address, a phone
number, a home-folder path or a fact from personal memory is refused at every
store's door (estate/runtime/selfmem.py, `find_private`). Each case below tries
one way in, and the last check reads every cell of the database afterwards.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from estate.db import connect
from estate.runtime.selfmem import Private, Refused, find_private, private_terms
from evals.helpers import self_store as _store

OWNER = ("Morgan", "Vale")
FACTS = [("priya", "Priya prefers tea over coffee in the morning."),
         ("acme-project", "The launch moved to the second week of March."),
         ("alfred", "Alfred should keep replies short.")]
# One text per kind of personal detail, and the reason the gate gives for it.
PERSONAL = [
    ("Send the report to pat.lee@example.com when it is done.", "an email address"),
    ("Call +44 20 7946 0958 if the build fails.", "a phone number"),
    ("Ring 07700 900123 after the merge.", "a phone number"),
    ("The fix is in /Users/morganvale/code/estate/app.py.", "a path inside a home folder"),
    ("Morgan asked for a scoreboard.", "the name 'morgan'"),
    ("The owner, M. VALE, declined the change.", "the name 'vale'"),
    ("Priya would like the dashboard darker.", "the name 'priya'"),
    ("This came up while planning acme-project.", "the name 'acme-project'"),
    ("Noted: the launch moved to the second week of March.", "a fact from personal memory"),
]
ALLOWED = [
    "Pin the provider in the evals before trusting a red baseline.",
    "make eval went from 130 failures to 0 at commit 125785c on 2026-12-08 00:40.",
    "1687 passed, 207 skipped in 48.37s",
    "evals/deterministic/test_plan_route.py::test_a_turn[claude-sonnet-5]",
    "The dashboard listens on 127.0.0.1:7777 and Alfred answers there.",
    "A valet key and a morganatic rule are words that only contain a name.",
]


@pytest.fixture
def home(tmp_path) -> Path:
    conn = connect(tmp_path)
    conn.executemany("INSERT INTO facts (subject, content) VALUES (?, ?)", FACTS)
    conn.commit()
    conn.close()
    return tmp_path


def test_the_gate_knows_the_owner_and_personal_memory(home):
    private = private_terms(home, OWNER)
    assert private.names == {"morgan", "vale", "priya", "acme-project"}
    assert "priya prefers tea over coffee in the morning." in private.facts


@pytest.mark.parametrize(("text", "reason"), PERSONAL)
def test_each_kind_of_personal_detail_is_named(home, text, reason):
    assert reason in find_private(text, private_terms(home, OWNER))


@pytest.mark.parametrize("text", ALLOWED)
def test_text_about_the_code_passes(home, text):
    assert find_private(text, private_terms(home, OWNER)) is None


def test_with_no_personal_memory_the_patterns_still_refuse():
    assert find_private("Write to pat.lee@example.com.", Private()) == "an email address"
    assert find_private("Call 020 7946 0958.", Private()) == "a phone number"


def test_reading_the_names_never_writes_to_personal_memory(tmp_path, home):
    before = (home / "state.db").read_bytes()
    _store(home).add_lesson("Run make lint before each commit.", "Commit 125785c.", "commit", 0.5)
    assert (home / "state.db").read_bytes() == before
    private_terms(tmp_path / "empty", OWNER)
    assert not (tmp_path / "empty").exists()


@pytest.mark.parametrize(("text", "reason"), PERSONAL)
def test_no_store_accepts_a_personal_detail_in_any_field(home, text, reason):
    store = _store(home)
    ok, steps = "Run make eval.", ["Run make eval."]
    attempts = [
        lambda: store.add_lesson(text, ok, "owner_words", 0.5),
        lambda: store.add_lesson(ok, text, "owner_words", 0.5),
        lambda: store.add_lesson(ok, ok, "commit", 0.5, relates_to=[text]),
        lambda: store.add_journal(key=text, asked=ok, changed=ok, outcome=ok),
        lambda: store.add_journal(key="k", asked=text, changed=ok, outcome=ok),
        lambda: store.add_journal(key="k", asked=ok, changed=text, outcome=ok),
        lambda: store.add_journal(key="k", asked=ok, changed=ok, outcome=text),
        lambda: store.add_journal(key="k", asked=ok, changed=ok, outcome=ok, hard=text),
        lambda: store.add_journal(key="k", asked=ok, changed=ok, outcome=ok, branch=text),
        lambda: store.add_journal(key="k", asked=ok, changed=ok, outcome=ok, happened_on=text),
        lambda: store.add_journal(key="k", asked=ok, changed=ok, outcome=ok, relates_to=[text]),
        lambda: store.add_skill(text, ok, steps, ok),
        lambda: store.add_skill("s", text, steps, ok),
        lambda: store.add_skill("s", ok, [ok, text], ok),
        lambda: store.add_skill("s", ok, steps, text),
        lambda: store.add_skill("s", ok, steps, ok, relates_to=[text]),
        lambda: store.record_eval_run(passed=1, failed=0, branch=text),
    ]
    for attempt in attempts:
        with pytest.raises(Refused, match="Nothing about a person enters self.db"):
            attempt()
    assert store.lessons() == store.journal() == store.skills() == store.eval_runs() == []


def test_after_every_attempt_self_db_holds_nothing_personal(home):
    """The check on the file itself: fill the stores with honest rows, try each
    personal detail everywhere, then read every cell of every table."""
    store = _store(home)
    store.record_eval_run(passed=1687, failed=1, commit="125785c", branch="alfred/scoreboard",
                          failing=["evals/deterministic/test_mail.py::test_send[pat.lee@example.com]"])
    store.add_journal(key="2026-12-08-scoreboard", asked="The owner asked for a scoreboard.",
                      changed="Added eval_runs.", outcome="Merged.")
    store.add_lesson("Run make lint before each commit.", "Commit 125785c.", "commit", 0.5)
    store.record_test_results(  # decision 0014: the id is kept without its parameters
        {"evals/deterministic/test_mail.py::test_send[pat.lee@example.com]": "fail"}, commit="125785c")
    store.add_skill("red-baseline", "The first run is red.", ["Read one traceback."], "Worked.")
    for text, _ in PERSONAL:
        for attempt in (
            lambda t=text: store.add_lesson("Keep one change in each commit.", t, "commit", 0.5),
            lambda t=text: store.add_journal(key="k", asked=t, changed="x", outcome="y"),
            lambda t=text: store.add_skill("s", "When needed.", [t], "Worked."),
            lambda t=text: store.record_eval_run(passed=1, failed=0, branch=t),
        ):
            with pytest.raises(Refused):
                attempt()

    conn = sqlite3.connect(home / "self" / "self.db")
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    cells = [str(cell) for table in tables
             for row in conn.execute(f'SELECT * FROM "{table}"') for cell in row if cell is not None]
    conn.close()
    assert sorted(tables) == ["eval_runs", "journal", "lessons", "retros", "skills", "test_results"]
    assert len(cells) > 30
    private = private_terms(home, OWNER)
    found = [(cell, reason) for cell in cells if (reason := find_private(cell, private))]
    assert not found, f"self.db holds something personal: {found}"
    joined = "\n".join(cells).lower()
    for needle in ("morgan", "vale", "priya", "acme-project", "example.com", "7946", "07700",
                   "/users/", "second week of march"):
        assert needle not in joined
