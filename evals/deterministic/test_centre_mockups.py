"""The four command centres follow the approved mockups (alfred-ui/agent-command-centres).

Offline checks on the shell the rooms share: the head has Command and In depth
beside a large Call, the composer has the Quick row, the model chip and Send,
the in-depth page links back to the centre, and a Call that fails to connect
says why on the page instead of only in the dock the page hides.
"""

from __future__ import annotations

from pathlib import Path

from estate.ops import centre_manor

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


def _read(*parts: str) -> str:
    return STATIC.joinpath(*parts).read_text()


def test_the_head_line_starts_with_a_capital():
    line = centre_manor._line([], None)
    assert line == "On duty, Master Nair. Nothing waits for your word."


def test_the_head_has_command_in_depth_and_a_large_call():
    js = _read("views", "centre.js")
    assert 'class="ctr-here" aria-current="page">Command<' in js
    assert 'class="ctr-depth" href="#indepth/${room}"' in js
    assert 'class="ctr-bt ctr-call" data-do="call"' in js


def test_the_composer_follows_the_mockup():
    js = _read("views", "centre.js")
    chat = js[js.index("function ctrChatHtml"):js.index("// ---- building, keeping")]
    order = [chat.index(s) for s in ('class="ctr-quick"', 'class="ctr-label" for=', 'class="ctr-input"',
                                     'ctr-call-small', '${tpkHtml()}', 'ctr-send')]
    assert order == sorted(order)


def test_the_model_chip_is_the_shared_talk_picker():
    # decision 0229: the chip shows the saved talk model, not the last reply's
    js = _read("views", "centre.js")
    assert "function ctrModelName" not in js and "chat.model" not in js
    assert "tpkPaint(page.root, d.talk, d.agent)" in js


def test_the_page_title_and_dock_are_hidden_on_a_centre():
    css = _read("views", "centre.css")
    assert 'body[data-page="centre"] .pagehead,body[data-page="indepth"] .pagehead{display:none}' in css
    assert 'body[data-page="centre"] > #dock' in css


def test_a_failed_call_says_why_on_the_page():
    main = _read("js", "main.js")
    assert 'let micLastHint = "";' in main
    assert "micLastHint = msg" in main
    js = _read("views", "centre.js")
    call = js[js.index("async function ctrCall"):js.index("function ctrMute")]
    assert "The call did not connect: " in call and "micLastHint" in call


def test_the_in_depth_page_links_back_to_the_centre():
    js = _read("views", "indepth.js")
    assert 'href="#centre/${room}">Command</a>' in js


def test_the_room_links_never_shrink_in_the_top_bar():
    assert ".est-top .est-rooms{flex-shrink:0}" in _read("design", "estate.css")
