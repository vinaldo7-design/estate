"""DETERMINISTIC EVAL: Alfred and his owner each have their own file (decision 0068).

On 2026-12-10 the owner's profile lived inside SOUL.md, under the soul's one
cap, and loading it meant cutting Alfred's own manner lines. YOU.md is his
profile, always loaded, with a cap of its own.
"""

from __future__ import annotations

from estate.config import Settings
from estate.runtime import session as session_mod


def test_you_md_is_loaded_after_the_soul(tmp_path):
    (tmp_path / "SOUL.md").write_text("You are Alfred, a butler.", encoding="utf-8")
    (tmp_path / "YOU.md").write_text("Vinay works at HPE.", encoding="utf-8")
    s = session_mod.Session(Settings(home=tmp_path))
    system = s.build_system("hi")
    assert system.index("You are Alfred") < system.index("Vinay works at HPE.")
    part = next(p for p in s.system_parts if p["rule"] == "you.always")
    assert part["source"].endswith("YOU.md") and part["budget"]["cap"] == session_mod.BUDGETS["you"]


def test_no_you_md_adds_nothing_and_creates_nothing(tmp_path):
    s = session_mod.Session(Settings(home=tmp_path))
    s.build_system("hi")
    assert not (tmp_path / "YOU.md").exists()
    assert all(p["rule"] != "you.always" for p in s.system_parts)


def test_each_file_has_its_own_cap(tmp_path):
    (tmp_path / "SOUL.md").write_text("rule. " * 20_000, encoding="utf-8")
    (tmp_path / "YOU.md").write_text("fact. " * 20_000, encoding="utf-8")
    s = session_mod.Session(Settings(home=tmp_path))
    s.build_system("hi")
    soul = next(p for p in s.system_parts if p["rule"] == "soul.always")
    you = next(p for p in s.system_parts if p["rule"] == "you.always")
    assert soul["budget"]["cap"] == 2000 and you["budget"]["cap"] == 1200
    assert soul["budget"]["cut_chars"] > 0 and you["budget"]["cut_chars"] > 0
