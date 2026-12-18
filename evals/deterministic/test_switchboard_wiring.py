"""The Settings page is wired into the Estate's shell (decision 0093).

The page's data and script each have their own eval file
(test_switchboard_data.py, test_switchboard_page.py). This one checks what
joins them: the tab, the rail, the load order, the route, that the script reads
every panel the server sends, that the page's writes go to routes that exist,
that a successful write is noted in the change list and a refused one is not,
and that Models, Connections and Behaviour are still reachable.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from estate.ops import dashboard, switchboard

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
PANELS = {"now", "changes", "records", "models", "paid", "may", "voices", "quiet", "services",
          "phone", "master"}
NOW = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)


def _index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


def _view(name: str) -> str:
    return (STATIC / "views" / name).read_text(encoding="utf-8")


def _source() -> str:
    return (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")


def _quiet(monkeypatch, home: Path) -> None:
    """The route on a made-up home, with no service probed over the network."""
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    monkeypatch.setattr(switchboard.services, "is_up", lambda url, timeout=0: False)


def test_the_settings_tab_opens_the_new_page():
    html = _index()
    assert '<a href="#switchboard" data-tab="settings">Settings</a>' in html
    assert re.search(r'<a href="#switchboard" data-v="switchboard"[^>]*aria-label="Settings"[^>]*'
                     r'data-tab="settings"', html)
    assert re.search(r"^VIEWS\.switchboard = lgView\(", _view("switchboard.js"), re.MULTILINE)


def test_the_old_settings_pages_stay_on_the_rail_at_their_own_addresses():
    html = _index()
    for name, label in (("models", "Models"), ("connections", "Connections"), ("settings", "Behaviour")):
        assert re.search(rf'<a href="#{name}" data-v="{name}"[^>]*aria-label="{label}"[^>]*'
                         r'data-tab="settings"', html), name
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    assert 'switchboard:"Settings ' in main and 'settings:"Behaviour ' in main


def test_main_js_leaves_the_new_page_to_draw_itself():
    line = next(row for row in _view("kit.js").splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"switchboard"' in line


def test_the_page_is_loaded_after_the_kit_and_before_main():
    html = _index()
    assert 'href="/static/views/switchboard.css"' in html
    kit, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/views/switchboard.js", "/static/js/main.js"))
    assert kit < page < main


def test_the_route_answers_on_an_empty_home_and_writes_nothing(tmp_path, monkeypatch):
    _quiet(monkeypatch, tmp_path)
    out = json.loads(json.dumps(dashboard.switchboard_data(), default=str))
    assert set(out) == PANELS
    assert out["changes"] is None and out["quiet"] is None and out["phone"] is None
    assert out["master"] == {"alfred": {"running": False}, "fox": {"running": False}}
    assert not list(tmp_path.iterdir()), "the read must not write to the home"
    assert 'self.path == "/api/switchboard"' in _source()


def test_the_script_reads_every_panel_the_server_sends(tmp_path, monkeypatch):
    """The slices were built apart from one written shape."""
    monkeypatch.setattr(switchboard.services, "is_up", lambda url, timeout=0: False)
    out = switchboard.payload(tmp_path, now=NOW)
    assert set(out) == PANELS
    script = _view("switchboard.js")
    for panel in PANELS:
        assert re.search(rf"\.{panel}\b", script), f"the page never reads {panel}"


def test_the_writes_go_to_routes_that_already_exist():
    script, source = _view("switchboard.js"), _source()
    for path in ("/api/route", "/api/ladder"):
        assert path in script and f'"{path}": ' in source, path
    assert "/api/chat/stop" in script and 'self.path == "/api/chat/stop"' in source
    # the stop names each agent the way the route reads it
    assert 'agent: "alfred"' in script and 'agent: "fox"' in script


def test_a_change_that_went_through_is_listed_and_a_refused_one_is_not(tmp_path, monkeypatch):
    _quiet(monkeypatch, tmp_path)
    dashboard.note_setting("/api/ladder", {"klass": "notes", "rung": "draft"}, {"ok": False, "error": "no"})
    dashboard.note_setting("/api/route", {"route": "api"}, {"error": "refused"})
    dashboard.note_setting("/api/memory", {"action": "forget_fact"}, {"ok": True})
    assert not list(tmp_path.iterdir()), "a refused write and a write that is no setting leave no line"
    dashboard.note_setting("/api/ladder", {"klass": "notes", "rung": "draft"}, {"ok": True})
    dashboard.note_setting("/api/route", {"route": "plan"}, {"ok": True})
    changes = dashboard.switchboard_data()["changes"]
    assert [c["what"] for c in changes] == ["Paid by: switched to plan",
                                            "What they may do: notes moved to draft"]
    assert all(c["by"] == "you" for c in changes)


def test_a_folders_size_is_summed_once_a_minute_not_on_every_poll(tmp_path, monkeypatch):
    folder = tmp_path / "traces"
    folder.mkdir()
    (folder / "a.jsonl").write_text("0123456789", encoding="utf-8")
    clock = [1000.0]
    monkeypatch.setattr(switchboard.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(switchboard, "_FOLDER_SIZES", {})
    assert switchboard._folder_bytes(folder) == 10
    (folder / "b.jsonl").write_text("01234", encoding="utf-8")
    clock[0] += switchboard.FOLDER_TTL - 1
    assert switchboard._folder_bytes(folder) == 10, "the kept sum is reused inside the minute"
    clock[0] += 2
    assert switchboard._folder_bytes(folder) == 15


def test_a_change_list_that_cannot_be_reached_does_not_fail_the_write(monkeypatch):
    def broken():
        raise RuntimeError("no settings")

    monkeypatch.setattr(dashboard, "load_settings", broken)
    run = dashboard.noting("/api/route", lambda payload: {"ok": True})
    assert run({"route": "plan"}) == {"ok": True}


def test_each_settings_route_has_its_sentence_and_no_other_route_has_one():
    assert dashboard.setting_change("/api/pin", {"action": "pin", "provider": "p", "model": "m"}) \
        == "Models: pin p:m"
    assert dashboard.setting_change("/api/settings", {"experimental": "", "graph_workflows": "1"}) \
        == "Behaviour: experimental tools turned off, graph workflows turned on"
    assert dashboard.setting_change("/api/settings", {}) is None
    assert dashboard.setting_change("/api/chat", {"message": "made-up words"}) is None


def test_the_four_settings_routes_note_their_change_after_they_answer(tmp_path, monkeypatch):
    _quiet(monkeypatch, tmp_path)
    source = _source()
    for path in ("/api/ladder", "/api/route", "/api/settings", "/api/pin"):
        assert f'"{path}": noting("{path}", ' in source, path
    assert source.count("noting(\"") == 4, "no other route writes to the change list"
    answers = iter([{"ok": False, "error": "refused"}, {"ok": True}])
    run = dashboard.noting("/api/route", lambda payload: next(answers))
    assert run({"route": "api"}) == {"ok": False, "error": "refused"}
    assert not list(tmp_path.iterdir())
    assert run({"route": "api"}) == {"ok": True}
    assert dashboard.switchboard_data()["changes"][0]["what"] == "Paid by: switched to api"
