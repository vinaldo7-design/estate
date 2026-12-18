"""The Estate in depth, step 1 of 5: the shell's wiring (decision 0145).

Each room has an address and a data route, the top bar lists the four rooms
after the seven tabs, and the page that is open lights its room.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.ops import dashboard, indepth

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
ROOMS = ["manor", "wing", "library", "precinct"]
LABELS = ["The Manor", "The Wing", "The Library", "The Precinct"]


def _index() -> str:
    return (STATIC / "index.html").read_text()


def _estate_css() -> str:
    return re.sub(r"/\*.*?\*/", "", (STATIC / "design" / "estate.css").read_text(), flags=re.DOTALL)


class _Fake:
    """Stands in for the handler: keeps what _indepth_get sends."""

    def __init__(self, path: str):
        self.path = path
        self.status = None
        self.headers = {}
        self.body = None

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.headers[name] = value

    def end_headers(self):
        pass

    def _send(self, body, ctype, **_):
        self.status, self.body, self.headers["Content-Type"] = 200, body, ctype

    def _status_json(self, status, body):
        self.status, self.body = status, body


def _get(path: str) -> _Fake:
    fake = _Fake(path)
    dashboard.Handler._indepth_get(fake)
    return fake


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    return tmp_path


def test_the_rooms_are_the_same_four_everywhere():
    assert list(indepth.ROOMS) == ROOMS
    js = (STATIC / "views" / "estate.js").read_text()
    assert 'const EST_ROOMS = ["manor", "wing", "library", "precinct"];' in js


@pytest.mark.parametrize("room", ROOMS)
def test_each_room_has_a_data_route(room, _home):
    got = _get(f"/api/indepth/{room}")
    assert got.status == 200 and got.headers["Content-Type"] == "application/json"
    frame = json.loads(got.body)
    assert frame["room"] == room and len(frame["sections"]) == 7
    assert all(s["value"] is None for s in frame["sections"]), "step 1 holds no figure"
    assert list(_home.iterdir()) == [], "the route writes nothing"


def test_the_precinct_route_takes_a_pick(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "indepth_data", lambda room, pick="": seen.append((room, pick)) or {"room": room})
    for path, pick in (("/api/indepth/precinct?pick=review%3A7", "review:7"), ("/api/indepth/precinct?", ""),
                       ("/api/indepth/precinct", "")):
        got = _get(path)
        assert got.status == 200 and json.loads(got.body) == {"room": "precinct"}
        assert seen.pop() == ("precinct", pick)
    # a room that does not exist takes no query
    assert _get("/api/indepth/cave?pick=x").status == 404 and seen == []


def test_the_library_route_takes_a_pick(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "indepth_data", lambda room, pick="": seen.append((room, pick)) or {"room": room})
    for path, pick in (("/api/indepth/library?pick=41", "41"), ("/api/indepth/library?", ""),
                       ("/api/indepth/library", "")):
        got = _get(path)
        assert got.status == 200 and json.loads(got.body) == {"room": "library"}
        assert seen.pop() == ("library", pick)


def test_the_wing_route_takes_a_pick(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "indepth_data", lambda room, pick="": seen.append((room, pick)) or {"room": room})
    for path, pick in (("/api/indepth/wing?pick=12", "12"), ("/api/indepth/wing?", ""),
                       ("/api/indepth/wing", "")):
        got = _get(path)
        assert got.status == 200 and json.loads(got.body) == {"room": "wing"}
        assert seen.pop() == ("wing", pick)


def test_the_manor_route_takes_a_pick(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "indepth_data", lambda room, pick="": seen.append((room, pick)) or {"room": room})
    for path, pick in (("/api/indepth/manor?pick=t-1210-0657", "t-1210-0657"), ("/api/indepth/manor?", ""),
                       ("/api/indepth/manor", "")):
        got = _get(path)
        assert got.status == 200 and json.loads(got.body) == {"room": "manor"}
        assert seen.pop() == ("manor", pick)


def test_the_precinct_route_with_a_pick_writes_nothing(_home):
    for room in ("precinct", "wing", "manor", "library"):
        frame = json.loads(_get(f"/api/indepth/{room}?pick=nothing").body)
        assert frame["room"] == room and frame["picker"]["options"] == []
    assert list(_home.iterdir()) == []


def test_the_page_loads_the_precincts_sheets_and_scripts_after_the_shell():
    html = _index()
    rooms = ("indepth-precinct", "indepth-precinct-works", "indepth-wing", "indepth-wing-works",
             "indepth-manor", "indepth-manor-works", "indepth-library", "indepth-library-works")
    for name in rooms:
        assert f'<link rel="stylesheet" href="/static/views/{name}.css">' in html
    order = [html.index(f'src="/static/views/{n}.js"') for n in ("indepth", *rooms, "estate")]
    assert order == sorted(order), "a room's script calls indDraw, so the shell comes first"
    sheets = [html.index(f'href="/static/views/{n}.css"') for n in ("indepth", *rooms)]
    assert sheets == sorted(sheets)


@pytest.mark.parametrize("room", ROOMS)
def test_each_room_has_an_address_that_opens_its_page(room):
    got = _get(f"/estate/{room}/in-depth")
    assert got.status == 302 and got.headers["Location"] == f"/#indepth/{room}"


@pytest.mark.parametrize("path", ["/api/indepth/cave", "/api/indepth/", "/estate/cave/in-depth", "/estate/manor"])
def test_an_unknown_room_is_a_json_404(path):
    got = _get(path)
    assert got.status == 404 and got.body["ok"] is False


def test_do_get_sends_both_prefixes_to_the_branch():
    src = (ROOT / "estate" / "ops" / "dashboard.py").read_text()
    assert 'elif self.path.startswith(("/api/indepth/", "/estate/")):\n            self._indepth_get()' in src


def test_the_page_loads_the_tokens_the_styles_and_the_view():
    html = _index()
    for href in ("/static/design/room-tokens.css", "/static/views/indepth.css"):
        assert f'<link rel="stylesheet" href="{href}">' in html
    kit = html.index('src="/static/views/kit.js"')
    view = html.index('src="/static/views/indepth.js"')
    assert kit < view < html.index('src="/static/views/estate.js"') < html.index('src="/static/js/main.js"')


def test_the_bar_lists_the_four_rooms_after_the_tabs():
    html = _index()
    top = html[html.index('<header id="estate-top"'):html.index("</header>")]
    assert top.index('id="estate-tabs"') < top.index('id="estate-rooms"') < top.index('id="estate-agents"')
    nav = re.search(r'<nav class="est-rooms" id="estate-rooms" aria-label="Rooms">(.*?)</nav>', top, re.DOTALL).group(1)
    # decision 0200: a room link opens its command centre, which links to in depth
    links = re.findall(r'<a href="#centre/(\w+)" data-room="(\w+)">(<svg class="est-disc".*?</svg>)([^<]+)</a>', nav, re.DOTALL)
    assert [(a, b) for a, b, _, _ in links] == [(r, r) for r in ROOMS]
    assert [label for *_, label in links] == LABELS
    assert nav.count("<a ") == 4 and "data-tab" not in nav
    for _, _, disc, _ in links:
        assert 'aria-hidden="true"' in disc and "est-disc-ground" in disc and "est-disc-mark" in disc
        assert "fill=" not in disc and "stroke=" not in disc, "a disc's colours come from the tokens"


def test_the_open_room_is_lit_and_no_tab_is():
    js = (STATIC / "views" / "estate.js").read_text()
    assert 'if (view !== "indepth" && view !== "centre") return "";' in js
    assert 'return EST_ROOMS.includes(sub) ? sub : "manor";' in js
    assert "document.body.dataset.room = room;" in js
    assert 'estLight("#estate-tabs a", a => !room && a.dataset.tab === tab);' in js
    assert 'estLight("#estate-rooms a", a => a.dataset.room === room);' in js
    assert "document.body.dataset.tab === tab && document.body.dataset.room === room" in js


def test_the_open_room_takes_its_agents_colour_from_the_tokens():
    css = _estate_css().replace(" ", "")
    assert '.est-roomsa[aria-current]{color:var(--room-white)' in css
    for room in ("manor", "wing", "library"):
        assert f'.est-roomsa[data-room="{room}"][aria-current]{{background:var(--room-{room}-fill)' in css
    assert ('.est-roomsa[data-room="precinct"][aria-current]{background:'
            "linear-gradient(var(--room-precinct-fill-from),var(--room-precinct-fill-to))}") in css
    for room in ROOMS:
        assert f'.est-roomsa[data-room="{room}"].est-disc-mark{{fill:var(--room-disc-{room})}}' in css
    tokens = (STATIC / "design" / "room-tokens.css").read_text()
    for name in set(re.findall(r"var\((--room-[\w-]+)\)", css)):
        assert f"{name}:" in tokens, f"{name} is not a room token"


def test_the_rooms_fit_a_narrow_bar_and_hide_on_first_run():
    css = _estate_css().replace(" ", "")
    rooms = re.search(r"\.est-rooms\{([^}]*)\}", css).group(1)
    assert "overflow-x:auto" in rooms and "min-width:0" in rooms
    assert ".est-top.est-agents{flex-shrink:9}" in css, "the agents' box gives way before the rooms"
    assert "body.first-run.est-rooms{visibility:hidden}" in css


def test_the_page_is_self_drawn_and_has_a_title():
    kit = (STATIC / "views" / "kit.js").read_text()
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"indepth"' in line
    main = (STATIC / "js" / "main.js").read_text()
    assert 'indepth:"In depth ' in main
