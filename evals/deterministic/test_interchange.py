"""DETERMINISTIC EVAL -- the Interchange map is derived, complete and stable.

`estate/ops/interchange.py` reads each turn's path through the harness from
the trace. These checks pin four promises (docs/interchange.md):

1. A turn's signature is a function of its trace: the recorded fixture turns
   have fixed signatures, and one scripted turn per route family of the
   census reaches the stations the code says it reaches.
2. Nothing is dropped. Every turn is on a line or in "other", every event is
   placed or deliberately not, and a tool or event the module has never seen
   becomes a station.
3. A station never moves when traffic changes, and lines are drawn from
   horizontal, vertical and 45-degree segments that never overlap.
4. A component that exists and carries no line is still on the map, with the
   reason: off (and the flag), stub, or unused.
"""

from __future__ import annotations

import math
import re
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import pytest

from estate.ops import interchange as ic
from evals import interchange_turns as turns
from evals.helpers import ScriptedClient, make_alfred
from evals.interchange_turns import NOW, route, write_raw, write_turns

ROOT = Path(__file__).resolve().parents[2]
ALL_ON = {name: True for name in (
    "ESTATE_GRAPH_WORKFLOWS", "ESTATE_SLOT_GATE", "ESTATE_EXPERIMENTAL", "ESTATE_APPLE_TOOLS",
    "ESTATE_GH_TOOL", "ESTATE_GOOGLE_CALENDAR", "ESTATE_CONTEXT_MANIFEST", "google_connected",
    "shared_memory", "hosted_store")}
ORIENTATIONS = ("landscape", "portrait")


def _payload(home, window="all", flags=None, **kwargs) -> dict:
    return ic.payload(home, window=window, flags=ALL_ON if flags is None else flags, now=NOW, **kwargs)


def _station(data: dict, station: str) -> dict:
    return next(s for s in data["stations"] if s["id"] == station)


def _line(data: dict, key: str) -> dict:
    return next(line for line in data["lines"] if line["key"] == key)


# One spec per route. The counts make ten routes of three turns or more, so
# the eight-line cap and the "other" line both have something to do.
RESEARCH = [{"tool": "shared_memory_memory_search", "source": "shared_memory", "read_first": True},
            {"tool": "treg_call", "source": "treg"},
            {"tool": "shared_memory_memory_remember", "source": "shared_memory"}]
BUSY = (
    route(12, gate="retrieve", skills=[])
    + route(10, gate="skip", skills=[], tools=["save_note"])
    + route(9, gate="skip", skills=["weekly-brief"], tools=["search_web"])
    + route(8, gate="retrieve", skills=[], tools=["create_event"])
    + route(7, triage="quick")
    + route(6, gate="skip", skills=[], tools=["search_web", "send_message"])
    + route(5, triage="full", gate="skip", skills=[], tools=["list_events"])
    + route(4, gate="retrieve", skills=["research-report"], tools=RESEARCH,
            before_end=[{"type": "report", "title": "Report", "memory_id": "m1"}])
    + route(3, gate="skip", skills=[], tools=["manage_memory"])
    + route(3, gate="skip", skills=[], tools=["update_soul"])
    + route(1, gate="skip", skills=[], tools=["search_web"], exit="limit")
    + route(1, gate="skip", skills=[], tools=["run_command"], exit="unfinished")
    + route(1, gate="skip", skills=[])
)
BUSY_ON_LINES = 12 + 10 + 9 + 8 + 7 + 6 + 5 + 4


@pytest.fixture
def busy(tmp_path) -> Path:
    home = tmp_path / "busy"
    write_turns(home, BUSY, start=NOW - timedelta(days=2))    # 70 turns, done two days ago
    return home


# ---------------------------------------------------------------------------
# 1. Signatures
# ---------------------------------------------------------------------------

FIXTURE_SIGNATURES = {
    "2026-10-02-leadsforge-free-preview.jsonl": "- | retrieve | - | mcp:treg>mcp:shared_memory | no_tool_call",
    "2026-10-05-0217-two-saves.jsonl": "- | - | - | mcp:shared_memory>mcp:treg | no_tool_call",
    "2026-10-05-0323-funding-research.jsonl": "- | - | - | mcp:shared_memory>mcp:treg | no_tool_call",
    "2026-10-05-0417-recall.jsonl": "- | retrieve | - | mcp:shared_memory | no_tool_call",
    "2026-10-05-0428-ai-visibility.jsonl": "- | - | - | mcp:treg | no_tool_call",
    "2026-10-05-0430-audience-brief.jsonl": "- | - | - | mcp:treg | no_tool_call",
    "2026-10-05-0545-audience-rerun.jsonl": "- | - | - | mcp:treg | no_tool_call",
    "2026-10-05-1012-no-report-asked.jsonl": "- | - | - | mcp:treg | no_tool_call",
    "2026-10-05-rehearsal-zero-claim.jsonl": "- | retrieve | - | mcp:shared_memory>mcp:treg | no_tool_call",
    "over-budget.jsonl": "- | - | - | - | no_tool_call",
    "silent-failure.jsonl": "- | - | - | search_web | no_tool_call",
    "two-reports.jsonl": "- | - | - | - | no_tool_call",
}


def test_every_fixture_turn_is_pinned():
    assert {p.name for p in turns.FIXTURES.glob("*.jsonl")} == set(FIXTURE_SIGNATURES)


@pytest.mark.parametrize("name", sorted(FIXTURE_SIGNATURES))
def test_a_fixture_turn_has_its_signature(tmp_path, name):
    data = _payload(turns.fixture_home(tmp_path, (name,)))
    (turn,) = data["turns"]
    assert turn["signature"]["key"] == FIXTURE_SIGNATURES[name]
    assert turn["signature"]["key"] == ic.signature_key(turn["signature"])


def test_the_fixtures_form_one_line_and_every_turn_is_counted(tmp_path):
    data = _payload(turns.fixture_home(tmp_path))
    acct = data["accounting"]
    assert acct["turns"] == 12 and acct["routes"] == 7 and acct["largest_route"] == 4
    (line,) = data["lines"]
    assert line["key"] == "- | - | - | mcp:treg | no_tool_call" and line["turns"] == 4
    assert acct["on_lines"] == 4 and acct["other"] == 8 == data["other"]["turns"]


def test_mcp_tools_share_one_station_per_server(tmp_path):
    """Nine treg calls and two Shared Memory calls are two stations, and the
    turn keeps the exact tool names for a charter's allowed list."""
    data = _payload(turns.fixture_home(tmp_path, ("2026-10-05-0217-two-saves.jsonl",)))
    (turn,) = data["turns"]
    assert turn["signature"]["tools"] == ["mcp:shared_memory", "mcp:treg"]
    assert turn["tools"] == ["shared_memory_memory_search", "treg_call",
                             "shared_memory_memory_remember"]
    treg = _station(data, "mcp:treg")
    assert treg["kind"] == "tool" and treg["calls"] == 9 and treg["tools"] == ["treg_call"]
    assert ic.tool_station("treg_call", "treg") == "mcp:treg"
    assert ic.tool_station("notion_search", "mcp:notion") == "mcp:notion"
    assert ic.tool_station("save_note", "local") == ic.tool_station("save_note", None) == "save_note"


def test_a_full_triage_is_left_out_and_a_quick_one_is_kept(tmp_path):
    home = tmp_path / "home"
    write_turns(home, [{"id": "t_full", "triage": "full", "gate": "skip"},
                       {"id": "t_plain", "gate": "skip"},
                       {"id": "t_quick", "triage": "quick"}])
    by_id = {t["turn_id"]: t["signature"] for t in _payload(home)["turns"]}
    assert by_id["t_full"]["key"] == by_id["t_plain"]["key"] == "- | skip | - | - | no_tool_call"
    # the raw route stays in the answer, so a stricter rule can be recomputed
    assert by_id["t_full"]["triage"] == "full" and by_id["t_plain"]["triage"] is None
    assert by_id["t_quick"]["key"] == "quick | - | - | - | quick_reply"
    assert by_id["t_quick"]["triage"] == "quick"


def test_the_raw_triage_route_of_a_recorded_turn_is_kept(tmp_path):
    data = _payload(turns.fixture_home(tmp_path, ("2026-10-02-leadsforge-free-preview.jsonl",)))
    assert data["turns"][0]["signature"]["triage"] == "full"
    assert "triage" in data["turns"][0]["order"]


def test_tools_are_listed_in_order_of_first_use_with_repeats_collapsed(tmp_path):
    home = tmp_path / "home"
    write_turns(home, [{"gate": "skip", "skills": ["b-skill", "a-skill"], "tools": ["search_web", "search_web", "save_note", "search_web"]}])
    (turn,) = _payload(home)["turns"]
    assert turn["signature"]["key"] == "- | skip | a-skill,b-skill | search_web>save_note | no_tool_call"
    assert ic.signature_key({}) == "- | - | - | - | unknown"


# ---------------------------------------------------------------------------
# 2. Lines: the threshold, the cap, the letters, the window
# ---------------------------------------------------------------------------


def test_a_route_needs_three_turns_to_be_a_line(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(2, gate="retrieve"))
    data = _payload(home)
    assert data["line_min_turns"] == ic.LINE_MIN_TURNS == 3
    assert data["lines"] == [] and data["other"]["turns"] == 2
    assert data["accounting"]["largest_route"] == 2 and data["accounting"]["on_lines"] == 0
    # with no line, nothing is drawn: the map shows stations and a count
    assert all(layout["lines"] == [] for layout in (data["layout"][o] for o in ORIENTATIONS))
    write_turns(home, route(1, gate="retrieve"))
    data = _payload(home)
    (line,) = data["lines"]
    assert line["turns"] == 3 and data["other"] is None and data["accounting"]["on_lines"] == 3


def test_at_most_eight_lines_are_drawn_and_the_rest_fold_into_other(busy):
    data = _payload(busy)
    acct = data["accounting"]
    assert data["max_lines"] == ic.MAX_LINES == 8 and len(data["lines"]) == 8
    assert [line["turns"] for line in data["lines"]] == [12, 10, 9, 8, 7, 6, 5, 4]
    assert acct["turns"] == len(BUSY) == 70
    assert acct["on_lines"] == BUSY_ON_LINES == sum(line["turns"] for line in data["lines"])
    assert acct["on_lines"] + acct["other"] == acct["turns"]
    assert data["other"]["turns"] == acct["other"] == 70 - BUSY_ON_LINES == 9
    # two routes had three turns and still missed the cap; every route is listed
    assert acct["routes"] == len(data["routes"]) == 13
    assert sum(r["turns"] for r in data["routes"]) == acct["turns"]
    assert sum(1 for r in data["routes"] if r["turns"] >= 3 and not r["drawn"]) == 2
    assert [r["drawn"] for r in data["routes"]] == [True] * 8 + [False] * 5
    # every turn names its line, or "other"
    on = {tid for line in data["lines"] for tid in line["turn_ids"]}
    assert all((t["line"] != "other") == (t["turn_id"] in on) for t in data["turns"])
    assert sorted(line["colour"] for line in data["lines"]) == list(range(1, 9))
    weights = [line["weight"] for line in data["lines"]]
    # a line's weight follows its traffic
    assert weights == sorted(weights, reverse=True) and weights[0] > weights[-1] > 0


def test_the_other_line_is_drawn_only_beside_real_lines(busy):
    data = _payload(busy)
    for orientation in ORIENTATIONS:
        ids = [line["id"] for line in data["layout"][orientation]["lines"]]
        assert ids == [line["id"] for line in data["lines"]] + ["other"]


def test_a_line_stops_where_at_least_half_of_its_turns_did(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(2, gate="skip", skills=[]) + route(2, gate="skip"))   # 2 of 4
    data = _payload(home)
    (line,) = data["lines"]
    assert "skill_matcher" in line["stops"] and line["stop_turns"]["skill_matcher"] == 2
    assert _station(data, "skill_matcher")["state"] == "live"
    write_turns(home, route(1, gate="skip"))                                         # 2 of 5
    data = _payload(home)
    (line,) = data["lines"]
    assert "skill_matcher" not in line["stops"]
    matcher = _station(data, "skill_matcher")
    assert matcher["state"] == "no_line" and matcher["turns"] == 2 and matcher["ghost"] is True


def test_a_line_carries_its_fare(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip", tools=["save_note"]))
    (line,) = _payload(home)["lines"]
    fare = line["fare"]
    # gate call + two loop calls, 1000 tokens in and 50 out each
    assert fare["tokens_in"] == 3000 and fare["tokens_out"] == 150
    assert fare["exits"] == {"no_tool_call": 3}
    assert fare["seconds"] is not None and fare["usd"] is not None
    assert line["tools"] == ["save_note"] and line["tool_stops"] == ["save_note"]
    assert line["charter_ready"] is False


def test_a_route_keeps_its_letter_in_every_window(tmp_path):
    home = tmp_path / "home"
    old = NOW - timedelta(days=20)
    write_turns(home, route(3, gate="retrieve"), start=old)                    # reaches three first
    write_turns(home, route(3, gate="skip", tools=["save_note"]), start=old + timedelta(hours=2))
    write_turns(home, route(3, gate="skip", tools=["save_note"]))              # and again this week
    everything, week = _payload(home, "all"), _payload(home, "7d")
    letters = {line["key"]: line["letter"] for line in everything["lines"]}
    assert letters == {"- | retrieve | - | - | no_tool_call": "A",
                       "- | skip | - | save_note | no_tool_call": "B"}
    (line,) = week["lines"]
    assert line["letter"] == line["id"] == "B" and line["turns"] == 3
    assert [ic._letter(i) for i in (0, 25, 26, 27)] == ["A", "Z", "AA", "AB"]


def test_the_window_filters_turns_by_a_fixed_clock(tmp_path):
    home = tmp_path / "home"
    for days in (1, 10, 40):
        write_turns(home, route(1, gate="skip"), start=NOW - timedelta(days=days))
    counts = {w: _payload(home, w)["accounting"]["turns"] for w in ic.WINDOWS}
    assert counts == {"7d": 1, "30d": 2, "all": 3}
    odd = _payload(home, "fortnight")
    assert odd["window"] == "7d" and odd["accounting"]["turns"] == 1
    assert odd["accounting"]["turns_all_time"] == 3 and odd["windows"] == ["7d", "30d", "all"]


def test_a_home_with_no_turns_still_has_every_station(tmp_path):
    missing = tmp_path / "never-created"
    data = _payload(missing, flags={})
    assert not missing.exists(), "reading the map must not create the home"
    assert data["lines"] == [] and data["other"] is None and data["turns"] == []
    assert data["accounting"]["turns"] == 0 and data["accounting"]["events"] == 0
    fixed = [s[0] for s in ic.BEFORE_TOOLS] + [t[0] for t in ic.TOOLS] + [s[0] for s in ic.AFTER_TOOLS]
    assert [s["id"] for s in data["stations"]] == fixed
    assert all(s["ghost"] for s in data["stations"])
    for orientation in ORIENTATIONS:
        assert set(data["layout"][orientation]["stations"]) == set(fixed)


# ---------------------------------------------------------------------------
# 3. Layout
# ---------------------------------------------------------------------------


def _segments(path) -> list[tuple]:
    return [(a, b) for a, b in pairwise(path)]


def _allowed_angle(a, b) -> bool:
    dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
    return dx < 0.25 or dy < 0.25 or abs(dx - dy) < 0.25      # coordinates are rounded to 0.1


def _overlap(first, second) -> bool:
    """True when two segments lie on one straight line, less than 1.5px apart,
    and share more than a pixel of it."""
    (p1, p2), (q1, q2) = first, second
    length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    other = math.hypot(q2[0] - q1[0], q2[1] - q1[1])
    if length < 1 or other < 1:
        return False
    ux, uy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
    vx, vy = (q2[0] - q1[0]) / other, (q2[1] - q1[1]) / other
    if abs(ux * vy - uy * vx) > 0.01:
        return False
    if abs((q1[0] - p1[0]) * uy - (q1[1] - p1[1]) * ux) > 1.5:
        return False
    along = sorted(((q[0] - p1[0]) * ux + (q[1] - p1[1]) * uy) for q in (q1, q2))
    return min(length, along[1]) - max(0, along[0]) > 1


def _distance(point, segment) -> float:
    (ax, ay), (bx, by) = segment
    length2 = (bx - ax) ** 2 + (by - ay) ** 2
    t = 0 if not length2 else max(0, min(1, ((point[0] - ax) * (bx - ax) + (point[1] - ay) * (by - ay)) / length2))
    return math.hypot(point[0] - (ax + t * (bx - ax)), point[1] - (ay + t * (by - ay)))


def test_the_same_traces_give_the_same_picture(busy):
    assert _payload(busy) == _payload(busy)


def test_added_traffic_moves_no_station(busy):
    """More turns, a tool the module has never seen and an event kind it has
    never seen may add stations. They move none that was already placed."""
    before = _payload(busy)
    write_turns(busy, route(6, gate="skip", skills=[], tools=["weather_lookup"])
                + route(4, gate="retrieve", skills=[], tools=[{"tool": "notion_search", "source": "mcp:notion"}])
                + route(5, gate="skip", skills=[], before_end=[{"type": "handoff", "to": "planner"}])
                + route(9, gate="skip", skills=[], tools=["create_skill"]))
    after = _payload(busy)
    added = {"weather_lookup", "mcp:notion", "event:handoff"}
    assert added <= {s["id"] for s in after["stations"]}
    assert [line["key"] for line in after["lines"]] != [line["key"] for line in before["lines"]]
    for orientation in ORIENTATIONS:
        was, now = before["layout"][orientation], after["layout"][orientation]
        assert set(now["stations"]) - set(was["stations"]) == added
        for station, place in was["stations"].items():
            assert now["stations"][station] == place, f"{orientation}: {station} moved"
            assert now["labels"][station] == was["labels"][station], f"{orientation}: {station}'s label moved"


def test_a_second_new_station_does_not_move_the_first(tmp_path):
    """Stations the traces add are placed in the order they first appear, so
    a later discovery never slides an earlier one along."""
    home = tmp_path / "home"
    write_turns(home, route(1, gate="skip", before_end=[{"type": "handoff"}]),
                start=NOW - timedelta(hours=5))
    first = _payload(home)
    write_turns(home, route(1, gate="skip", tools=["weather_lookup"])
                + route(1, gate="skip", before_end=[{"type": "llm", "kind": "plan", "usage": {}}]))
    second = _payload(home)
    assert {"event:handoff", "weather_lookup", "call:plan"} <= {s["id"] for s in second["stations"]}
    for orientation in ORIENTATIONS:
        for station, place in first["layout"][orientation]["stations"].items():
            assert second["layout"][orientation]["stations"][station] == place, (orientation, station)


@pytest.mark.parametrize("orientation", ORIENTATIONS)
def test_every_segment_is_horizontal_vertical_or_at_45_degrees(busy, orientation):
    layout = _payload(busy)["layout"][orientation]
    assert len(layout["lines"]) == 9
    paths = [line["path"] for line in layout["lines"]] + [layout["rails"]["a"], layout["rails"]["b"]]
    for path in paths:
        for a, b in _segments(path):
            assert _allowed_angle(a, b), f"{orientation}: {a} -> {b}"
    assert all(len(line["path"]) >= 2 for line in layout["lines"])


@pytest.mark.parametrize("orientation", ORIENTATIONS)
def test_nine_lines_run_parallel_and_never_overlap(busy, orientation):
    data = _payload(busy)
    layout = data["layout"][orientation]
    draw = ic.layout_landscape if orientation == "landscape" else ic.layout_portrait
    drawn = data["lines"] + [data["other"]]
    lanes = [line["lane"] for line in layout["lines"]]
    pitch = (ic.LANDSCAPE if orientation == "landscape" else ic.PORTRAIT)["lane"]
    assert len(set(lanes)) == 9 and sorted(lanes) == [(i - 4) * pitch for i in range(9)]
    for line, placed in zip(drawn, layout["lines"], strict=True):
        # alone, a line runs down the middle of the track: its centre path
        (centre,) = draw(data["stations"], [line])["lines"]
        assert centre["lane"] == 0 and len(centre["path"]) == len(placed["path"])
        for (a, b), (c, d) in zip(_segments(centre["path"]), _segments(placed["path"]), strict=True):
            turned = (b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1])
            assert turned > 0, f"{orientation}: line {line['id']} doubles back at {c} -> {d}"
    # every line passes the gateway, each in its own lane
    across = 1 if orientation == "landscape" else 0
    at_gateway = sorted(line["dots"]["gateway"][across] for line in layout["lines"])
    assert all(b - a >= pitch - 0.11 for a, b in pairwise(at_gateway))
    for i, first in enumerate(layout["lines"]):
        for second in layout["lines"][i + 1:]:
            for a in _segments(first["path"]):
                for b in _segments(second["path"]):
                    assert not _overlap(a, b), f"{orientation}: {first['id']} and {second['id']} share {a}"


@pytest.mark.parametrize("orientation", ORIENTATIONS)
def test_every_stop_mark_sits_on_its_own_line(busy, orientation):
    data = _payload(busy)
    layout = data["layout"][orientation]
    draw = ic.layout_landscape if orientation == "landscape" else ic.layout_portrait
    tools = {s["id"] for s in data["stations"] if s["part"] == "tools"}
    for line, placed in zip(data["lines"] + [data["other"]], layout["lines"], strict=True):
        assert set(placed["dots"]) == set(line["stops"])
        (centre,) = draw(data["stations"], [line])["lines"]
        for station, dot in placed["dots"].items():
            nearest = min(_distance(dot, segment) for segment in _segments(placed["path"]))
            assert nearest < 0.3, f"{orientation}: line {line['id']} stop {station} is {nearest}px off its line"
            # the mark stays inside the bundle of lanes at its station. In the
            # wide layout a tool's mark stands on a platform beside the riser,
            # so the track's own point is that far to its right.
            place = layout["stations"][station]
            if orientation == "landscape" and station in tools:
                place = [place[0] + ic.LANDSCAPE["platform"], place[1]]
            assert math.hypot(dot[0] - place[0], dot[1] - place[1]) <= abs(placed["lane"]) * 1.3 + 0.5
            # and down the middle of the track, the line runs through the station itself
            through = min(_distance(place, segment) for segment in _segments(centre["path"]))
            assert through < 0.3, f"{orientation}: line {line['id']} misses {station} by {through}px"


def test_a_line_whose_turns_never_finish_ends_at_its_last_stop(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip", tools=["run_command"], exit="unfinished"))
    data = _payload(home)
    (line,) = data["lines"]
    assert line["stops"][-1] == "run_command" and "reply" not in line["stops"]
    for orientation in ORIENTATIONS:
        (placed,) = data["layout"][orientation]["lines"]
        # the line ends at its last stop's mark: on the riser beside the
        # tool's platform in the wide layout, on the station in the narrow one
        assert placed["path"][-1] == placed["dots"]["run_command"]
        place = data["layout"][orientation]["stations"]["run_command"]
        beside = ic.LANDSCAPE["platform"] if orientation == "landscape" else 0
        assert placed["path"][-1] == [place[0] + beside, place[1]]


def test_landscape_labels_do_not_collide(busy):
    data = _payload(busy)
    labels = data["layout"]["landscape"]["labels"]
    slanted = sorted((v["x"], k) for k, v in labels.items() if v["angle"] == -45)
    flat = sorted((v["y"], k) for k, v in labels.items() if v["angle"] == 0)
    tools = {s["id"] for s in data["stations"] if s["part"] == "tools"}
    assert {k for _, k in flat} == tools and len(slanted) + len(flat) == len(data["stations"])
    # parallel slanted labels: the gap between two baselines is the step times sin 45
    assert all((b[0] - a[0]) * math.sin(math.radians(45)) >= 14 for a, b in pairwise(slanted))
    assert len({labels[k]["y"] for _, k in slanted}) == 1 and all(labels[k]["anchor"] == "start" for _, k in slanted)
    # the tool names are stacked in one column, right-aligned, below the slanted ones
    assert all(b[0] - a[0] >= 14 for a, b in pairwise(flat))
    assert len({labels[k]["x"] for _, k in flat}) == 1 and all(labels[k]["anchor"] == "end" for _, k in flat)
    assert flat[0][0] > labels[slanted[0][1]]["y"] + 14


def test_portrait_labels_are_one_column_that_fits_a_phone(busy):
    layout = _payload(busy)["layout"]["portrait"]
    labels = layout["labels"]
    rows = sorted(v["y"] for v in labels.values())
    assert all(b - a >= 14 for a, b in pairwise(rows))
    assert {v["x"] for v in labels.values()} == {ic.PORTRAIT["label_x"]}
    assert all(v["angle"] == 0 and v["anchor"] == "start" for v in labels.values())
    # the names start to the right of every zone column, and the map is no
    # wider than a 390px phone leaves for it
    assert max(z["x"] + z["w"] for z in layout["zones"]) <= ic.PORTRAIT["label_x"]
    assert layout["width"] == ic.PORTRAIT["width"] <= 358
    # room for 17 characters of the 11px mono face, the longest fixed name
    # the page shows uncut ("mcp:shared_memory")
    assert ic.PORTRAIT["width"] - ic.PORTRAIT["label_x"] >= 17 * 6.7


def test_the_map_names_its_four_fare_zones(busy):
    data = _payload(busy)
    assert [d["id"] for d in data["deciders"]] == list(ic.DECIDERS) == ["code", "decision", "small", "main"]
    for orientation in ORIENTATIONS:
        zones = data["layout"][orientation]["zones"]
        assert [z["id"] for z in zones] == list(ic.DECIDERS) and [z["zone"] for z in zones] == [1, 2, 3, 4]
    spine = {s["id"]: s for s in data["stations"]}
    assert spine["slot_gate"]["decider"] == "decision" and spine["model"]["decider"] == "main"
    assert spine["retrieval_gate"]["zone"] == 3 and spine["search_web"]["zone"] == 1
    assert data["layout"]["landscape_min_width"] == ic.LANDSCAPE["min_width"]


# ---------------------------------------------------------------------------
# 4. Ghost stations
# ---------------------------------------------------------------------------


def test_switched_off_and_unbuilt_stations_say_why(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip"))
    off = {s["id"]: s for s in _payload(home, flags={})["stations"]}
    expect = {"triage": "ESTATE_GRAPH_WORKFLOWS=1", "quick_reply": "ESTATE_GRAPH_WORKFLOWS=1",
              "slot_gate": "ESTATE_SLOT_GATE=jev and TYPESAFE_API_KEY",
              "report": "estate connect shared-memory", "trim": "ESTATE_CONTEXT_MANIFEST=1",
              "run_command": "ESTATE_EXPERIMENTAL=1", "github_read": "ESTATE_GH_TOOL=1",
              **{name: "ESTATE_APPLE_TOOLS=1" for name in
                 ("read_apple_calendar", "read_apple_mail", "create_reminder", "create_note")}}
    for station, flag in expect.items():
        assert (off[station]["state"], off[station]["flag"]) == ("off", flag), station
        assert off[station]["ghost"] is True and off[station]["lines"] == []
    for stub in ic.STUBS:
        assert off[stub]["state"] == "stub" and off[stub]["flag"] == "ESTATE_EXPERIMENTAL=1"
    for unused in ("list_events", "save_note", "send_message", "search_web", "manage_memory",
                   "update_soul", "create_skill", "step_limit", "consolidation"):
        assert (off[unused]["state"], off[unused]["flag"]) == ("unused", None), unused
    for live in ("gateway", "retrieval_gate", "prompt_assembly", "model", "reply"):
        assert off[live]["state"] == "live" and off[live]["ghost"] is False and off[live]["size"] == 1


def test_a_switched_on_station_with_no_traffic_is_unused(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip"))
    on = {s["id"]: s for s in _payload(home, flags=ALL_ON)["stations"]}
    for station in ("triage", "quick_reply", "slot_gate", "report", "trim", "run_command",
                    "github_read", "read_apple_mail"):
        assert (on[station]["state"], on[station]["flag"]) == ("unused", None), station
    for stub in ic.STUBS:       # switched on, a stub is still a stub
        assert (on[stub]["state"], on[stub]["flag"]) == ("stub", None)


def test_a_switched_off_station_that_once_ran_is_still_on_the_map(tmp_path):
    """Triage ran on these turns and the flag is off now. The map shows what
    the traces hold, so the station is live, not a ghost."""
    home = tmp_path / "home"
    write_turns(home, route(3, triage="quick"))
    triage = _station(_payload(home, flags={}), "triage")
    assert triage["state"] == "live" and triage["ghost"] is False and triage["lines"] == ["A"]


def test_the_tool_table_is_the_registry(tmp_path):
    """`interchange.TOOLS` is every tool `build_registry` can register, in its
    order. A tool added to the registry fails here until it has a station."""
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]), experimental=True,
                     apple_tools=True, gh_tool=True)
    assert list(app.tools._tools) == [name for name, _ in ic.TOOLS]
    plain = make_alfred(tmp_path / "plain", client=ScriptedClient([]), experimental=False, gh_tool=False)
    assert list(plain.tools._tools) == [name for name, flag in ic.TOOLS if not flag]
    from estate.tools.experimental import PLANNED

    assert tuple(p["name"] for p in PLANNED) == ic.STUBS
    assert set(ic.TOOL_LEGS) >= {name for name, _ in ic.TOOLS}, "every registry tool needs a legs row"


def test_a_station_counts_its_calls_failures_and_time(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip", tools=[{"tool": "search_web", "ms": 400},
                                                   {"tool": "search_web", "ms": 600, "ok": False}]))
    search = _station(_payload(home), "search_web")
    assert search["turns"] == 3 and search["calls"] == 6 and search["failures"] == 3
    assert search["median_ms"] == 500 and search["lines"] == ["A"] and search["size"] == 1
    assert search["legs"] == ["untrusted_content", "outbound_channel"] and search["legs_unknown"] == []


# ---------------------------------------------------------------------------
# 5. Accounting: nothing is dropped
# ---------------------------------------------------------------------------


def _adds_up(acct: dict) -> bool:
    return (acct["placed"] + sum(acct["no_station"].values()) + sum(acct["unknown"].values())
            == acct["events"]) and acct["on_lines"] + acct["other"] == acct["turns"]


def test_every_event_is_placed_or_deliberately_not(busy, tmp_path):
    for home in (busy, turns.fixture_home(tmp_path)):
        acct = _payload(home)["accounting"]
        assert _adds_up(acct) and acct["events"] > 0 and acct["unknown"] == {}


def test_an_invented_tool_and_an_invented_event_become_stations(tmp_path):
    home = tmp_path / "home"
    write_turns(home, [
        {"gate": "skip", "tools": ["weather_lookup"]},
        {"gate": "skip", "before_end": [{"type": "handoff", "to": "planner"}]},
        {"gate": "skip", "before_end": [{"type": "llm", "kind": "plan", "usage": {"in": 5, "out": 1}}]},
        {"gate": "skip", "before_end": [{"type": "graph_start", "workflow": "gather", "nodes": []}]},
        {"gate": "skip", "tools": [{"tool": "notion_search", "source": "mcp:notion"}]},
    ])
    data = _payload(home)
    acct = data["accounting"]
    stations = {s["id"]: s for s in data["stations"]}
    new = ["weather_lookup", "mcp:notion", "event:handoff", "call:plan", "graph:gather"]
    assert acct["not_in_census"] == new
    assert [stations[s]["kind"] for s in new] == ["tool", "tool", "dynamic", "dynamic", "dynamic"]
    assert all(stations[s]["turns"] == 1 and stations[s]["state"] == "no_line" and not stations[s]["census"]
               for s in new)
    assert acct["unknown"] == {"handoff": 1, "llm:plan": 1, "graph:gather": 1} and _adds_up(acct)
    # an unknown tool's legs are unknown, never "none"
    assert stations["weather_lookup"]["legs_unknown"] == ["weather_lookup"]
    assert stations["mcp:notion"]["legs_unknown"] == ["notion_search"]
    for orientation in ORIENTATIONS:
        assert set(new) <= set(data["layout"][orientation]["stations"])
    # the invented tools hang with the tools; the other three follow consolidation
    order = [s["id"] for s in data["stations"]]
    assert order.index("github_read") < order.index("weather_lookup") < order.index("trim")
    assert order[-3:] == ["event:handoff", "call:plan", "graph:gather"]


def test_a_configured_mcp_server_has_a_station_before_it_is_ever_called(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "mcp.json").write_text('{"servers": [{"name": "treg"}, {"name": "shared_memory"}]}')
    data = _payload(home, flags={"shared_memory": True})
    stations = {s["id"]: s for s in data["stations"]}
    assert stations["mcp:treg"]["state"] == "unused" and stations["mcp:treg"]["census"] is True
    assert stations["mcp:treg"]["legs"] == ["untrusted_content", "outbound_channel"]
    assert stations["mcp:shared_memory"]["legs"] == list(ic.LEGS)
    assert data["accounting"]["not_in_census"] == []
    order = [s["id"] for s in data["stations"]]
    assert order.index("github_read") < order.index("mcp:treg") < order.index("mcp:shared_memory") < order.index("trim")


def test_lines_written_between_turns_are_counted(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(1, gate="skip"))
    write_raw(home, [{"type": "graph_start", "workflow": "gather", "nodes": []},
                     {"type": "node_start", "workflow": "gather", "node": "scan_web"},
                     {"type": "graph_end", "workflow": "gather", "ms": 5},
                     {"type": "score", "turn_id": "t_x", "source": "judge", "name": "answers", "value": 1},
                     {"type": "config", "from": {"provider": "a"}, "to": {"provider": "b"}},
                     {"type": "wake_scan", "heard": "hey", "matched": False}])
    acct = _payload(home)["accounting"]
    assert acct["outside_turns"] == {"gather run": 1, "node_start": 1, "graph_end": 1, "score": 1,
                                     "config": 1, "wake_scan": 1}
    assert acct["turns"] == 1 and _adds_up(acct) and acct["unknown"] == {}


_NOTIFY = re.compile(r'\b_?notify\(\s*"([a-z_]+)"')
_TRACER = re.compile(r'tracer\.event\(\s*"([a-z_]+)"')
_METERED = re.compile(r'\bmetered\([^,()]+,\s*"([a-z_]+)"')
# Lines the tracer and the judge write without going through the observer.
WRITTEN_DIRECTLY = {"turn_start", "turn_end", "receipt", "config", "wake_scan", "score"}
HANDLED_APART = {"llm", "tool", "context_manifest"}


def _harness_source() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "estate").rglob("*.py")))


def test_every_event_kind_the_harness_emits_has_a_place():
    """The census, as a check: a new `notify("kind", ...)` anywhere in estate/
    fails here until the kind is a station's evidence or is listed as
    deliberately no station."""
    source = _harness_source()
    emitted = set(_NOTIFY.findall(source)) | set(_TRACER.findall(source))
    assert len(emitted) >= 18, f"the search found only {sorted(emitted)}"
    assert WRITTEN_DIRECTLY - {"turn_start", "turn_end", "score"} <= emitted
    placed = set(ic.EVENT_STATION) | set(ic.NO_STATION) | HANDLED_APART
    assert (emitted | WRITTEN_DIRECTLY) - placed == set()
    assert set(ic.EVENT_STATION) & set(ic.NO_STATION) == set()


def test_every_model_call_kind_has_a_station():
    kinds = set(_METERED.findall(_harness_source()))
    assert kinds == {"gate", "consolidation", "report", "triage", "quick"}
    assert kinds | {"loop", "final"} == set(ic.LLM_STATION)
    fixed = {s[0] for s in ic.BEFORE_TOOLS + ic.AFTER_TOOLS}
    assert set(ic.EVENT_STATION.values()) | set(ic.LLM_STATION.values()) <= fixed
    # every fixed station is some event's evidence, or is derived (trim from
    # the manifests, prompt assembly from the first loop call)
    assert fixed - set(ic.EVENT_STATION.values()) - set(ic.LLM_STATION.values()) == {"prompt_assembly", "trim"}


def test_the_page_places_a_live_event_with_the_same_tables(busy):
    live = _payload(busy)["live"]
    assert live["events"] == ic.EVENT_STATION and live["llm"] == ic.LLM_STATION
    assert live["no_station"] == sorted(ic.NO_STATION)


# ---------------------------------------------------------------------------
# 6. The census: one real turn per route family
# ---------------------------------------------------------------------------

HEAD = ["gateway", "retrieval_gate", "skill_matcher", "prompt_assembly", "model"]
CENSUS = {
    "plain loop": (lambda home, mp: turns.plain_turn(home),
                   "- | skip | - | - | no_tool_call", [*HEAD, "reply"]),
    "one tool": (lambda home, mp: turns.one_tool_turn(home),
                 "- | skip | - | small | no_tool_call", [*HEAD, "small", "reply"]),
    "triage, full": (lambda home, mp: turns.triage_full_turn(home),
                     "- | skip | - | - | no_tool_call", ["gateway", "triage", *HEAD[1:], "reply"]),
    "triage, quick reply": (lambda home, mp: turns.triage_quick_turn(home),
                            "quick | - | - | - | quick_reply", ["gateway", "triage", "quick_reply", "reply"]),
    "triage fails open": (lambda home, mp: turns.triage_garbage_turn(home),
                          "- | skip | - | - | no_tool_call", ["gateway", "triage", *HEAD[1:], "reply"]),
    "graph engine raised": (turns.graph_raised_turn,
                            "- | skip | - | - | no_tool_call", ["gateway", "triage", *HEAD[1:], "reply"]),
    "step limit, forced answer": (lambda home, mp: turns.limit_trim_turn(home),
                                  "- | skip | - | big | max_iterations_final_answer",
                                  [*HEAD, "big", "trim", "step_limit", "reply", "consolidation"]),
    "step limit, no answer": (lambda home, mp: turns.limit_no_answer_turn(home),
                              "- | skip | - | small | max_iterations_no_answer",
                              [*HEAD, "small", "step_limit", "reply"]),
    "memory and a skill": (lambda home, mp: turns.skill_memory_turn(home),
                           "- | retrieve | zebra-care | - | no_tool_call",
                           ["gateway", "retrieval_gate", "memory_search", *HEAD[2:], "reply"]),
    "aborted turn": (lambda home, mp: turns.aborted_turn(home),
                     "- | skip | - | - | unfinished", ["gateway", "retrieval_gate", "skill_matcher"]),
}


@pytest.mark.parametrize("family", sorted(CENSUS))
def test_a_route_family_reaches_the_stations_the_code_says(tmp_path, monkeypatch, family):
    run, key, path = CENSUS[family]
    turn = run(tmp_path / "home", monkeypatch)
    data = _payload(turn.home)
    (derived,) = data["turns"]
    assert derived["signature"]["key"] == key
    # the stations it reached, in map order
    assert [s["id"] for s in data["stations"] if s["id"] in derived["order"]] == path
    assert set(derived["order"]) == set(path)
    acct = data["accounting"]
    assert _adds_up(acct) and acct["unknown"] == {} and acct["not_in_census"] in ([], ["small"], ["big"])


def test_the_census_turns_say_what_went_wrong(tmp_path, monkeypatch):
    garbage = _payload(turns.triage_garbage_turn(tmp_path / "garbage").home)
    assert garbage["turns"][0]["signature"]["triage"] == "full" and garbage["turns"][0]["anomalies"] == []
    aborted = turns.aborted_turn(tmp_path / "aborted")
    assert str(aborted.raised) == "provider down"
    (turn,) = _payload(aborted.home)["turns"]
    assert turn["unfinished"] is True and turn["exit"] == "unfinished" and "reply" not in turn["order"]
    # last, because it leaves the triage graph broken until the test ends
    raised = turns.graph_raised_turn(tmp_path / "raised", monkeypatch)
    data = _payload(raised.home)
    assert data["turns"][0]["anomalies"] == ["the triage graph failed and the plain loop answered"]
    assert _station(data, "triage")["failures"] == 1 and data["turns"][0]["signature"]["triage"] is None


def test_a_trim_is_read_from_the_manifests_and_from_nowhere_else(tmp_path):
    """The day file never says a trim happened. With recording off the trim
    still runs, and the map cannot see it."""
    seen = _payload(turns.limit_trim_turn(tmp_path / "on").home)
    assert "trim" in seen["turns"][0]["order"] and _station(seen, "trim")["turns"] == 1
    blind = _payload(turns.tool_turn(tmp_path / "off", context_manifest=False).home,
                     flags={**ALL_ON, "ESTATE_CONTEXT_MANIFEST": False})
    assert "trim" not in blind["turns"][0]["order"]
    trim = _station(blind, "trim")
    assert (trim["state"], trim["flag"]) == ("off", "ESTATE_CONTEXT_MANIFEST=1")
