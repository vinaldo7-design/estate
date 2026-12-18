"""DETERMINISTIC EVAL -- ghost lines and comparing two windows.

docs/interchange.md, "Ghost lines" and "Comparing two windows". A ghost is a
route the trace says turns would have taken, drawn hollow beside the real
lines. These checks pin:

1. Shadow ghosts: a line's turns that skipped memory although the shadow
   search found something, drawn with the memory search they skipped.
2. Ablation ghosts: a rerun that took another next step than the recorded
   call, drawn as far as the model and then one step down the other branch.
3. Comparison: the window against the one of the same length before it,
   with the lines that have gone drawn as ghosts.
4. Ghosts never move a real line, and reading the map still writes nothing.
"""

from __future__ import annotations

import json
from datetime import timedelta

from estate.ops import interchange as ic
from evals.interchange_turns import NOW, route, write_turns

SHADOW_HIT = {"type": "gate_shadow", "ran": True, "facts": ["likes tea", "lives in Soho"],
              "episodes": [], "injected": False}
SHADOW_EMPTY = {"type": "gate_shadow", "ran": True, "facts": [], "episodes": [], "injected": False}


def _payload(home, window="all", compare=False):
    return ic.payload(home, window=window, flags={}, now=NOW, compare=compare)


# ---------------------------------------------------------------------------
# 1. Shadow ghosts
# ---------------------------------------------------------------------------


def test_a_shadow_ghost_shows_the_memory_search_a_line_skipped(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(2, gate="skip", tools=["search_web"], before_end=[SHADOW_HIT])
                + route(2, gate="skip", tools=["search_web"], before_end=[SHADOW_EMPTY]))
    data = _payload(home)
    (line,) = data["lines"]
    (ghost,) = data["ghosts"]
    assert ghost["kind"] == "shadow" and ghost["of"] == line["id"] and ghost["colour"] == line["colour"]
    assert ghost["turns"] == 2 and ghost["of_turns"] == 4 and ghost["found"] == 2
    assert "memory_search" in ghost["stops"] and "memory_search" not in line["stops"]
    assert set(line["stops"]) < set(ghost["stops"])
    # the stops stay in map order
    order = [s["id"] for s in data["stations"]]
    assert ghost["stops"] == sorted(ghost["stops"], key=order.index)


def test_a_line_whose_shadow_found_nothing_has_no_ghost(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip", before_end=[SHADOW_EMPTY]))
    assert _payload(home)["ghosts"] == []


def test_a_retrieve_turn_is_never_a_shadow_ghost(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="retrieve", before_end=[SHADOW_HIT]))
    assert _payload(home)["ghosts"] == []


# ---------------------------------------------------------------------------
# 2. Ablation ghosts
# ---------------------------------------------------------------------------


def _ablation(home, turn_id, original, ablated, **extra):
    folder = home / "traces" / "ablations"
    folder.mkdir(parents=True, exist_ok=True)
    row = {"turn_id": turn_id, "call_index": 0, "ran": True, "same": original == ablated,
           "original": original, "ablated": ablated, "ts": NOW.isoformat(),
           "removed": [{"index": 2, "rule": "system.skills", "type": "system_other"}], **extra}
    with (folder / f"{NOW:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def test_an_ablation_that_answers_instead_of_searching_is_a_ghost_to_the_reply(tmp_path):
    home = tmp_path / "home"
    (first, *_rest) = write_turns(home, route(3, gate="skip", tools=["search_web"]))
    _ablation(home, first, '[tool call] search_web {"query": "x"}', "I can answer that from memory.")
    (ghost,) = _payload(home)["ghosts"]
    assert ghost["kind"] == "ablation" and ghost["turn_ids"] == [first]
    assert ghost["asked"] == [] and ghost["recorded"] == ["search_web"]
    assert "search_web" not in ghost["stops"] and ghost["stops"][-1] == "reply"
    assert "model" in ghost["stops"] and ghost["removed"] == ["system.skills"]


def test_an_ablation_that_asks_for_another_tool_branches_to_it(tmp_path):
    home = tmp_path / "home"
    (first, *_rest) = write_turns(home, route(3, gate="skip", tools=["search_web"]))
    _ablation(home, first, '[tool call] search_web {"query": "x"}', '[tool call] send_message {"to": "R"}')
    (ghost,) = _payload(home)["ghosts"]
    assert ghost["asked"] == ["send_message"] and "send_message" in ghost["tool_stops"]
    assert "search_web" not in ghost["stops"]


def test_an_ablation_that_changed_nothing_or_is_outside_the_window_is_no_ghost(tmp_path):
    home = tmp_path / "home"
    (first, *_rest) = write_turns(home, route(3, gate="skip"))
    _ablation(home, first, "same words", "same words")
    _ablation(home, "t_not_in_this_home", "a", "b")
    (folder := home / "traces" / "ablations").mkdir(parents=True, exist_ok=True)
    with (folder / f"{NOW:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
        f.write("not json\n[1, 2]\n")
    assert _payload(home)["ghosts"] == []


# ---------------------------------------------------------------------------
# 3. Comparing two windows
# ---------------------------------------------------------------------------


def _two_weeks(home):
    before = NOW - timedelta(days=10)
    write_turns(home, route(3, gate="skip", tools=["search_web"]), start=before)
    write_turns(home, route(4, gate="retrieve") + route(1, gate="skip", tools=["search_web"]),
                start=NOW - timedelta(days=2))


def test_the_window_is_compared_with_the_one_before_it(tmp_path):
    home = tmp_path / "home"
    _two_weeks(home)
    data = _payload(home, window="7d", compare=True)
    c = data["compare"]
    assert (c["turns_now"], c["turns_before"]) == (5, 3)
    assert c["to"] == (NOW - timedelta(days=7)).isoformat(timespec="seconds")
    assert c["from"] == (NOW - timedelta(days=14)).isoformat(timespec="seconds")
    (line,) = data["lines"]
    assert c["lines"] == [{"id": line["id"], "key": line["key"], "now": 4, "before": 0, "delta": 4}]
    search = "- | skip | - | search_web | no_tool_call"
    assert c["routes_gone"] == []        # the search route still ran once this week
    assert c["routes_new"] == ["- | retrieve | - | - | no_tool_call"]
    assert c["stations"]["memory_search"] == {"now": 4, "before": 0}
    # the line that was a line last week and is not one now is a ghost
    (ghost,) = [g for g in data["ghosts"] if g["kind"] == "before"]
    assert ghost["signature"] == search and ghost["turns"] == 3 and "search_web" in ghost["stops"]


def test_no_comparison_unless_asked_and_none_for_all_time(tmp_path):
    home = tmp_path / "home"
    _two_weeks(home)
    plain = _payload(home, window="7d")
    assert plain["compare"] is None and not [g for g in plain["ghosts"] if g["kind"] == "before"]
    assert "no window before it" in _payload(home, window="all", compare=True)["compare"]["error"]


# ---------------------------------------------------------------------------
# 4. Ghosts move nothing
# ---------------------------------------------------------------------------


def test_ghosts_have_their_own_layout_and_move_no_real_line(tmp_path):
    home = tmp_path / "home"
    first, *_rest = write_turns(home, route(3, gate="skip", tools=["search_web"])
                                + route(3, gate="retrieve")
                                + route(1, gate="skip", tools=["search_web"], before_end=[SHADOW_HIT]))
    plain = _payload(home)
    assert [g["kind"] for g in plain["ghosts"]] == ["shadow"]
    _ablation(home, first, "an answer", '[tool call] send_message {"to": "R"}')
    data = _payload(home)
    assert [g["kind"] for g in data["ghosts"]] == ["shadow", "ablation"]
    for orientation in ("landscape", "portrait"):
        assert data["layout"][orientation]["lines"] == plain["layout"][orientation]["lines"]
        drawn = data["ghost_layout"][orientation]
        assert [g["id"] for g in drawn] == [g["id"] for g in data["ghosts"]]
        assert all(len(g["path"]) >= 2 for g in drawn)
    home2 = tmp_path / "bare"
    write_turns(home2, route(3, gate="retrieve"))
    assert _payload(home2)["ghost_layout"] == {"landscape": [], "portrait": []}


def test_reading_ghosts_and_a_comparison_writes_nothing(tmp_path):
    home = tmp_path / "home"
    _two_weeks(home)

    def tree():
        return {str(p.relative_to(home)): p.stat().st_mtime_ns for p in sorted(home.rglob("*")) if p.is_file()}
    before = tree()
    _payload(home, window="7d", compare=True)
    assert tree() == before
