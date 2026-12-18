"""Texting in character: short and to the reader, but never flat (decision 0243).

Offline and 0/1. The skill names each agent's personality and carries
Alfred's own texts from approvals requests 52 and 55 as the good example.
The report check passes those and other wit (a rhetorical question, an aside,
a short witty line), and still refuses request 73.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from estate.runtime import approvals
from estate.tools import imessage
from evals import rosa_fixture as rosa
from evals.deterministic.test_texting import _alfred_gate

SKILL = Path(__file__).resolve().parents[2] / "skills" / "texting" / "SKILL.md"
SISTER = "+447700900456"   # an Ofcom drama number, never hers
WIT = [
    rosa.WITTY_52,
    rosa.WITTY_55,
    "A bus? In December? I admire your courage.",
    "The table is booked for eight, by the window, which I gather is the point.",
    "Your dad now has more telescope than sky. Binoculars would even things up.",
]


def test_the_skill_names_each_agents_personality():
    text = SKILL.read_text()
    assert "own personality" in text
    for words in ("dry butler wit", "good manners", "Lucius", "Donna", "light touch of wit",
                  "never as Mr Nair"):
        assert words in text, words


def test_the_skill_carries_requests_52_and_55_beside_a_flat_report():
    text = " ".join(SKILL.read_text().split())
    assert rosa.WITTY_52 in text and rosa.WITTY_55 in text
    assert "Flat:" in text


@pytest.mark.parametrize("body", WIT)
def test_wit_passes_the_report_check(body):
    assert imessage.register_problem(body) == ""
    assert imessage.draft_problem(body) == ""


@pytest.mark.parametrize("body", [rosa.WITTY_52, rosa.WITTY_55])
def test_requests_52_and_55_are_queued(tmp_path, body):
    body = f"Alfred here. {body}"   # the introduction the skill's examples leave out (0262)
    _alfred_gate(tmp_path).execute("send_imessage", {"to": SISTER, "body": body})
    assert approvals.Store(tmp_path).pending() == 1


def test_request_73_is_still_refused(tmp_path):
    assert "list of more than 3" in imessage.register_problem(rosa.BAD)
    _alfred_gate(tmp_path).execute("send_imessage", {"to": rosa.ROSA, "body": rosa.BAD})
    assert approvals.Store(tmp_path).pending() == 0
