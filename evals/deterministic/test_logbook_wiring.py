"""The Traces page is wired into the Estate's shell (decision 0089).

The page's data and script each have their own eval file (test_logbook_data.py,
test_logbook_page.py). This one checks what joins them: the tab, the rail, the
load order, the route with its `?turn=`, that the script reads only keys the
server sends, and that the old pages under the Traces tab are still reachable.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from estate.ops import dashboard, logbook
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
OLD_PAGES = ("turns", "traces", "loop", "tools", "observability", "gate", "search", "skills", "cost")
PANELS = ("now", "logbook", "tools", "turn", "numbers", "slowest", "paths", "doors", "hours")
TURN_KEYS = {"id", "agent", "title", "at", "ms", "open", "model", "channel", "job", "span_ms",
             "rows", "workers", "context", "reply"}
ROW_KEYS = {"n", "kind", "indent", "label", "room", "at_ms", "ms", "tokens_in", "tokens_out", "ok"}


def _script() -> str:
    return (STATIC / "views" / "logbook.js").read_text(encoding="utf-8")


def _one_turn(home: Path) -> None:
    """A made-up closed turn of today, in the trace."""
    now = datetime.now(UTC)

    def line(kind: str, seconds: int, /, **more) -> dict:
        ts = (now - timedelta(seconds=seconds)).isoformat(timespec="milliseconds")
        return {"type": kind, "turn_id": "t_made_up", "agent": "alfred", "ts": ts, **more}

    lines = [line("turn_start", 60, user_message="A made-up question."),
             line("llm", 50, kind="loop", model="made-up-model", usage={"in": 120, "out": 30}),
             line("tool", 45, tool="get_weather", args={}, ok=True, duration_ms=900),
             line("llm", 40, kind="loop", model="made-up-model", usage={"in": 200, "out": 40}),
             line("turn_end", 39, reply="A made-up answer.")]
    path = home / "traces" / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in lines), encoding="utf-8")


def test_the_traces_tab_opens_the_new_page():
    html = _index()
    assert '<a href="#logbook" data-tab="traces">Traces</a>' in html
    assert re.search(r'<a href="#logbook" data-v="logbook"[^>]*data-tab="traces"', html)
    # the tab no longer opens the old Turns page
    assert '<a href="#turns" data-tab="traces">' not in html


def test_the_old_pages_under_traces_stay_on_the_rail():
    html = _index()
    for view in OLD_PAGES:
        assert re.search(rf'<a href="#{view}" data-v="{view}"[^>]*data-tab="traces"', html), view


def test_the_page_is_loaded_after_the_kit_and_before_main():
    html = _index()
    assert 'href="/static/views/logbook.css"' in html
    kit, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/views/logbook.js", "/static/js/main.js"))
    assert kit < page < main


def test_main_js_does_not_redraw_over_the_page():
    kit = (STATIC / "views" / "kit.js").read_text()
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"logbook"' in line


def test_the_route_answers_with_every_panel_on_an_empty_home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    data = json.loads(json.dumps(dashboard.logbook_data(), default=str))
    assert set(data) == set(PANELS)
    assert all(data[key] is None for key in PANELS if key != "now")
    assert not list(tmp_path.iterdir()), "the read must not write to the home"


def test_the_route_reads_the_turn_from_the_query(tmp_path, monkeypatch):
    _one_turn(tmp_path)
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    newest = dashboard.logbook_data()
    assert newest["turn"]["id"] == "t_made_up" and newest["numbers"]["turns"] == 1
    assert dashboard.logbook_data("t_made_up")["turn"]["id"] == "t_made_up"
    assert dashboard.logbook_data("t_no_such_turn")["turn"] is None
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path == "/api/logbook" or self.path.startswith("/api/logbook?")' in source
    assert 'parse_qs(urlparse(self.path).query).get("turn", [""])[0]' in source


def test_the_script_reads_only_what_the_server_sends(tmp_path):
    """The two slices were built apart from one written shape. Every field the
    script reads off a turn or a row must be a key the server really sends."""
    _one_turn(tmp_path)
    out = logbook.payload(tmp_path)
    turn = out["turn"]
    assert set(turn) == TURN_KEYS
    assert turn["rows"] and all(set(row) == ROW_KEYS for row in turn["rows"])
    assert [row["n"] for row in turn["rows"] if row["kind"] == "loop"] == [1, 2]
    script = _script()
    for panel in PANELS:
        assert re.search(rf"\bd\.{panel}\b", script) or panel == "now", f"the page never reads {panel}"
    # fields read as r.<name> in the row drawer, and t.<name> in the turn head
    row_reads = set(re.findall(r"\br\.(\w+)", script))
    assert row_reads and row_reads <= ROW_KEYS | {"tools", "turns", "tool", "calls", "failed", "label",
                                                  "turn", "agent", "channel", "hour", "alfred", "fox"}, \
        sorted(row_reads - ROW_KEYS)
    turn_reads = set(re.findall(r"\bt\.(\w+)", script))
    # `t` is also a logbook row (tokens) and a row of Tools used most
    assert turn_reads <= TURN_KEYS | {"tokens", "tool", "calls", "failed"}, sorted(turn_reads - TURN_KEYS)
    # a picked row keeps keyboard focus when the list is drawn again
    assert "again.focus({preventScroll: true})" in script


def test_a_context_row_has_a_column_for_each_of_its_four_cells():
    script = _script()
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "views" / "logbook.css").read_text(encoding="utf-8"), flags=re.DOTALL)
    start = script.index("function lbkContext(")
    drawer = script[start:script.index("\nfunction ", start + 1)]
    row = drawer[drawer.index('<li class="lk-cx lk-px">'):drawer.index("</li>")]
    # the first cell opens the row, and each later cell starts its own line
    assert row.startswith('<li class="lk-cx lk-px"><span')
    assert len(re.findall(r"^\s*\+ `<span", row, re.MULTILINE)) == 3, row
    columns = re.search(r"\.lk-px\{grid-template-columns:([^}]+)\}", css).group(1)
    assert len(re.findall(r"minmax\([^)]*\)|calc\([^)]*\)", columns)) == 4


def test_a_timing_bar_cannot_leave_its_track():
    """A worker may write a step after Fox's turn closed, past the turn's span."""
    script = _script()
    css = (STATIC / "views" / "logbook.css").read_text(encoding="utf-8")
    assert "Math.min(r.ms / span, 1 - x)" in script
    assert re.search(r"\.lk-track\{[^}]*overflow:hidden", css)
