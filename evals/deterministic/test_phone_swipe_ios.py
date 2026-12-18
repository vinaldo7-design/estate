"""Decision 0267: the phone swipe on iOS touch, and the swipe trace.

After decision 0261 the swipe passed every desktop eval and still failed on the
owner's iPhone. iOS decides to scroll from the first touchmoves and then sends
pointercancel, which reset the card. Swipe cards now also listen to touch
events (not passive), prevent a sideways touchmove so iOS never scrolls it, and
treat a cancel past the line as the end of the swipe. A vertical scroll is
never prevented and never approves.

The events below are what iOS Safari sends, in its order, run in node with
phone.js's own functions; without node these skip.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime

from estate.ops import dashboard, phone
from evals.deterministic.test_indepth_wing_works import NODE, needs_node  # the same node check

JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")


def _run(ops, on_button=True):
    """Press on the card (its Approve button by default), play `ops`, then the click.

    Each op is [kind, dx, dy] or [kind, dx, dy, pointerType]: pd, pm, pu, pc are
    pointer down, move, up and cancel; ts, tm, te, tc are touch start, move, end
    and cancel. Returns the verdicts posted, whether the click reached the
    button, whether each touchmove was prevented, the card's transform at the
    end and the trace batches posted."""
    src = JS[JS.index("function phSwipeAxis"):JS.index("// ---- Fox (decision 0074)")]
    script = f"""
const PHS = {{card: null, x: 0, y: 0, lock: null, swallow: false, touch: false}};
const PH_SWIPE = 96;
const localStorage = {{getItem: k => k === "ph-swipe-trace" ? "1" : null}};   // the trace's opt-in, so the test outlives its date
const posted = [], traces = [], prevented = [];
const phVerdict = (id, verb) => posted.push([id, verb]);
const phApi = (path, body) => {{ traces.push([path, body]); return Promise.resolve(); }};
const card = {{dataset: {{id: "132", swipe: "", lean: ""}}, style: {{}}, classList: {{add(){{}}, remove(){{}}}}}};
const button = {{closest: s => s === "button" ? button : s === ".ph-swipe" ? card : null, dataset: {{act: "approve", id: "132"}}}};
const text = {{closest: s => s === ".ph-swipe" ? card : null}};
const target = {on_button and "button" or "text"};
{src}
for (const [op, dx, dy, ptype] of {json.dumps(ops)}){{
  const x = 100 + dx, y = 300 + dy, t = {{clientX: x, clientY: y, identifier: 7}};
  if (op === "t2"){{  // a second finger lifts while the first is still down
    const two = {{clientX: x, clientY: y, identifier: 8}};
    phSwipeTouchEnd({{type: "touchend", target, touches: [t], changedTouches: [two]}});
    continue;
  }}
  const pe = {{target, clientX: x, clientY: y, pointerType: ptype || "touch", pointerId: 1}};
  if (op === "pd") phSwipePointerDown(pe);
  else if (op === "pm") phSwipePointerMove(pe);
  else if (op === "pu") phSwipePointerUp(pe);
  else if (op === "pc") phSwipePointerCancel(pe);
  else if (op === "ts") phSwipeTouchStart({{type: "touchstart", target, touches: [t], changedTouches: [t]}});
  else if (op === "tm"){{
    const ev = {{type: "touchmove", target, cancelable: true, touches: [t], changedTouches: [t], preventDefault(){{ this.p = true; }}}};
    phSwipeTouchMove(ev); prevented.push(!!ev.p);
  }}
  else if (op === "te" || op === "tc") phSwipeTouchEnd({{type: op === "te" ? "touchend" : "touchcancel", target, touches: [], changedTouches: [t]}});
}}
let reached = false;
const click = {{target, preventDefault(){{}}, stopPropagation(){{ this.stopped = true; }}}};
phSwipeClick(click);
if (!click.stopped && target.closest("button")) {{ reached = true; phVerdict(Number(target.dataset.id), target.dataset.act); }}
setTimeout(() => process.stdout.write(JSON.stringify({{posted, reached, prevented, transform: card.style.transform || "", traces}})), 400);
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _ios(moves, end=("pu", "te")):
    """iOS's order: pointerdown, touchstart, then a pointermove and a touchmove per step."""
    ops = [["pd", 0, 0], ["ts", 0, 0]]
    for dx, dy in moves:
        ops += [["pm", dx, dy], ["tm", dx, dy]]
    last = moves[-1] if moves else (0, 0)
    return ops + [[kind, last[0], last[1]] for kind in end]


@needs_node
def test_a_touch_swipe_from_a_button_approves_once_and_is_never_a_scroll():
    out = _run(_ios([(8, 1), (30, 4), (130, 10)]))
    assert out["posted"] == [[132, "approve"]]        # once, though both pointer and touch saw it
    assert out["reached"] is False                     # the click under the thumb was dropped
    assert out["prevented"] == [True, True, True]     # iOS never got to scroll it
    out = _run(_ios([(-8, 1), (-30, 4), (-130, 10)]))
    assert out["posted"] == [[132, "decline"]] and out["reached"] is False


@needs_node
def test_a_diagonal_touch_swipe_approves_on_touch_events_alone():
    ops = [["ts", 0, 0], ["tm", 10, 6], ["tm", 40, 25], ["tm", 130, 70], ["te", 130, 70]]
    out = _run(ops, on_button=False)
    assert out["posted"] == [[132, "approve"]]
    assert out["prevented"][1:] == [True, True]        # locked sideways from the second move


@needs_node
def test_a_second_finger_lifting_never_ends_the_first_fingers_swipe():
    ops = [["ts", 0, 0], ["tm", 30, 2], ["tm", 130, 5], ["t2", 130, 5]]
    assert _run(ops, on_button=False)["posted"] == []
    assert _run([*ops, ["te", 130, 5]], on_button=False)["posted"] == [[132, "approve"]]


@needs_node
def test_a_pointercancel_past_the_line_is_the_end_of_the_swipe():
    # iOS takes the touch: pointercancel, then touchcancel
    out = _run(_ios([(30, 4), (130, 10)], end=("pc", "tc")))
    assert out["posted"] == [[132, "approve"]] and out["transform"] == ""
    # pointer events only: the cancel past the line still approves
    out = _run([["pd", 0, 0], ["pm", 30, 4], ["pm", 130, 10], ["pc", 130, 10]])
    assert out["posted"] == [[132, "approve"]]
    # a touch pointercancel is left to the touch events, which carry the swipe on
    ops = [["pd", 0, 0], ["ts", 0, 0], ["pm", 30, 4], ["tm", 30, 4], ["pc", 30, 4],
           ["tm", 130, 10], ["te", 130, 10]]
    assert _run(ops)["posted"] == [[132, "approve"]]
    # short of the line, a cancel puts the card back and posts nothing
    out = _run([["pd", 0, 0], ["pm", 30, 4], ["pm", 60, 5], ["pc", 60, 5]])
    assert out["posted"] == [] and out["transform"] == ""
    out = _run(_ios([(30, 4), (60, 5)], end=("pc", "tc")))
    assert out["posted"] == [] and out["transform"] == ""


@needs_node
def test_a_vertical_touch_scroll_never_approves_and_is_never_prevented():
    out = _run(_ios([(3, 15), (20, 120), (130, 200)], end=("te", "pu")), on_button=False)
    assert out["posted"] == [] and out["prevented"] == [False, False, False]
    # a small sideways wobble before the scroll is not taken either
    out = _run(_ios([(2, 1), (3, 15), (40, 200)]), on_button=False)
    assert out["posted"] == [] and out["prevented"] == [False, False, False]


@needs_node
def test_the_trace_posts_events_without_personal_data():
    out = _run(_ios([(30, 4), (130, 10)], end=("pc", "tc")))
    assert len(out["traces"]) == 1                     # one swipe, one batch
    path, body = out["traces"][0]
    assert path == "/phone/api/swipe-trace" and body["cancel"] is True
    kinds = [e["t"] for e in body["events"]]
    assert kinds[:2] == ["pointerdown", "touchstart"] and "pointercancel" in kinds
    assert {k for e in body["events"] for k in e} == {"t", "p", "x", "y", "lock", "prevented", "ms"}


def test_touch_listeners_are_not_passive_and_no_scroller_takes_a_sideways_drag():
    for kind, fn in (("touchstart", "phSwipeTouchStart"), ("touchmove", "phSwipeTouchMove"),
                     ("touchend", "phSwipeTouchEnd"), ("touchcancel", "phSwipeTouchEnd")):
        assert f'document.addEventListener("{kind}", {fn}, {{passive: false}})' in JS
    assert 'document.addEventListener("pointercancel", phSwipePointerCancel)' in JS
    home_card = re.search(r'body\[data-s="home"\] #ph-card\{[^}]*\}', CSS).group(0)
    log = re.search(r"\.ph-log\{[^}]*\}", CSS).group(0)
    assert "overflow-x:hidden" in home_card and "overflow-x:hidden" in log
    assert ".ph-swipe{touch-action:pan-y" in CSS     # a vertical drag still scrolls (decision 0236)
    assert "pushState" not in JS                       # no page to go back to: no edge-swipe back


def test_the_trace_server_keeps_only_known_fields_and_ends_on_time(tmp_path):
    assert f'const PH_SWIPE_TRACE_UNTIL = "{phone.SWIPE_TRACE_UNTIL}"' in JS
    assert 'self.path == "/phone/api/swipe-trace"' in dashboard.__loader__.get_source(dashboard.__name__)
    before = datetime(2026, 12, 16, tzinfo=UTC)
    events = [{"t": "touchmove", "p": "touch", "x": 10.6, "y": "4", "lock": "x", "prevented": True,
               "ms": 12, "text": "a secret"},
              {"t": "keydown", "p": "touch"}, {"t": "pointerup", "p": "finger", "lock": "z"}]
    status, out = phone.swipe_trace(tmp_path, {"events": events, "cancel": True}, now=before)
    assert status == 200 and out["kept"] == 2
    row = json.loads((tmp_path / phone.SWIPE_TRACE).read_text(encoding="utf-8"))
    assert row["cancel"] is True and "secret" not in json.dumps(row)
    assert row["events"] == [
        {"t": "touchmove", "p": "touch", "x": 10, "y": 4, "lock": "x", "prevented": True, "ms": 12},
        {"t": "pointerup", "p": "", "x": 0, "y": 0, "lock": None, "prevented": False, "ms": 0}]
    assert phone.swipe_trace(tmp_path, {"events": []}, now=before)[0] == 400
    after = datetime(2026, 12, 17, tzinfo=UTC)
    assert phone.swipe_trace(tmp_path, {"events": events}, now=after)[0] == 410
