"""The Estate page's hologram (decision 0161): label placement, grounds against
their sources, work to room, and the walk. The pure parts run in node (skipped
where node is not installed); the static checks always run."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from estate.ops import phone

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
PATH = phone.APP / "estate.js"
JS = PATH.read_text(encoding="utf-8")
COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")
NAMES = "phEstGrounds, phEstNext, phEstPlain, phEstRoomFor, phEstSim, phEstTick, phEstRoute, PH_EST_RM, PH_EST_BEAT"


def _run(body: str):
    script = (f"const src = require('fs').readFileSync({json.dumps(str(PATH))}, 'utf8');"
              f"const m = new Function(src + '; return {{{NAMES}}};')();"
              f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_a_ground_with_no_source_rests_and_shows_no_number():
    empty = _run("return m.phEstGrounds({});")
    assert empty and all(not g["on"] and g["value"] is None for g in empty.values())
    assert all(not g["on"] for g in _run("return m.phEstGrounds(null);").values())
    nulls = _run("return m.phEstGrounds({approvals: 0, facts: null, worktrees: null, post: 4, dome: 2});")
    assert nulls["Fountain"]["on"] and not re.search(r"\d", nulls["Fountain"]["value"])
    assert nulls["Memory pool"]["value"] is None and nulls["Garage"]["value"] is None
    assert not nulls["Post box"]["on"] and not nulls["Dome"]["on"]


@needs_node
def test_a_ground_with_a_source_reads_it():
    g = _run("return m.phEstGrounds({approvals: 2, facts: 186, worktrees: {busy: 2, max: 3}, failing: 0,"
             " schedule: 'gather 07:00', recipes: 1, calendar: 3, brief: 5, tokens: 12000});")
    assert g["Fountain"]["value"] == "2 waiting for you" and g["Fountain"]["n"] == 2
    assert g["Memory pool"]["value"] == "186 facts"
    assert g["Garage"]["value"] == "worktrees, 2 of 3"
    assert g["Gate"]["on"] and "failing" not in g["Gate"]["value"]
    assert g["Clock tower"]["value"] == "Next event at 07:00"
    assert g["Orchard"]["value"] == "1 recipe"
    assert g["Base"]["value"] == "12,000 tokens today"


@needs_node
def test_work_goes_to_its_room_and_unknown_work_roams():
    got = _run("""return [
      m.phEstRoomFor("fox", "Workshop", "working"),
      m.phEstRoomFor("fox", "Inspection bay", "testing"),
      m.phEstRoomFor("alfred", "Your in-tray", "waiting"),
      m.phEstRoomFor("alfred", "Strongroom", "remembering"),
      m.phEstRoomFor("donna", "The Library", "at work"),
      m.phEstRoomFor("gordon", "The Precinct", "at work"),
      m.phEstRoomFor("fox", "Nowhere", "dreaming"),
      m.phEstRoomFor("alfred", "", ""),
    ];""")
    assert got == ["Workshop", "Inspection bay", "Fountain", "Memory pool", "Reading room", "Bench", None, None]


@needs_node
def test_real_work_summons_and_idle_agents_roam():
    got = _run("""
      const r = () => 0.5, s = m.phEstSim(r);
      const agents = {fox: {room: "Inspection bay", active: true, doing: "testing"},
                      gordon: {room: "Nowhere", active: true, doing: "dreaming"}};
      for (let i = 0; i < 400; i++) m.phEstTick(s, 0.05, agents, 0, r);
      const fox = s.agents.fox, c = m.PH_EST_RM["Inspection bay"].c;
      return {fox: fox.room, path: fox.path, near: Math.hypot(fox.pos[0] - c[0], fox.pos[1] - c[1]),
              task: fox.task, alfred: s.agents.alfred.room, gordon: s.agents.gordon.room};
    """)
    assert got["fox"] == "Inspection bay" and got["path"] is None and got["near"] < 1e-6
    assert got["task"] == "testing"
    assert got["alfred"] != "Office"
    assert got["gordon"] != "Bench"


@needs_node
def test_idle_agents_stroll_near_home_and_carry_no_work_label():
    """Decision 0227: no "to X" label, never into another agent's rooms."""
    got = _run("""
      let seed = 7; const r = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
      const s = m.phEstSim(r), out = {alfred: [], fox: [], donna: [], gordon: []}, tasks = [];
      for (let i = 0; i < 4000; i++){
        m.phEstTick(s, 0.05, {}, 0, r);
        for (const k in out){ out[k].push(s.agents[k].room); tasks.push(s.agents[k].task); }
      }
      return {out, tasks, beat: m.PH_EST_BEAT};
    """)
    for agent, rooms in got["out"].items():
        assert set(rooms) <= set(got["beat"][agent]), agent
    assert all(t is None for t in got["tasks"])


@needs_node
def test_the_label_a_summoned_agent_carries_is_the_data_label():
    got = _run("""
      const r = () => 0.5, s = m.phEstSim(r);
      const agents = {fox: {room: "Inspection bay", active: true, doing: "job 47, testing"},
                      gordon: {room: "The Precinct", active: true, doing: "reviewing PR 176"},
                      donna: {room: "The Library", active: true, doing: "listening"}};
      for (let i = 0; i < 400; i++) m.phEstTick(s, 0.05, agents, 0, r);
      return {fox: [s.agents.fox.room, s.agents.fox.task], gordon: [s.agents.gordon.room, s.agents.gordon.task],
              donna: [s.agents.donna.room, s.agents.donna.task]};
    """)
    assert got == {"fox": ["Inspection bay", "job 47, testing"], "gordon": ["Bench", "reviewing PR 176"],
                   "donna": ["Reading room", "listening"]}


def test_the_hologram_label_is_the_task_or_idle_never_a_destination():
    holo = (phone.APP / "holo.js").read_text(encoding="utf-8")
    assert "'to ' +" not in holo and "phEstPlain(ag.task || 'idle')" in holo


@needs_node
def test_a_route_runs_door_to_door():
    got = _run("""const p = m.phEstRoute("Office", "Bench");
      return {first: p[0], last: p[p.length - 1], office: m.PH_EST_RM.Office.c, bench: m.PH_EST_RM.Bench.c};""")
    assert got["first"] == got["office"] and got["last"] == got["bench"]


def test_static_spin_colours_and_no_loop_of_its_own():
    assert re.search(r"const PH_EST_SPIN = 0\.14;", JS)
    assert not COLOUR.search(JS)
    for banned in ("requestAnimationFrame", "fetch(", "devicePixelRatio", "setInterval"):
        assert banned not in JS
    for name in ("phEstSim", "phEstTick", "phDrawEstate"):
        assert f"function {name}(" in JS
