"""Decision 0236: the phone's home screen never traps him.

On 13 Dec 2026 a tall merge card (PR 184, Gordon's long reason, two rows of
buttons) pushed Type and Call off the screen and nothing scrolled. The card
now gives way and scrolls inside itself; the dial, the menu and the call bar
keep their size. A swipe claims only a mostly horizontal drag.

The swipe runs in node with phone.js's own swipe functions; without node
those tests skip.
"""

from __future__ import annotations

import json
import re
import subprocess

from estate.ops import phone
from evals.deterministic.test_indepth_wing_works import NODE, needs_node  # the same node check

CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
HTML = (phone.APP / "index.html").read_text(encoding="utf-8")


def _rule(selector: str) -> str:
    """The body of the one rule whose selector list is exactly `selector`."""
    found = re.findall(r"(?:^|\})\s*" + re.escape(selector) + r"\{([^}]*)\}", CSS, re.MULTILINE)
    assert len(found) == 1, f"{selector}: {len(found)} rules"
    return found[0]


def test_the_card_gives_way_and_scrolls_inside_itself():
    layer = _rule('body[data-s="home"] .ph-l-home')
    assert "min-height:0" in layer and "flex:0 1 auto" in layer
    card = _rule('body[data-s="home"] #ph-card')
    assert "min-height:0" in card and "overflow-y:auto" in card and "flex:0 1 auto" in card
    assert "touch-action:pan-y" in _rule(".ph-card")            # a vertical drag is the browser's, to scroll
    # what must stay on screen never shrinks: the menu with Type, the call bar, the card's own lines
    keep = _rule("#ph-card > *,.ph-l-home > .ph-menu,.ph-l-home > .ph-callbar")
    assert "flex-shrink:0" in keep
    # the dial keeps its floor
    assert "min-height:var(--ph-core-min)" in _rule(".ph-core")


def test_the_type_and_call_controls_are_in_the_home_layer_after_the_card():
    home = HTML[HTML.index('<div id="ph-ready" class="ph-layer ph-l-home">'):]
    home = home[:home.index("</div>\n\n")]
    assert home.index('id="ph-card"') < home.index('data-tab="chat">Type<') < home.index('id="ph-call"')


def test_gordons_reason_is_two_lines_on_the_card_unless_opened():
    clamp = _rule(".ph-card .ph-gordon-why:not(.ph-whole)")
    assert "-webkit-line-clamp:2" in clamp and "overflow:hidden" in clamp
    card = JS[JS.index("function phWriteCard"):]
    card = card[:card.index("\n}\n")]
    assert 'class="ph-gordon-why ph-whole"' in card            # Read it all shows it whole
    job = JS[JS.index("function phJobCard"):]
    job = job[:job.index("\n}\n")]
    assert 'class="ph-gordon-why ph-whole"' in job              # so does More on Fox's merge card
    assert "See Gordon's full verdict" in JS                     # the full verdict stays one tap away


def test_only_phone_css_tokens():
    added = _rule('body[data-s="home"] #ph-card') + _rule(".ph-card .ph-gordon-why:not(.ph-whole)")
    assert not re.search(r"\d+px", added)


def _drag(moves):
    """Run phone.js's swipe on one card through `moves` (dx, dy); the verdicts posted and the card's last state."""
    start = JS.index("function phSwipeAxis")
    end = JS.index("// ---- Fox (decision 0074)")
    src = JS[start:end]
    script = f"""
const PHS = {{card: null, x: 0, y: 0, lock: null}};
const PH_SWIPE = 96;
const posted = [];
const phVerdict = (id, verb) => posted.push([id, verb]);
const card = {{dataset: {{id: "7", swipe: ""}}, style: {{}}, classList: {{add(){{}}, remove(){{}}}}, closest: () => null}};
card.closest = s => s === ".ph-swipe" ? card : null;
const target = {{closest: s => s === ".ph-swipe" ? card : null}};
{src}
phSwipeStart({{target, clientX: 100, clientY: 300}});
for (const [dx, dy] of {json.dumps(moves)}) phSwipeMove({{clientX: 100 + dx, clientY: 300 + dy, pointerId: 1}});
const moved = card.style.transform || "";
phSwipeEnd();
process.stdout.write(JSON.stringify({{posted, moved, axis: [phSwipeAxis(3, 2), phSwipeAxis(30, 20), phSwipeAxis(40, 10), phSwipeAxis(5, 40)]}}));
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_a_vertical_drag_on_the_card_never_approves_or_declines():
    out = _drag([[2, 20], [40, 200], [150, 260]])          # a scroll that wanders right as it goes
    assert out["posted"] == [] and out["moved"] == ""
    out = _drag([[10, 14], [100, 140], [130, 180]])        # a steep diagonal is not a swipe either
    assert out["posted"] == []


@needs_node
def test_a_horizontal_drag_still_approves_and_declines():
    assert _drag([[20, 2], [60, 5], [130, 8]])["posted"] == [[7, "approve"]]
    assert _drag([[-20, 3], [-60, 6], [-130, 9]])["posted"] == [[7, "decline"]]
    assert _drag([[20, 2], [50, 4]])["posted"] == []       # short of the line, nothing


@needs_node
def test_the_axis_needs_travel_and_a_mostly_horizontal_line():
    # decision 0261 relaxed the line to 1.2 times wider than tall, so 30 by 20 is sideways now
    assert _drag([[20, 2]])["axis"] == [None, "x", "x", "y"]
