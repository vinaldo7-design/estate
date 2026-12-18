"""Static pins for the Precinct's How it works section (decision 0146).

views/indepth-precinct-works.js draws the one blind review or estate
inspection, and the four duty panels, through the shell's indDraw. These
tests read the source as text: one registration, both kinds, no fetching, no
typed 'not recorded', idw names only, verdicts by shape, and a stylesheet
coloured from the room's tokens alone.
"""

from __future__ import annotations

import re

from evals.helpers import view_source as _read

JS = "indepth-precinct-works.js"
CSS = "indepth-precinct-works.css"

# Var families the stylesheet may read: the room and page colours, the estate
# pixel, and the shared scale the design-system test requires.
_SCALE = ("--space-", "--spacing", "--text-", "--face-", "--tracking-", "--font-weight-", "--leading-")


def _code() -> str:
    text = re.sub(r"/\*.*?\*/", "", _read(JS), flags=re.DOTALL)
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", text)


def _sheet() -> str:
    return re.sub(r"/\*.*?\*/", "", _read(CSS), flags=re.DOTALL)


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def test_works_is_registered():
    calls = re.findall(r"\bindDraw\s*\(([^)]*)\)", _code())
    assert len(calls) == 1, calls
    assert re.match(r"""\s*["']precinct["']\s*,\s*["']works["']\s*,\s*idwWorks\s*$""", calls[0]), calls[0]


def test_both_kinds_are_drawn():
    code = _code()
    assert re.search(r"""kind\s*===\s*["']review["']""", code)
    assert re.search(r"""kind\s*===\s*["']estate["']""", code)
    assert "Blind review" in code and "Daily inspection" in code


def test_no_typed_none_and_no_fetching():
    code = _code()
    assert "not recorded" not in code.lower()
    for word in ("fetch(", "lgFetch", "postJSON"):
        assert word not in code, word
    assert "/api/" not in code


def test_top_level_names_start_idw():
    names = re.findall(r"(?m)^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", _code())
    assert names
    assert [n for n in names if not n.lower().startswith("idw")] == []


def test_classes_start_idw():
    code = _code()
    js_classes = [c for attr in re.findall(r'class="([^"$]*)"', code) for c in attr.split()]
    assert js_classes
    assert [c for c in js_classes if not c.startswith("idw-")] == []
    css_classes = re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", _sheet()))
    assert css_classes
    assert [c for c in css_classes if not c.startswith("idw-")] == []


def test_css_colours_are_room_tokens():
    sheet = _sheet()
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", sheet)
    assert not re.search(r"\b(?:rgba?|hsla?)\(", sheet)
    for name in re.findall(r"var\((--[\w-]+)", sheet):
        assert name.startswith(("--id-", "--room-", "--estate-", *_SCALE)), name
    flat = _flat(sheet)
    for value in re.findall(r"(?:color|background|border[\w-]*|outline|fill|stroke):([^;}]+)", flat):
        for name in re.findall(r"var\((--[\w-]+)", value):
            assert name.startswith(("--id-", "--room-")), (name, value)
    for word in ("blue", "red"):
        assert not re.search(rf"\b{word}\b", sheet), word


def test_js_draws_no_colour():
    code = _code()
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", code)
    assert not re.search(r"\b(?:fill|stroke)=", code)


def test_no_radius_and_no_motion():
    sheet = _flat(_sheet())
    for value in re.findall(r"border-radius:([^;}]+)", sheet):
        assert value == "0", value
    assert "@keyframes" not in sheet
    assert not re.search(r"(?<!-)animation:(?!none)", sheet)
    assert "outline:2pxsolidvar(--room-white);outline-offset:2px" in sheet


def test_wide_parts_do_not_overflow():
    sheet = _flat(_sheet())
    assert "repeat(2,minmax(0,1fr))" in sheet
    assert "overflow-x:auto" in sheet
    assert ".idw-flow{display:block;width:100%" in sheet
    assert "IDW_FLOW_W = 1330" in _code()


def test_verdict_shapes():
    code = _code()
    assert '<rect class="idw-g-fill"' in code
    assert "M.75 .75h12.5v12.5H.75zM1 1l12 12M13 1L1 13" in code
    assert "M.5 .5h13v13H.5zM.5 4.5l4-4M.5 8.5l8-8M.5 12.5l12-12M4.5 13.5l9-9M8.5 13.5l5-5" in code
    assert "<title>" in code and "aria-label=" in code
    assert 'viewBox="0 0 14 14"' in code
    sheet = _flat(_sheet())
    assert ".idw-g-cross{fill:none;stroke:var(--id-ink);stroke-width:1.5}" in sheet
    assert ".idw-g-hatch{fill:none;stroke:var(--id-ink);stroke-width:1.1}" in sheet
    assert "stroke-dasharray:54" in sheet


def test_payload_text_is_escaped():
    code = _code()
    for field in ("subject", "reason", "label", "decision", "item", "name"):
        assert not re.search(rf"\$\{{\s*\w+\.{field}\s*\}}", code), field


def test_no_sample_data():
    code = _code()
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", code)
    assert not re.search(r"\bPR\s*#?\d", code)


def test_house_style():
    for text in (_read(JS), _read(CSS)):
        assert "—" not in text and "&mdash;" not in text
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text)
        assert ("gold" + "en") not in text.lower()
