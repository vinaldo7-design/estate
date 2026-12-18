"""DETERMINISTIC EVAL: the Command page hologram keeps its size (decision 0228).

As approval cards piled up in "Waiting for you", the column took the space
from "The Estate, live" and squashed its canvas. These checks read
views/command.css and views/command.js as text: the hologram panel never
shrinks, the waiting panel takes what is left and its list scrolls, and the
newest card is drawn on top.
"""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"


def _css() -> str:
    return (VIEWS / "command.css").read_text(encoding="utf-8")


def _rules(selector_pattern: str) -> list[str]:
    """Every declaration block whose selector matches the pattern."""
    css = re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)
    return [body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            if re.fullmatch(selector_pattern, sel.strip())]


def test_hologram_panel_never_shrinks():
    bodies = _rules(r"\.cm-estate")
    assert bodies, "no .cm-estate rule"
    body = " ".join(bodies).replace(" ", "")
    assert "flex:00auto" in body or "flex-shrink:0" in body, body
    assert "flex-shrink:1" not in body
    assert "min-height:0" not in body, "a zero min-height lets the column squash the hologram"


def test_waiting_panel_takes_the_rest_and_keeps_a_floor():
    bodies = _rules(r'\.cm-mod\[data-part="waiting"\]:not\(\[hidden\]\)')
    assert bodies, "no rule for the shown waiting panel"
    body = " ".join(bodies).replace(" ", "")
    assert "flex:11auto" in body, body
    assert re.search(r"min-height:calc\(\d+\*var\(--estate-px\)\)", body), "a floor of about two cards"
    assert "display:flex" in body and "flex-direction:column" in body


def test_waiting_list_scrolls_inside_its_panel():
    bodies = _rules(r'\.cm-mod\[data-part="waiting"\] \.cm-list')
    assert bodies, "no rule for the waiting list"
    body = " ".join(bodies).replace(" ", "")
    assert "flex:11auto" in body and "min-height:0" in body and "max-height:none" in body
    base = " ".join(_rules(r"\.cm-list")).replace(" ", "")
    assert "overflow-y:auto" in base


def test_newest_card_on_top_and_count_is_total():
    js = (VIEWS / "command.js").read_text(encoding="utf-8")
    body = js[js.index("function cmdWaiting"):js.index("function cmdSpend")]
    assert "list.slice().reverse().map(" in body
    assert "${list.length}" in body
