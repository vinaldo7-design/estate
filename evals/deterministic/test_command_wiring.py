"""The Command page is wired into the Estate's shell (decision 0088).

The page's data, drawing and script each have their own eval file
(test_command_data.py, test_command_estate.py, test_command_page.py). This one
checks what joins them: the tab, the rail, the landing address, the load order,
the route, and that the old pages under the Command tab are still reachable.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from estate.ops import command, dashboard
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
OLD_PAGES = ("approvals", "gateway", "inbox", "nudges", "fox")
PANELS = ("now", "estate", "waiting", "spend", "channel", "hours", "pipeline", "desk", "day", "studio")


def _estate_css() -> str:
    return re.sub(r"/\*.*?\*/", "", (STATIC / "design" / "estate.css").read_text(), flags=re.DOTALL)


def test_the_command_tab_opens_the_command_page():
    html = _index()
    assert '<a href="#command" data-tab="command">Command</a>' in html
    assert re.search(r'<a href="#command" data-v="command"[^>]*data-tab="command"', html)


def test_the_estate_opens_on_command():
    main = (STATIC / "js" / "main.js").read_text()
    shell = (STATIC / "views" / "estate.js").read_text()
    assert 'location.hash||"#command"' in main
    assert 'location.hash || "#command"' in shell
    assert '<a class="r-home" href="#command">' in _index()


def test_the_old_pages_under_command_stay_on_the_rail():
    html = _index()
    for view in OLD_PAGES:
        assert re.search(rf'<a href="#{view}" data-v="{view}"[^>]*data-tab="command"', html), view


def test_the_page_is_loaded_drawing_first():
    html = _index()
    assert 'href="/static/views/command.css"' in html
    kit, drawing, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/views/command-estate.js", "/static/views/command.js",
        "/static/js/main.js"))
    assert kit < drawing < page < main


def test_main_js_does_not_redraw_over_the_page():
    kit = (STATIC / "views" / "kit.js").read_text()
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"command"' in line


def test_the_channel_takes_the_docks_place_on_command_only():
    css = _estate_css().replace(" ", "")
    assert 'body[data-page="command"]>#dock,body[data-page="command"]>.resizer{display:none}' in css
    assert "document.body.dataset.page" in (STATIC / "views" / "estate.js").read_text()


def test_alfreds_tool_calls_stay_in_his_own_wing():
    """The spec's table: Alfred's tool calls are made in the Office, and only a
    memory read or write takes him to the Strongroom. A tool Fox also has
    (reading a file, a shell command, a test run) must not put Alfred's dot in
    Fox's wing."""
    for tool, args in (("Read", {"file_path": "notes.txt"}), ("Bash", {"command": "pytest -q"}),
                       ("run_command", {"command": "ls"}), ("create_skill", {}), ("search_web", {})):
        assert command.room_of({"type": "tool", "tool": tool, "args": args}, "alfred") == command.OFFICE, tool
    assert command.room_of({"type": "tool", "tool": "save_note", "args": {}}, "alfred") == command.STRONGROOM
    assert command.room_of({"type": "tool", "tool": "Bash", "args": {"command": "pytest -q"}},
                           "fox") == command.INSPECTION


def test_the_in_tray_shows_no_count_when_the_queue_cannot_be_read(tmp_path):
    assert command.payload(tmp_path)["estate"]["waiting"] is None


def test_the_route_answers_with_every_panel_on_an_empty_home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    data = json.loads(json.dumps(dashboard.command_data(), default=str))
    assert set(PANELS) <= set(data)
    assert data["waiting"] in (None, []) and data["studio"]["uptime_s"] is not None
    assert not list(tmp_path.iterdir()), "the read must not write to the home"
