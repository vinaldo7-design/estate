"""DETERMINISTIC EVAL: the 3D Estate on the Command page (views/command-estate.js).

The file only draws what the page gives it. These checks read it as text: no
sample figure from the mockup, still under reduced motion, every colour a token,
and the names the page script calls."""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
ROOMS = ["Strongroom", "Sorting room", "Briefing room", "Office",
         "Reference room", "Drafting room", "Workshop", "Inspection bay"]


def _js() -> str:
    return (STATIC / "views" / "command-estate.js").read_text()


def _code() -> str:
    """The script without its line comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def test_the_estate_drawing_holds_no_sample_and_respects_reduced_motion():
    js, code = _js(), _code()
    for sample in ("412 memories", "9 recipes", "built 14 min ago", "testing, step 3"):
        assert sample not in js, f"mockup sample baked in: {sample}"
    units = r"memor(?:y|ies)|recipes?|mins?\b|minutes?|hours?|ago\b|jobs?\b|tests?\b|waiting"
    figure = re.search(rf"\b\d+\s*(?:{units})|\bstep \d", code)
    assert not figure, f"a figure is written into the file: {figure.group(0) if figure else ''}"
    # still: the query is read, and the clock that turns the house stops at 0
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in code
    assert re.search(r"const t = cmdEstReduced\(\) \? 0 :", code)
    assert re.search(r"const moving = !cmdEstReduced\(\)", code), "no pulsing or bobbing when still"
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", js), "a hex colour: use an --estate-* token"
    assert not re.search(r"\b(?:rgba?|hsla?)\(", js), "a colour function: use an --estate-* token"
    # the four-agent design: no red dots any more; each agent is an icon on a
    # disc in his or her own colour, and red belongs to Donna alone
    assert "look.dot" not in code
    for key, icon in (("alfred", "bowtie"), ("fox", "nut"), ("oracle", "cat"), ("gordon", "shield")):
        assert f'key: "{key}"' in code and f'icon: "{icon}"' in code, key
    assert 'donna: "--estate-donna"' in code and 'gordon: "--estate-gordon"' in code
    assert re.search(r"fillStyle = disc;", code) and "cmdEstIcon(icon" in code
    for tower in ("The Library", "The Precinct"):
        assert f'name: "{tower}"' in code, tower


def test_every_token_it_reads_is_defined():
    css = (STATIC / "design" / "estate.css").read_text()
    names = set(re.findall(r'"(--estate-[\w-]+)"', _js()))
    assert {"--estate-face-display", "--estate-face-text"} <= names
    for name in names:
        assert f"{name}:" in css, f"{name} is not in design/estate.css"


def test_the_eight_rooms_and_the_in_tray_are_drawn():
    code = _code()
    drawn = re.findall(r'\{name: "([^"]+)", wing: "([af])"', code)
    assert drawn == [(n, "a") for n in ROOMS[:4]] + [(n, "f") for n in ROOMS[4:]]
    for place in ("Your in-tray", "Front door", "Master switch"):
        assert f'"{place}"' in code


def test_the_page_script_has_its_three_calls():
    for name in ("cmdEstMount", "cmdEstSet", "cmdEstPlaceLabels"):
        assert re.search(rf"^function {name}\(", _js(), re.MULTILINE), f"{name} is not defined"
    assert "cmdEstPlaceLabels(shown, CMD_EST_W, CMD_EST_H)" in _code(), "the labels are not placed by it"


def test_the_house_turns_by_hand_and_stops_off_the_page():
    code = _code()
    for event in ("pointerdown", "pointermove", "pointerup", "pointercancel"):
        assert f'addEventListener("{event}"' in code, f"no {event} handler"
    assert "requestAnimationFrame(tick)" in code
    assert "if (!canvas.isConnected) return;" in code
    assert 'setAttribute("role", "img")' in code and 'setAttribute("aria-label"' in code


def test_every_top_level_name_is_its_own():
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+(\w+)", _js(), re.MULTILINE)
    assert names
    stray = [n for n in names if not n.startswith(("cmdEst", "CMD_EST"))]
    assert not stray, f"these share the dashboard's global scope: {stray}"


def test_it_only_draws():
    for call in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import("):
        assert call not in _js(), f"the drawing makes no request: {call}"
