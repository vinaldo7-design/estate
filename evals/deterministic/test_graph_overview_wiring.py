"""The Graph and Overview pages are wired into the Estate's shell (decision 0091).

Each page's data and script has its own eval file (test_wiring_data.py,
test_wiring_page.py, test_rooms_data.py, test_rooms_page.py). This one checks
what joins them: the tabs, the rail, the load order, the two routes, that each
script reads only keys its server sends, that the two pages agree on the
figures they share, and that the old Overview and Graph pages are still
reachable, as Harness and Workflows.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from estate import db
from estate.ops import dashboard, rooms, wiring
from estate.runtime import jobs

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
WIRING_PANELS = {"now", "flow", "gate", "counts", "stores", "health"}
FLOW_KEYS = {"messages", "turns", "to_alfred", "to_fox", "alfred_asked_fox"}
COUNT_KEYS = {"asked", "waiting", "merge_asks", "merges", "jobs_today", "queued", "chats_saved",
              "fox_tools"}
STORE_KEYS = {"alfred": {"who", "facts", "events", "skills"},
              "fox": {"lessons", "recipes", "decisions", "journal"}}
HEALTH_KEYS = {"facts", "replaced", "unused_30d", "lessons", "recipes", "waiting"}
ROOMS_PANELS = {"now", "estate", "rooms", "today"}
ROOM_KEYS = {"name", "group", "who", "facts", "visits", "seconds"}
TODAY_KEYS = {"turns", "jobs", "asked", "up_since", "records"}
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=UTC)


def _index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


def _view(name: str) -> str:
    return (STATIC / "views" / name).read_text(encoding="utf-8")


def _old() -> str:
    return (STATIC / "js" / "views.js").read_text(encoding="utf-8")


def _made_up_home(home: Path) -> None:
    """A home with a job board, one made-up job and one made-up turn of today."""
    conn = db.connect(home)
    try:
        jobs.ensure(conn)
        job = jobs.create(conn, "A made-up job.")
        # dated at NOW, not the wall clock, so "today" agrees in any time zone
        stamp = NOW.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE jobs SET created_at = ?, updated_at = ? WHERE id = ?", (stamp, stamp, job))
        conn.commit()
    finally:
        conn.close()
    stamp = NOW.isoformat()
    trace = home / "traces" / (NOW.astimezone().strftime("%Y-%m-%d") + ".jsonl")
    trace.parent.mkdir(parents=True, exist_ok=True)
    events = [{"type": "turn_start", "turn_id": "t_made_up", "ts": stamp, "agent": "alfred",
               "user_message": "A made-up question."},
              {"type": "turn_end", "turn_id": "t_made_up", "ts": stamp, "agent": "alfred",
               "reply": "A made-up answer."}]
    trace.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def test_the_two_tabs_open_the_new_pages():
    html = _index()
    assert '<a href="#overview" data-tab="overview">Overview</a>' in html
    assert '<a href="#graph" data-tab="graph">Graph</a>' in html
    assert re.search(r'<a href="#overview" data-v="overview"[^>]*data-tab="overview"', html)
    assert re.search(r'<a href="#graph" data-v="graph"[^>]*data-tab="graph"', html)
    assert re.search(r"^VIEWS\.graph = lgView\(", _view("wiring.js"), re.MULTILINE)
    assert re.search(r"^VIEWS\.overview = lgView\(", _view("rooms.js"), re.MULTILINE)


def test_the_old_pages_stay_on_the_rail_at_new_addresses():
    html, old = _index(), _old()
    assert re.search(r'<a href="#harness" data-v="harness"[^>]*data-tab="overview"', html)
    assert re.search(r'<a href="#workflows" data-v="workflows"[^>]*data-tab="graph"', html)
    assert re.search(r'<a href="#interchange" data-v="interchange"[^>]*data-tab="graph"', html)
    # the old pages answer to their new names only
    assert re.search(r"^  harness\(d\)\{", old, re.MULTILINE)
    assert re.search(r"^  workflows\(d\)\{", old, re.MULTILINE)
    assert not re.search(r"^  (overview|graph)\(d\)\{", old, re.MULTILINE)
    # the count of graph turns moved with the page it counts
    assert html.count('id="n-graph"') == 1
    assert re.search(r'data-v="workflows"[^>]*>.*?id="n-graph"', html)
    # links that meant the old Graph page point at Workflows
    for name in ("js/graph.js", "js/views.js", "views/alfred.js"):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert '"#graph"' not in text and "hash='graph'" not in text, name


def test_main_js_keeps_the_old_pages_still_and_leaves_the_new_ones_alone():
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    assert 'if (view === "harness" || view === "workflows"){' in main
    assert 'const view = VIEWS[v] ? v : "overview";' in main
    # the picked room's highlight must outrank the page's plain button rule
    # (two classes beat ".rm-page button", one class and one element)
    assert ".rm-page .rm-on{" in _view("rooms.css")
    kit = _view("kit.js")
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"graph"' in line and '"overview"' in line


def test_the_pages_are_loaded_after_the_kit_and_before_main():
    html = _index()
    assert 'href="/static/views/wiring.css"' in html and 'href="/static/views/rooms.css"' in html
    kit, old, small, graph, large, overview, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/js/views.js", "/static/views/command-estate.js",
        "/static/views/wiring.js", "/static/views/rooms-estate.js", "/static/views/rooms.js",
        "/static/js/main.js"))
    # the old views first, so the new pages take #graph and #overview from them
    assert old < kit < small < graph < main
    # the large canvas borrows the label placing of the small one, and the page mounts it
    assert small < large < overview < main


def test_the_routes_answer_on_an_empty_home_and_write_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    graph = json.loads(json.dumps(dashboard.wiring_data(), default=str))
    assert set(graph) == WIRING_PANELS
    assert graph["flow"] is None and graph["gate"] is None and graph["health"] is None
    assert all(value is None for value in graph["counts"].values())
    overview = json.loads(json.dumps(dashboard.rooms_data(), default=str))
    assert set(overview) == ROOMS_PANELS
    assert len(overview["rooms"]) == 13
    assert all(room["visits"] is None and room["facts"] == [] for room in overview["rooms"])
    assert not list(tmp_path.iterdir()), "the reads must not write to the home"
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path == "/api/wiring"' in source and 'self.path == "/api/rooms"' in source


def test_the_graph_script_reads_only_what_the_server_sends(tmp_path):
    """The slices were built apart from one written shape. Every panel the
    server sends is read by the script, and every key the script reads is one
    the server really sends."""
    _made_up_home(tmp_path)
    out = wiring.payload(tmp_path, now=NOW, repo=tmp_path)
    assert set(out) == WIRING_PANELS
    assert set(out["flow"]) == FLOW_KEYS and set(out["counts"]) == COUNT_KEYS
    assert {who: set(cells) for who, cells in out["stores"].items()} == STORE_KEYS
    assert set(out["health"]) == HEALTH_KEYS
    script = _view("wiring.js")
    for panel in WIRING_PANELS - {"now"}:
        assert re.search(rf"\bd\.{panel}\b", script), f"the page never reads {panel}"
    for name, keys in (("flow", FLOW_KEYS), ("counts", COUNT_KEYS), ("health", HEALTH_KEYS),
                       ("gate", {"looked", "skipped"})):
        reads = set(re.findall(rf"\b{name}\.(\w+)", script))
        assert reads == keys, f"{name}: {sorted(reads ^ keys)}"
    for who, cells in STORE_KEYS.items():
        assert re.search(rf"\bstores\.{who}\b", script)
        for cell in cells:
            assert re.search(rf"""["']?{cell}["']?""", script), f"no cell for {who}.{cell}"


def test_the_overview_script_reads_only_what_the_server_sends(tmp_path):
    _made_up_home(tmp_path)
    out = rooms.payload(tmp_path, now=NOW, started=NOW)
    assert set(out) == ROOMS_PANELS
    assert all(set(room) == ROOM_KEYS for room in out["rooms"])
    assert set(out["today"]) == TODAY_KEYS and set(out["today"]["records"]) == {"tables", "bytes"}
    assert set(out["estate"]) == {"rooms", "agents", "sparks", "waiting"}
    script = _view("rooms.js")
    for panel in ROOMS_PANELS:
        assert re.search(rf"\bd\.{panel}\b", script), f"the page never reads {panel}"
    reads = set(re.findall(r"\b(?:r|room)\.(\w+)", script))
    assert reads == ROOM_KEYS, sorted(reads ^ ROOM_KEYS)
    assert set(re.findall(r"\btoday\.(\w+)", script)) == TODAY_KEYS
    assert set(re.findall(r"\brec\.(\w+)", script)) == {"tables", "bytes"}
    # every room the server names has its description, and the canvas knows where it stands
    canvas = _view("rooms-estate.js")
    for name, _group in rooms.ROOMS:
        assert f'"{name}"' in script, f"no description for {name}"
        assert f'"{name}"' in canvas, f"the canvas has no place for {name}"


def test_the_two_pages_agree_on_the_figures_they_share(tmp_path):
    _made_up_home(tmp_path)
    graph = wiring.payload(tmp_path, now=NOW, repo=tmp_path)
    overview = rooms.payload(tmp_path, now=NOW)
    assert overview["today"]["turns"] == graph["flow"]["turns"] == 1
    assert overview["today"]["jobs"] == graph["counts"]["jobs_today"] == 1
    assert overview["today"]["asked"] == graph["counts"]["asked"]
    facts = {room["name"]: {f["k"]: f["v"] for f in room["facts"]} for room in overview["rooms"]}
    assert facts["Job board"]["Jobs today"] == "1"
    assert facts["Logbook"]["Turns today"] == "1"
    # one definition of each: the Overview's counts are the Graph's
    source = (ROOT / "estate" / "ops" / "rooms.py").read_text(encoding="utf-8")
    assert "wiring._counts(home, None, now)" in source
