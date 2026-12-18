"""DETERMINISTIC EVAL: Sonar polish on the overview (decision 0024).

The "today" tile writes a large token count compactly and keeps the full
figure in its title, so it never runs into the tile beside it. The
Consolidation box names the trigger that runs (decision 0021).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "estate/ops/static"


def _node(*files: str, then: str) -> str:
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = "".join((STATIC / f).read_text(encoding="utf-8") + "\n" for f in files) + then
    return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout


def test_the_today_tile_is_compact_with_the_full_figure_in_its_title():
    out = _node("js/util.js", "views/kit.js", "js/ui.js", then="""
process.stdout.write(uiStatBand([{label: "today", value: lgTokShort(570399134) + " tokens",
  title: lgTok(570399134) + " tokens today"}]));""")
    assert '<b class="stat-value">570.4M tokens</b>' in out
    assert 'title="570,399,134 tokens today"' in out


def test_the_dashboard_serves_the_consolidation_trigger_that_runs(monkeypatch, tmp_path):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.delenv("ESTATE_BASE_URL", raising=False)
    from estate.memory.consolidation import IMPORTANCE_THRESHOLD
    from estate.ops.dashboard import collect

    monkeypatch.delenv("ESTATE_CONSOLIDATE_TRIGGER", raising=False)
    data = collect()
    assert data["consolidate_trigger"] == "importance"
    assert data["importance_threshold"] == IMPORTANCE_THRESHOLD
    monkeypatch.setenv("ESTATE_CONSOLIDATE_TRIGGER", "count")
    assert collect()["consolidate_trigger"] == "count"


def test_the_consolidation_box_names_the_trigger_that_runs():
    src = (STATIC / "js/diagram.js").read_text(encoding="utf-8")
    assert 'd.consolidate_trigger === "count"' in src
    assert "Consolidation · when it is worth keeping" in src


@pytest.mark.parametrize("trigger, title", [
    ("importance", "Consolidation · when it is worth keeping"),
    ("count", "Consolidation · every 6 exchanges"),
])
def test_the_rendered_consolidation_box_follows_the_trigger(trigger, title):
    out = _node("js/diagram.js", then=f"""
const esc = s => String(s);
process.stdout.write(archSVG({{stats: {{gate_skips: 0, gate_retrieves: 0, trace_files: 0, turns: 0, tool_calls: 0}},
  skills: [], facts: [], memory_sizes: {{stores: []}}, episodes: [], consolidate_every: 6,
  consolidate_trigger: "{trigger}", chat_pending: 2, eval_report: {{}}}}));""")
    assert title in out


def test_the_stat_tile_escapes_its_title():
    ui = (STATIC / "js/ui.js").read_text(encoding="utf-8")
    assert 'title="${esc(s.title)}"' in ui
    assert 'title="${s.title}"' not in ui


def test_the_memory_page_names_the_trigger_that_runs():
    views = (STATIC / "js/views.js").read_text(encoding="utf-8")
    start = views.index("function memConsolidation(d)")
    body = views[start:views.index("\nfunction ", start + 1)]
    assert 'd.consolidate_trigger === "count"' in body
    assert "worth keeping" in body
    # the threshold tile: the count figure only under count, else importance
    assert '? {label:"trigger threshold", value:d.consolidate_every*2}' in body
    assert 'value:d.importance_threshold}' in body


def test_the_overview_uses_the_compact_figure_and_the_title():
    views = (STATIC / "js/views.js").read_text(encoding="utf-8")
    assert 'value:lgTokShort(p.used || 0) + " tokens"' in views
    assert 'title:lgTok(p.used || 0) + " tokens today"' in views
