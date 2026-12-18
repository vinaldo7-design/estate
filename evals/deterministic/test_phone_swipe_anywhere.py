"""Decision 0261: a phone swipe starts anywhere on the card.

On 15 Dec 2026 a waiting card would not swipe: its buttons cover most of it
and a drag that began on one was ignored, and a thumb's slightly diagonal
swipe was read as a scroll. The swipe now starts on a button too, locks
sideways at 1.2 times wider than tall, follows the finger, and drops the one
click that follows a swipe. A tap is still a tap; a vertical drag never
approves (decision 0236).

The swipe runs in node with phone.js's own functions; without node these skip.
"""

from __future__ import annotations

import json
import re
import subprocess

from estate.ops import phone
from evals.deterministic.test_indepth_wing_works import NODE, needs_node  # the same node check

JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")


def _run(moves, on_button=True, peek=None):
    """Press on the card (on its Approve button by default), move by `moves`, lift, then click.

    Returns the verdicts the swipe posted, whether the click got through to the
    button, the card's transform and lean after `peek` moves, if asked."""
    src = JS[JS.index("function phSwipeAxis"):JS.index("// ---- Fox (decision 0074)")]
    script = f"""
const PHS = {{card: null, x: 0, y: 0, lock: null, swallow: false}};
const PH_SWIPE = 96;
const posted = [];
const phVerdict = (id, verb) => posted.push([id, verb]);
const card = {{dataset: {{id: "132", swipe: "", lean: ""}}, style: {{}}, classList: {{add(){{}}, remove(){{}}}}}};
const button = {{closest: s => s === "button" ? button : s === ".ph-swipe" ? card : null, dataset: {{act: "approve", id: "132"}}}};
const text = {{closest: s => s === ".ph-swipe" ? card : null}};
const target = {on_button and "button" or "text"};
{src}
let peek = null;
phSwipeStart({{target, clientX: 100, clientY: 300}});
const moves = {json.dumps(moves)};
moves.forEach(([dx, dy], i) => {{
  phSwipeMove({{clientX: 100 + dx, clientY: 300 + dy, pointerId: 1}});
  if (i + 1 === {json.dumps(peek)}) peek = {{transform: card.style.transform || "", lean: card.dataset.lean || ""}};
}});
phSwipeEnd();
// the browser's click after pointerup: the capture listener runs first, then the button's own handler
let reached = false;
const click = {{target, preventDefault(){{}}, stopPropagation(){{ this.stopped = true; }}}};
phSwipeClick(click);
if (!click.stopped && target.closest("button")) {{ reached = true; phVerdict(Number(target.dataset.id), target.dataset.act); }}
process.stdout.write(JSON.stringify({{posted, reached, peek}}));
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_a_swipe_that_starts_on_a_button_approves_once():
    out = _run([[8, 1], [30, 4], [130, 10]])
    assert out["posted"] == [[132, "approve"]]          # the swipe, and only the swipe
    assert out["reached"] is False                       # the click under the thumb was dropped
    out = _run([[-8, 1], [-30, 4], [-130, 10]])
    assert out["posted"] == [[132, "decline"]] and out["reached"] is False


@needs_node
def test_a_slightly_diagonal_thumb_swipe_counts():
    # the owner's thumb: rightwards, drifting down as it goes
    assert _run([[10, 6], [40, 25], [130, 70]], on_button=False)["posted"] == [[132, "approve"]]


@needs_node
def test_a_vertical_scroll_never_approves():
    # a scroll that wanders right as it goes; the browser sends no click after a scroll,
    # so the press is on the card's text here
    out = _run([[3, 15], [20, 120], [130, 200]], on_button=False, peek=3)
    assert out["posted"] == [] and out["peek"] == {"transform": "", "lean": ""}
    assert _run([[2, 20], [40, 200], [150, 260]], on_button=False)["posted"] == []


@needs_node
def test_a_tap_on_approve_still_approves():
    out = _run([])
    assert out["reached"] is True and out["posted"] == [[132, "approve"]]
    out = _run([[2, 1]])                                 # a tap with a little wobble is still a tap
    assert out["reached"] is True and out["posted"] == [[132, "approve"]]


@needs_node
def test_the_card_follows_the_finger_and_leans_past_half_the_line():
    assert _run([[6, 1]], peek=1)["peek"]["transform"] == "translateX(6px)"   # before the lock
    lean = _run([[20, 2], [60, 5]], peek=2)["peek"]
    assert lean == {"transform": "translateX(60px)", "lean": "approve"}       # 60 > 96 / 2
    assert _run([[-20, 2], [-60, 5]], peek=2)["peek"]["lean"] == "decline"
    assert _run([[20, 2], [40, 4]], peek=2)["peek"]["lean"] == ""


def test_the_click_guard_is_wired_and_the_lean_is_drawn():
    assert 'document.addEventListener("click", phSwipeClick, true)' in JS
    assert not re.search(r'closest\("button"\)\) return', JS[JS.index("function phSwipeStart"):])
    for kind in (".ph-card", ".ph-file"):
        assert f'{kind}[data-lean="approve"]' in CSS and f'{kind}[data-lean="decline"]' in CSS
