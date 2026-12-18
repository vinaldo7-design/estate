"""DETERMINISTIC EVAL: make propose ranks the next workshop tasks, each with evidence (decision 0014).

Five kinds of evidence (a failing test, a flaky test, a slow workshop turn, a
candidate lesson, a backlog line) each carry a fixed weight. At most five
tasks are written to docs/journal/proposals.md; nothing starts a turn.
"""

from __future__ import annotations

import ast
from pathlib import Path

from estate.runtime import proposals
from estate.runtime.selfmem import SelfMemory

OWNER = ("Morgan",)
BACKLOG = "# Backlog\n\n- Add a weekly digest view.\n- Ask Morgan about the phone door.\n"
SLOW = {"turn_id": "t_slow", "steps": 150, "minutes": 70.5, "full_evals": 4}


def _store(home):
    store = SelfMemory(home, journal_dir=None, owner=OWNER)
    store.record_eval_run(passed=10, failed=1, failing=["evals/deterministic/test_a.py::test_x"],
                          commit="abc1234")
    store.add_lesson("Run make eval-changed while iterating.", "Turn t_1 ran make eval 4 times.",
                     "test_result", 0.6)
    return store


def test_every_kind_is_gathered_and_ranked_by_its_weight(tmp_path):
    store = _store(tmp_path)
    found = proposals.gather(store, [SLOW, {"turn_id": "t_fast", "steps": 20}], BACKLOG)
    assert [f["kind"] for f in proposals.rank(found, store.private)] == ["failing", "slow", "lesson", "backlog"]
    failing = proposals.rank(found, store.private)[0]
    assert "test_a.py::test_x" in failing["task"] and "commit abc1234" in failing["evidence"]


def test_at_most_five_and_nothing_private(tmp_path):
    store = _store(tmp_path)
    backlog = "\n".join(f"- Task {n}." for n in range(9)) + "\n- Ask Morgan.\n"
    chosen = proposals.rank(proposals.gather(store, [], backlog), store.private)
    assert len(chosen) == proposals.MAX_PROPOSALS
    everything = proposals.rank(proposals.gather(store, [], backlog), store.private, limit=99)
    assert not any("Morgan" in f["task"] for f in everything)


def test_the_file_lists_each_task_with_its_evidence(tmp_path):
    store = _store(tmp_path)
    (tmp_path / "backlog.md").write_text(BACKLOG, encoding="utf-8")
    out = tmp_path / "proposals.md"
    chosen = proposals.write(store, [SLOW], out=out, backlog=tmp_path / "backlog.md", today="2026-12-08")
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Proposals") and "2026-12-08" in text
    assert text.count("   Evidence (") == len(chosen) == 4
    assert "1. **Make evals/deterministic/test_a.py::test_x pass again.**" in text


def test_an_empty_self_memory_says_so(tmp_path):
    out = tmp_path / "p.md"
    proposals.write(SelfMemory(tmp_path, journal_dir=None, owner=OWNER), [], out=out,
                    backlog=tmp_path / "none.md", today="2026-12-08")
    assert "Nothing to propose" in out.read_text(encoding="utf-8")


def test_it_never_starts_a_turn():
    tree = ast.parse(Path(proposals.__file__).read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m and (m.rsplit(".", 1)[-1] == "workshop" or m.startswith(("estate.app", "estate.loop")))
                   for m in imported)
