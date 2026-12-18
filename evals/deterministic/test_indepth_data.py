"""DETERMINISTIC EVAL: the in-depth pages' data (estate/ops/indepth.py).

Offline, 0/1. The frame reads nothing itself: with nothing kept, every value
is None, each gap is named, and no file is created or changed, whether the
home is empty or missing. The Precinct's, the Wing's, the Manor's and the
Library's sections come from their own modules (decisions 0146, 0154, 0155 and
0156), which add their own lines to the gaps and take the pick.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from estate.ops import indepth, indepth_library, indepth_manor, indepth_precinct, indepth_wing

ROOMS = ("manor", "wing", "library", "precinct")
SECTIONS = [
    ("vitals", "Vitals"),
    ("did", "What it did"),
    ("works", "How it works"),
    ("over_time", "Machinery over time"),
    ("learned", "What it learned"),
    ("handoffs", "Handoffs"),
    ("rules", "Rules in force"),
]
LOCKED = {
    "manor": ("the Manor", "alfred", "Alfred", "Butler", "turn"),
    "wing": ("the Wing", "fox", "Fox", "Engineer", "job"),
    "library": ("the Library", "oracle", "Donna", "Researcher", "night run"),
    "precinct": ("the Precinct", "gordon", "Gordon", "Inspector", "review"),
}


def _files(root: Path) -> set[Path]:
    return set(root.rglob("*"))


def _own_gaps(room: str) -> list[str]:
    """The lines a built room's own module adds when its store is not there."""
    if room == "precinct":
        return [indepth_precinct.NO_STORE, *indepth_precinct.ALWAYS_GAPS]
    if room == "wing":
        return [indepth_wing.NO_STORE, *indepth_wing.ALWAYS_GAPS]
    if room == "manor":
        return [indepth_manor.NO_STORE, *indepth_manor.ALWAYS_GAPS]
    if room == "library":
        return [indepth_library.NO_STORE, *indepth_library.ALWAYS_GAPS]
    return []


def _check_frame(got: dict, room: str) -> None:
    name, agent, who, role, unit = LOCKED[room]
    assert got == {
        "room": room,
        "name": name,
        "agent": agent,
        "who": who,
        "role": role,
        "unit": unit,
        "rooms": [{"room": r, "name": LOCKED[r][0]} for r in ROOMS],
        "sections": [
            {"key": key, "n": n, "title": title, "value": None}
            for n, (key, title) in enumerate(SECTIONS, start=1)
        ],
        "picker": {"unit": unit, "options": [], "picked": None},
        "gaps": [f"{title}: not recorded" for _, title in SECTIONS]
        + _own_gaps(room)
        + [f"How it works: no {unit} to pick"],
    }
    assert len(got["gaps"]) == 8 + len(_own_gaps(room))
    assert len(set(got["gaps"])) == len(got["gaps"]), "no gap is listed twice"
    assert json.loads(json.dumps(got)) == got


def test_the_precinct_is_filled_by_its_own_module_and_takes_the_pick(tmp_path, monkeypatch):
    seen = {}

    def fake(home, pick=""):
        seen.update(home=home, pick=pick)
        return {
            "sections": {"vitals": {"tiles": []}, "works": {"steps": []}},
            "picker": {"unit": "review", "options": [{"id": "a", "label": "A"}], "picked": "a"},
            "gaps": ["Vitals: a tile is not kept"],
        }

    monkeypatch.setattr(indepth_precinct, "sections", fake)
    got = indepth.payload(tmp_path, "precinct", "a")
    assert seen == {"home": tmp_path, "pick": "a"}
    values = {s["key"]: s["value"] for s in got["sections"]}
    assert values["vitals"] == {"tiles": []} and values["works"] == {"steps": []}
    assert values["did"] is None and values["rules"] is None
    assert got["picker"]["picked"] == "a"
    assert got["gaps"] == [
        "What it did: not recorded",
        "Machinery over time: not recorded",
        "What it learned: not recorded",
        "Handoffs: not recorded",
        "Rules in force: not recorded",
        "Vitals: a tile is not kept",
    ]
    # the other rooms never ask it
    seen.clear()
    indepth.payload(tmp_path, "wing", "a")
    assert seen == {}


def test_an_empty_home_gives_the_frame_with_nothing_recorded(tmp_path):
    assert indepth.ROOMS == ROOMS
    assert list(indepth.SECTIONS) == SECTIONS
    for room in ROOMS:
        _check_frame(indepth.payload(tmp_path, room), room)
        _check_frame(indepth.payload(str(tmp_path), room), room)


def test_a_missing_home_gives_the_same_and_is_not_created(tmp_path):
    home = tmp_path / "nope"
    for room in ROOMS:
        _check_frame(indepth.payload(home, room), room)
    assert not home.exists()


def test_nothing_is_written(tmp_path):
    (tmp_path / "kept.txt").write_text("kept")
    before = _files(tmp_path)
    for room in ROOMS:
        indepth.payload(tmp_path, room)
    assert _files(tmp_path) == before
    assert (tmp_path / "kept.txt").read_text() == "kept"


def test_an_unknown_room_raises(tmp_path):
    with pytest.raises((KeyError, ValueError)):
        indepth.payload(tmp_path, "cellar")


def test_the_module_holds_no_store_and_no_sample_figure():
    source = Path(indepth.__file__).read_text(encoding="utf-8")
    for banned in ("sqlite3", "open(", ".write"):
        assert banned not in source
    strings = [
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert not [s for s in strings if re.search(r"\d", s)]
