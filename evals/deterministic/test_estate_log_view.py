"""DETERMINISTIC EVAL: the Estate log page (decision 0215).

GET /api/estate-log lists the owner's view of the log and filters it by agent
and kind; the page (views/estatelog.js) is loaded and linked from the rail."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from estate.ops import dashboard
from estate.runtime import estate_log
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


def _home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    estate_log.append(tmp_path, "fox", "build", "Built the thing.", {"job": "j1"})
    estate_log.append(tmp_path, "alfred", "turn", "Answered a question.")
    estate_log.append(tmp_path, "fox", "decision", "Chose a path.", {"decision": "0215"})
    estate_log.append(tmp_path, "alfred", "fact", "Private note.", source="diary")
    return tmp_path


def _call(**query):
    return json.loads(json.dumps(dashboard.estate_log_data(**query), default=str))


def test_the_route_lists_rows(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    out = _call()
    assert [r["summary"] for r in out["rows"]] == [
        "Private note.", "Chose a path.", "Answered a question.", "Built the thing."]
    assert out["agents"] == list(estate_log.AGENTS) and out["kinds"] == list(estate_log.KINDS)
    assert out["rows"][0]["visibility"] == "private", "the owner's view includes private rows"
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path == "/api/estate-log" or self.path.startswith("/api/estate-log?")' in source


def test_the_route_filters_by_agent_and_kind(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    assert {r["agent"] for r in _call(agent="fox")["rows"]} == {"fox"}
    assert [r["kind"] for r in _call(kind="turn")["rows"]] == ["turn"]
    both = _call(agent="fox", kind="decision")["rows"]
    assert [r["summary"] for r in both] == ["Chose a path."]
    assert _call(agent="gordon")["rows"] == []


def test_an_unknown_filter_is_ignored(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    assert len(_call(agent="nobody", kind="nothing")["rows"]) == 4
    assert len(_call(agent="'; DROP TABLE estate_log; --")["rows"]) == 4
    assert [r["agent"] for r in _call(agent="nobody", kind="build")["rows"]] == ["fox"]


def test_the_view_is_loaded_and_linked():
    html = _index()
    rail = html[html.index('<nav id="nav"'):]
    assert re.search(r'<a href="#estatelog" data-v="estatelog"[^>]*>', rail)
    assert "Estate log" in rail
    kit, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/views/estatelog.js", "/static/js/main.js"))
    assert kit < page < main
    script = (STATIC / "views" / "estatelog.js").read_text(encoding="utf-8")
    assert re.search(r"^VIEWS\.estatelog = lgView\(", script, re.MULTILINE)
    assert '"/api/estate-log"' in script
    assert '"agent=" +' in script and '"kind=" +' in script
    kit_js = (STATIC / "views" / "kit.js").read_text(encoding="utf-8")
    line = next(row for row in kit_js.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"estatelog"' in line
