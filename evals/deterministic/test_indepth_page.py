"""DETERMINISTIC EVAL: the in-depth pages' shell (views/indepth.js, views/indepth.css).

Decision 0145, step 1 of 5. One page per room draws the seven numbered sections
of GET /api/indepth/<room>, and every value the payload does not hold is drawn
as "not recorded" by one function, indNone. These checks read the two files as
text, as test_rooms_page.py does for the Overview: the one read, the room that
an unknown address falls back to, the frame of each section with its two corner
ticks, the picker in How it works, no figure typed into the script, the names
each file may use in the shared global scope, and a stylesheet that takes every
colour from the --room-* tokens, keeps keyboard focus, stops for reduced motion
and lets no section overflow. The data module (estate/ops/indepth.py) is not
imported: the page is pinned against the payload's shape in the decision alone."""

from __future__ import annotations

import re

from evals.helpers import js_block as _body
from evals.helpers import view_source as _read

ROOMS = ("manor", "wing", "library", "precinct")
PARTS = ("ground", "accent", "fill", "ink", "muted", "line")
TITLES = ("Vitals", "What it did", "How it works", "Machinery over time",
          "What it learned", "Handoffs", "Rules in force")


def _js() -> str:
    return _read("indepth.js")


def _css() -> str:
    return _read("indepth.css")


def _code() -> str:
    """The script without its comments."""
    text = re.sub(r"/\*.*?\*/", "", _js(), flags=re.DOTALL)
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", text)


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def _flat() -> str:
    return re.sub(r"\s+", "", _sheet())


def _strings(code: str) -> list[str]:
    return [a or b or c for a, b, c in re.findall(r'"([^"\\\n]*)"|\'([^\'\\\n]*)\'|`([^`]*)`', code)]


def test_a_missing_value_is_drawn_as_not_recorded():
    code = _code()
    assert re.search(r"^function indNone\(\)\{", code, re.MULTILINE), "indNone is not defined"
    assert code.count("not recorded") == 1, "the words are written once, inside indNone"
    assert '<span class="id-none">not recorded</span>' in _body(code, "function indNone(")
    value = _body(code, "function indValue(")
    assert re.search(r"v == null", value) and 'v === ""' in value, "null, undefined and empty are missing"
    assert "return indNone();" in value
    assert "esc(v)" in value, "a present value is escaped"
    # each section's body goes through indBody, which gives a missing value to indValue
    assert re.search(r'<div class="id-sec-body">\$\{indBody\(room, s\)\}</div>', code)
    body = _body(code, "function indBody(")
    assert 'if (s.value == null || typeof fn !== "function") return indValue(s.value);' in body


def test_a_built_room_draws_its_own_sections():
    code = _code()
    assert "const IND_DRAW = {};" in code
    assert 'IND_DRAW[room + "/" + key] = fn;' in _body(code, "function indDraw(")
    body = _body(code, "function indBody(")
    assert 'const fn = IND_DRAW[room + "/" + s.key];' in body
    assert body.rstrip().rstrip("}").rstrip().endswith("return fn(s.value);")
    assert "sections.map(s => indSection(s, d.picker, room))" in _body(code, "function indPage(")


def test_choosing_in_the_picker_reads_the_room_again():
    code = _code()
    assert "const IND_PICK = {};" in code
    handler = _body(code, 'document.addEventListener("change",')
    assert 'el.matches(".id-select")' in handler and 'el.closest(".id-page")' in handler
    assert "IND_PICK[page.dataset.room] = el.value;" in handler and "lgRedraw();" in handler
    view = _body(code, "VIEWS.indepth = lgView(")
    assert 'const pick = IND_PICK[room] || "";' in view
    assert '(pick ? "?pick=" + encodeURIComponent(pick) : "")' in view


def test_the_view_is_registered_and_reads_only_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.indepth = lgView\(sub => \{", code, re.MULTILINE)
    assert 'const IND_ROOMS = ["manor", "wing", "library", "precinct"];' in code
    assert 'const IND_URL = "/api/indepth/";' in code
    assert re.search(r'lgFetch\("indepth-" \+ room \+ pick, IND_URL \+ room \+ \(pick \?', code)
    # the room's read, and (decision 0157) the voice block's status read and its consent click
    assert code.count("lgFetch(") == 2
    assert 'lgFetch("indvoice-" + room_voice.agent, room_voice.url)' in code
    assert re.findall(r"postJSON\([^,]+", code) == ['postJSON("/api/voice/consent"']
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon", code)
    # loading and a failed read, as the other views say them
    assert "lgLoading(" in code and "lgFailed(" in code and "d.error" in code


def test_an_unknown_room_falls_back_to_the_manor():
    view = _body(_code(), "VIEWS.indepth = lgView(")
    assert 'const room = IND_ROOMS.includes(sub) ? sub : "manor";' in view


def test_the_frame_of_each_section():
    code = _code()
    page = _body(code, "function indPage(")
    assert '<div class="id-page" data-room="${room}">' in page
    for cls in ("id-who", "id-room", "id-tag", "id-grid"):
        assert f'class="{cls}"' in page, cls
    assert '<h1 class="id-who">' in page and ', in depth' in page
    assert "d.sections" in page and ".map(" in page
    sec = _body(code, "function indSection(")
    assert '<section class="id-sec" data-section="${key}" aria-labelledby="id-h-${key}">' in sec
    assert '<i class="id-tick id-tick-a" aria-hidden="true"></i>' in sec
    assert '<i class="id-tick id-tick-b" aria-hidden="true"></i>' in sec
    assert '<h2 class="id-sec-title" id="id-h-${key}"><span class="id-n">${esc(s.n)}</span> ${esc(s.title)}</h2>' in sec
    # the numbers and titles come from the payload, never from the script
    for title in TITLES:
        assert title not in code, f"a section title is typed into the script: {title}"


def test_the_picker_is_a_labelled_select_disabled_without_options():
    code = _code()
    pick = _body(code, "function indPicker(")
    assert '<label class="id-pick">' in pick and "Pick a ${esc(unit)}" in pick
    assert '<select class="id-select" ${options.length ? "" : "disabled"}>' in pick
    assert "no ${esc(unit)} recorded" in pick
    assert "esc(o.id)" in pick and "esc(o.label)" in pick
    # it sits in the head of How it works only
    assert re.search(r's\.key === "works" \? indPicker\(', code)


def test_no_figure_is_typed_into_the_script():
    for text in _strings(_code()):
        # heading tags (<h1>, </h2>) are markup, not figures
        bare = re.sub(r"</?h\d", "", text)
        assert not re.search(r"\d", bare), f"a figure in a string: {text!r}"


def test_names_keep_to_the_page():
    top = r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)"
    names = re.findall(top, _js(), re.MULTILINE)
    assert names and all(n.startswith(("ind", "IND")) for n in names), names
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("id-") for c in js_classes), sorted(js_classes)
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", _sheet())))
    assert classes and all(c.startswith("id-") for c in classes), sorted(c for c in classes if not c.startswith("id-"))


def test_the_sheet_takes_its_colours_from_the_room_tokens():
    for name, text in (("indepth.js", _js()), ("indepth.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
    flat = _flat()
    for room in ROOMS:
        rule = re.search(rf'\.id-page\[data-room="{room}"\]\{{([^}}]*)\}}', flat)
        assert rule, f"no rule for {room}"
        for part in PARTS:
            assert f"--id-{part}:var(--room-{room}-{part})" in rule.group(1), f"{room}: --id-{part}"
    page = re.search(r"\.id-page\{([^}]*)\}", flat).group(1)
    for face, token in (("display", "display"), ("sans", "text"), ("mono", "mono")):
        assert f"--face-{face}:var(--room-face-{token})" in page
    assert "calc(1440*var(--estate-px))" in page
    # every colour a rule uses is a local or a room token
    for value in re.findall(r"(?:color|background|border[\w-]*|outline):([^;}]+)", flat):
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--id-", "--room-")), f"a colour that is not a room token: {value}"


def test_focus_reduced_motion_and_no_overflow():
    flat = _flat()
    assert re.search(r"select:focus-visible[^{]*\{outline:2pxsolidvar\(--room-white\)", flat)
    assert not re.search(r"outline:(none|0)\b", flat)
    assert "@media(prefers-reduced-motion:reduce){.id-page,.id-page*{animation:none;transition:none}}" in flat
    sec = re.search(r"\.id-sec\{([^}]*)\}", flat).group(1)
    assert "min-width:0" in sec and "position:relative" in sec
    assert "grid-template-columns:repeat(12,minmax(0,1fr))" in flat
    narrow = flat[flat.index("@media(max-width:1100px)"):]
    assert "gridcolumn:span12" in narrow.replace("-", "").replace(" ", "")
    for value in re.findall(r"border-radius:([^;}]+)", flat):
        assert value == "0"


def test_copy_rules():
    for name, text in (("indepth.js", _js()), ("indepth.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
