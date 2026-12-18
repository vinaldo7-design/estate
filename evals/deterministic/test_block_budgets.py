"""DETERMINISTIC EVAL -- each block of the system prompt has a token cap (decision 0018).

SOUL.md, the matched skills, the memory hits and the brain block each have a
cap in session.BUDGETS. A block over its cap is cut, with a marker saying
how much of what was cut; a block under it goes in unchanged. The manifest
records each cap and its use per loop call, and the Cost by block page reads
them from ledger.cost_blocks.
"""

from __future__ import annotations

from estate.config import Settings
from estate.ops import ledger
from estate.ops.manifest import CHARS_PER_TOKEN
from estate.runtime import session as session_mod
from evals.manifest_turn import memory_turn


class _BigMemory:
    """A memory whose every answer is far over its cap."""

    last_retrieval = None

    def __init__(self, size: int) -> None:
        self.size = size

    def gated_retrieve(self, _message, notify=None):
        return "f" * self.size

    def matching_skills(self, _message):
        return "s" * self.size


def _budgets(session):
    return {p["budget"]["name"]: p["budget"] for p in session.system_parts if p.get("budget")}


def test_a_block_over_its_cap_is_cut_with_a_marker(tmp_path):
    (tmp_path / "SOUL.md").write_text("x" * 50_000, encoding="utf-8")
    (tmp_path / "YOU.md").write_text("y" * 50_000, encoding="utf-8")   # decision 0068
    session = session_mod.Session(Settings(home=tmp_path), memory=_BigMemory(50_000))
    system = session.build_system("hi", brain="b" * 50_000)
    budgets = _budgets(session)
    assert set(budgets) == {"soul", "you", "skills", "memory", "brain"}
    for name, cap in session_mod.BUDGETS.items():
        assert budgets[name]["cap"] == cap and budgets[name]["cut_chars"] > 0
        assert budgets[name]["used"] > cap
        marker = f"over its {cap}-token cap]"
        assert marker in system
    for part in session.system_parts:
        if part.get("budget"):
            head, _, rest = part["text"].partition("\n[cut:")
            tail = rest.partition("cap]\n")[2]
            assert len(head) + len(tail) <= part["budget"]["cap"] * CHARS_PER_TOKEN + 40
    assert "[cut: 42000 characters of SOUL.md over its 2000-token cap]" in system


def test_the_cut_is_from_the_middle_so_both_ends_survive(tmp_path):
    """SOUL.md's newest preferences are at its end; the brain block's
    instructions are at its end too. A cut keeps both ends."""
    soul = "OPENING RULE\n" + "x" * 50_000 + "\nNEWEST PREFERENCE"
    (tmp_path / "SOUL.md").write_text(soul, encoding="utf-8")
    session = session_mod.Session(Settings(home=tmp_path))
    system = session.build_system("hi", brain="results\n" + "b" * 50_000 + "\nStart from this.")
    assert "OPENING RULE" in system and "NEWEST PREFERENCE" in system
    assert "results" in system and "Start from this." in system


def test_a_block_under_its_cap_goes_in_whole(tmp_path):
    session = session_mod.Session(Settings(home=tmp_path), memory=_BigMemory(400))
    system = session.build_system("hi")
    assert "[cut:" not in system and "f" * 400 in system
    assert all(b["cut_chars"] == 0 for b in _budgets(session).values())


def test_the_manifest_and_the_cost_page_carry_cap_and_use(tmp_path):
    turn = memory_turn(tmp_path, context_manifest=True)
    loop = turn.loop[0]
    names = {b["name"] for b in loop["budgets"]}
    assert {"soul", "skills", "memory"} <= names
    assert all(b["used"] <= b["cap"] and b["cut_chars"] == 0 for b in loop["budgets"])
    side = [m for m in turn.manifests if m["kind"] not in ("loop", "final")]
    assert all(m.get("budgets") == [] for m in side)
    rows = {r["name"]: r for r in ledger.cost_blocks(turn.home)["budgets"]}
    assert rows["soul"]["cap"] == session_mod.BUDGETS["soul"]
    assert rows["soul"]["turns"] == 1 and rows["soul"]["largest"] > 0
    assert rows["soul"]["turns_cut"] == 0
