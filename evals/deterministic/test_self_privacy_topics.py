"""DETERMINISTIC EVAL: a fact's topic label is not a name.

Personal memory files facts under subjects like "work", "home" and "kit".
The privacy gate took every subject as a name, so on 2026-12-10 and 11 it
refused 9 build journals at every start for saying "work" or "home", and a
lesson for saying "kit". A topic label now passes; the fact under it, a real
name, and every other pattern are still refused.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from estate.db import connect
from estate.runtime.selfmem import find_private, private_terms

OWNER = ("Morgan", "Vale")
FACTS = [("work", "Morgan works on the night shift at the depot."),
         ("kit", "Morgan has a laptop with a cracked hinge."),
         ("home", "The flat on the corner has slow broadband."),
         ("priya", "Priya prefers tea over coffee in the morning.")]


@pytest.fixture
def home(tmp_path) -> Path:
    conn = connect(tmp_path)
    conn.executemany("INSERT INTO facts (subject, content) VALUES (?, ?)", FACTS)
    conn.commit()
    conn.close()
    return tmp_path


def test_topic_labels_are_not_names(home):
    assert private_terms(home, OWNER).names == {"morgan", "vale", "priya"}


@pytest.mark.parametrize("text", [
    "The hard part was the work of moving three views at once.",
    "Changed the home page so the clock reads from one place.",
    "The test kit now pins the provider.",
    "Reading the trace showed the loop retried twice.",
])
def test_build_notes_with_plain_words_pass(home, text):
    assert find_private(text, private_terms(home, OWNER)) is None


def test_names_and_facts_are_still_refused(home):
    private = private_terms(home, OWNER)
    assert find_private("Priya liked the darker page.", private) == \
        "the name 'priya', which belongs to the owner or to personal memory"
    assert find_private("Noted: the flat on the corner has slow broadband.", private) == \
        "a fact from personal memory"
