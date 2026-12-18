"""DETERMINISTIC EVAL: delegate_task is gone (decision 0072).

The experimental Sub-Agents tool handed coding jobs to pi. Lucius Fox is now
the house's only builder, so the tool was removed. These pin that it stays
removed: it is not registered with the experimental flag on, and nothing in
estate/ defines it.
"""
from __future__ import annotations

from pathlib import Path

from estate.tools import experimental
from evals.helpers import ScriptedClient, make_alfred

ROOT = Path(__file__).resolve().parents[2]


def test_the_experimental_tools_have_no_delegate_task(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_EXPERIMENTAL", "1")
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]), experimental=True)
    names = {t.name for t in experimental.make_tools(app.settings)}
    assert "run_command" in names and "delegate_task" not in names
    assert "run_command" in app.tools._tools and "delegate_task" not in app.tools._tools


def test_nothing_in_alfred_defines_it():
    # Tables that read old traces (interchange, corpus tags, observability)
    # may still name it: a turn from before 0072 used it. Nothing builds it.
    hits = [str(p.relative_to(ROOT)) for p in (ROOT / "estate").rglob("*.py")
            if any(s in p.read_text(encoding="utf-8")
                   for s in ("def delegate_task", "make_delegate_tool", 'name="delegate_task"'))]
    assert hits == []
