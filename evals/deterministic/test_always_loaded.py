"""DETERMINISTIC EVAL -- the always-loaded prompt has a ceiling (decision 0018).

A long instruction file loaded on every turn costs tokens on every call and,
past a point, buys nothing. What every turn carries (SOUL.md, the memory
hits, the harness's own lines and the clock) is held under
session.ALWAYS_LOADED_TOKENS, however large SOUL.md and memory grow. Raising
it means editing that number.
"""

from __future__ import annotations

from estate.config import Settings
from estate.ops.manifest import estimate
from estate.runtime import session as session_mod


class _HugeMemory:
    last_retrieval = None

    def gated_retrieve(self, _message, notify=None):
        return "fact " * 20_000

    def matching_skills(self, _message):
        return ""


def _fixed_lines(tmp_path) -> int:
    """Tokens of the parts with no cap: the harness's own lines and the clock."""
    session = session_mod.Session(Settings(home=tmp_path))
    session.build_system("hi")
    return sum(estimate(p["text"]) for p in session.system_parts if not p.get("budget"))


def test_the_caps_and_the_fixed_lines_fit_the_ceiling(tmp_path):
    caps = (session_mod.BUDGETS["soul"] + session_mod.BUDGETS["you"]
            + session_mod.BUDGETS["memory"])
    assert caps + _fixed_lines(tmp_path) <= session_mod.ALWAYS_LOADED_TOKENS


def test_a_huge_soul_and_memory_still_fit_the_ceiling(tmp_path):
    (tmp_path / "SOUL.md").write_text("rule. " * 20_000, encoding="utf-8")
    (tmp_path / "YOU.md").write_text("fact. " * 20_000, encoding="utf-8")   # decision 0068
    session = session_mod.Session(Settings(home=tmp_path), memory=_HugeMemory())
    system = session.build_system("hi")
    assert estimate(system) <= session_mod.ALWAYS_LOADED_TOKENS


def test_the_shipped_soul_is_well_under_its_cap():
    assert estimate(session_mod.DEFAULT_SOUL) <= session_mod.BUDGETS["soul"] // 2
