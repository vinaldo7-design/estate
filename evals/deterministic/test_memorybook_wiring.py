"""The Memory page is wired into the Estate's shell (decision 0092).

The page's data and script each have their own eval file
(test_memorybook_data.py, test_memorybook_page.py). This one checks what joins
them: the tab, the rail, the load order, the route and its query, that the
script reads every panel the server sends, that the store sizes are the Graph
page's own, and that the old Memory page is still reachable at its address.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from estate import db
from estate.memory.semantic.store import SqliteFactStore
from estate.ops import dashboard, memorybook, wiring

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
PANELS = {"now", "stores", "kept", "unused_30d", "events", "store", "q", "entries", "entry",
          "sorting", "sources", "used_week", "needs"}
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=UTC)


def _index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


def _view(name: str) -> str:
    return (STATIC / "views" / name).read_text(encoding="utf-8")


def _made_up_home(home: Path) -> int:
    """A home with one made-up fact; its id."""
    conn = db.connect(home)
    try:
        return SqliteFactStore(conn).write("a made-up subject", "A made-up fact.")["id"]
    finally:
        conn.close()


def test_the_memory_tab_opens_the_new_page():
    html = _index()
    assert '<a href="#memorybook" data-tab="memory">Memory</a>' in html
    assert re.search(r'<a href="#memorybook" data-v="memorybook"[^>]*aria-label="Memory"[^>]*'
                     r'data-tab="memory"', html)
    assert re.search(r"^VIEWS\.memorybook = lgView\(", _view("memorybook.js"), re.MULTILINE)


def test_the_old_memory_page_stays_on_the_rail_at_its_own_address():
    html = _index()
    old = (STATIC / "js" / "views.js").read_text(encoding="utf-8")
    assert re.search(r'<a href="#memory" data-v="memory"[^>]*aria-label="Memory pillars"[^>]*'
                     r'data-tab="memory"', html)
    # the old page was not moved or renamed, so its sub-pages and links still work
    assert re.search(r"^  memory\(d, ?\w+\)\{", old, re.MULTILINE)
    # its count of memories stayed with it
    assert html.count('id="n-mem"') == 1
    assert re.search(r'data-v="memory"[^>]*>.*?id="n-mem"', html)
    # every other page of the tab is still listed
    for name in ("database", "people", "alfred", "ledger"):
        assert re.search(rf'data-v="{name}"[^>]*data-tab="memory"', html), name


def test_main_js_leaves_the_new_page_to_draw_itself():
    kit = _view("kit.js")
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"memorybook"' in line
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    assert 'memorybook:"Memory ' in main and 'memory:"Memory pillars ' in main


def test_the_page_is_loaded_after_the_kit_and_before_main():
    html = _index()
    assert 'href="/static/views/memorybook.css"' in html
    kit, old, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/js/views.js", "/static/views/memorybook.js",
        "/static/js/main.js"))
    assert old < kit < page < main


def test_the_route_answers_on_an_empty_home_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    out = json.loads(json.dumps(dashboard.memorybook_data(), default=str))
    assert set(out) == PANELS
    assert out["store"] == "facts" and out["entry"] is None and out["sorting"] is None
    assert out["stores"]["aside"]["count"] is None
    assert not list(tmp_path.iterdir()), "the read must not write to the home"
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path == "/api/memorybook" or self.path.startswith("/api/memorybook?")' in source


def test_the_route_passes_the_store_the_search_and_the_entry(tmp_path, monkeypatch):
    fact = _made_up_home(tmp_path)
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    out = dashboard.memorybook_data("facts", "made-up", f"facts:{fact}")
    assert out["q"] == "made-up" and out["entries"]["total"] == 1
    assert out["entry"]["id"] == f"facts:{fact}" and out["entry"]["can"] == ["edit", "forget"]
    assert dashboard.memorybook_data("facts", "no such words")["entries"]["total"] == 0
    assert dashboard.memorybook_data("no such store")["store"] == "facts"


def test_the_script_reads_every_panel_the_server_sends(tmp_path):
    """The slices were built apart from one written shape."""
    _made_up_home(tmp_path)
    out = memorybook.payload(tmp_path, now=NOW, repo=tmp_path)
    assert set(out) == PANELS
    script = _view("memorybook.js")
    for panel in PANELS - {"q"}:   # q is sent and never read back
        assert re.search(rf"\.{panel}\b", script), f"the page never reads {panel}"
    # every field of an entry is read as entry.<key>; its store is in its id
    reads = set(re.findall(r"\bentry\.(\w+)", script))
    assert reads == set(out["entry"]) - {"store"}, sorted(reads ^ set(out["entry"]))
    # the page sends the three query names the route reads, and no other
    assert set(re.findall(r'"(\w+)="', script)) | set(re.findall(r"[?&](\w+)=", script)) \
        == {"store", "q", "entry"}


def test_the_store_sizes_are_the_graph_pages_own(tmp_path):
    _made_up_home(tmp_path)
    book = memorybook.payload(tmp_path, now=NOW, repo=tmp_path)["stores"]
    graph = wiring.payload(tmp_path, now=NOW, repo=tmp_path)["stores"]
    assert {s["key"]: s["count"] for s in book["alfred"]} == graph["alfred"]
    assert {s["key"]: s["count"] for s in book["fox"]} == graph["fox"]
    assert graph["alfred"]["facts"] == 1


def test_the_writes_go_to_routes_that_already_exist():
    script = _view("memorybook.js")
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    for action in ("correct_fact", "forget_fact", "confirm_pending", "reject_pending"):
        assert action in script and f'"{action}"' in source, action
    for path in ("/api/self/lesson/confirm", "/api/self/lesson/retire"):
        assert path in script and f'"{path}"' in source, path
