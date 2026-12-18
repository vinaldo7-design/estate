"""DETERMINISTIC EVAL: the Precinct's in-depth sections (views/indepth-precinct.js
and views/indepth-precinct.css).

Decision 0146, step 2 of 5. Six of Gordon's seven sections are drawn by this
module and handed to the shell through indDraw: vitals, did, over_time, learned,
handoffs and rules. The works section belongs to another module. These checks
read the two files as text, as test_indepth_page.py does for the shell: the six
registrations, no read of its own, "not recorded" left to indNone, every name
it adds to the shared scope starting idp, verdicts told apart by three shapes,
and a stylesheet in gunmetal and silver from the room's tokens, square, still,
and free to shrink to 1280 wide."""

from __future__ import annotations

import re

from evals.helpers import css_rules as _rules
from evals.helpers import view_source as _read

KEYS = ("vitals", "did", "over_time", "learned", "handoffs", "rules")
PASS = "M.5 .5h13v13H.5z"
FAIL = "M.75 .75h12.5v12.5H.75zM1 1l12 12M13 1L1 13"
CANNOT_TELL = "M.5 .5h13v13H.5zM.5 4.5l4-4M.5 8.5l8-8M.5 12.5l12-12M4.5 13.5l9-9M8.5 13.5l5-5"
# Colours come from the room alone; sizes, faces and spacing may also use the
# shared scale that test_design_system.py requires of every view stylesheet.
COLOUR_VARS = ("--id-", "--room-")
SCALE_VARS = ("--estate-", "--text-", "--font-weight-", "--face-", "--tracking-",
              "--leading-", "--space-", "--spacing")
COLOUR_PROPS = re.compile(r"^(?:color|background(?:-color)?|border(?:-[a-z]+)*|outline(?:-color)?|fill|stroke)$")


def _js() -> str:
    return _read("indepth-precinct.js")


def _css() -> str:
    return _read("indepth-precinct.css")


def _code() -> str:
    """The script without its comments."""
    text = re.sub(r"/\*.*?\*/", "", _js(), flags=re.DOTALL)
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", text)


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def _decls() -> list[tuple[str, str, str]]:
    out = []
    for sel, body in _rules(_sheet()):
        for part in body.split(";"):
            if ":" in part:
                prop, val = part.split(":", 1)
                out.append((sel.strip(), prop.strip().lower(), val.strip()))
    return out


def test_six_sections_are_registered():
    code = _code()
    found = re.findall(r'^indDraw\("precinct", "([a-z_]+)", (idp\w+)\);$', code, re.MULTILINE)
    assert tuple(k for k, _ in found) == KEYS, f"expected the six sections in order, found {found}"
    for _, fn in found:
        assert re.search(rf"^function {fn}\(", code, re.MULTILINE), f"{fn} is registered but not defined"
    assert code.count("indDraw(") == len(KEYS), "indDraw is called once per section, at the top level"
    assert '"works"' not in code and "'works'" not in code, "works is another module's section"


def test_no_read_of_its_own_and_no_words_for_missing():
    code = _code()
    for call in ("fetch(", "lgFetch(", "postJSON(", "XMLHttpRequest"):
        assert call not in code, f"the shell reads the payload; this module calls no {call}"
    assert "not recorded" not in _js().lower(), "a missing value is drawn by indNone()"
    assert "indNone()" in code
    assert not re.search(r"\.innerHTML\s*=", code), "a draw function returns a string; the shell places it"
    assert not re.search(r"/api/", code)


def test_payload_text_is_escaped():
    code = _code()
    text = code[code.index("function idpText("):]
    assert "return esc(v);" in text[: text.index("\n}\n")]
    assert "esc(" in code[code.index("function idpNum("):][:400]


def test_every_name_it_adds_starts_idp():
    code = _code()
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", code, re.MULTILINE)
    assert names, "no top-level names found"
    bad = [n for n in names if not n.startswith("idp")]
    assert not bad, f"top-level names must start idp: {bad}"
    globals_set = re.findall(r"^window\.(\w+)\s*=", code, re.MULTILINE)
    assert globals_set == ["idpGlyph"], f"the one window global is idpGlyph: {globals_set}"
    classes = [c for attr in re.findall(r'class="([^"$]*)', code) for c in attr.split()]
    assert classes and all(c.startswith("idp-") for c in classes), \
        f"every class the script writes starts idp-: {[c for c in classes if not c.startswith('idp-')]}"
    sheet_classes = re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", _sheet()))
    assert sheet_classes and all(c.startswith("idp") for c in sheet_classes), \
        f"every class the stylesheet styles starts .idp: {[c for c in sheet_classes if not c.startswith('idp')]}"


def test_verdicts_are_three_shapes():
    code = _code()
    for d in (PASS, FAIL, CANNOT_TELL):
        assert f'd: "{d}"' in code, f"missing verdict shape {d}"
    glyph = code[code.index("function idpGlyph("):]
    glyph = glyph[: glyph.index("\n}\n")]
    for part in ('viewBox="0 0 14 14"', 'width="14"', 'height="14"', "aria-label=", "<title>"):
        assert part in glyph, f"idpGlyph must carry {part}"
    flat = re.sub(r"\s+", "", _sheet())
    assert ".idp-g-pass{fill:var(--id-ink);stroke:none}" in flat
    assert ".idp-g-fail{stroke-width:1.5}" in flat
    assert ".idp-g-ct{stroke:var(--id-muted);stroke-width:1.1}" in flat
    assert not re.search(r"\b(?:fill|stroke|stroke-width|color)=", code), "SVG colours come from classes in the CSS"


def test_colours_are_the_rooms_tokens():
    sheet = _sheet()
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", sheet), "no hex colours"
    assert not re.search(r"\b(?:rgba?|hsla?)\(", sheet), "no rgb or hsl colours"
    assert not re.search(r"\b(?:blue|red)\b", sheet), "no blue, no red"
    for name in re.findall(r"var\((--[\w-]+)", sheet):
        assert name.startswith(COLOUR_VARS + SCALE_VARS), f"{name} is not a room or scale token"
    for sel, prop, val in _decls():
        if COLOUR_PROPS.match(prop):
            for name in re.findall(r"var\((--[\w-]+)", val):
                # --estate-px may size a stripe inside a gradient; it is never a colour.
                assert name.startswith((*COLOUR_VARS, "--estate-")), \
                    f"{sel} {prop} takes colour from --id-/--room- only, not {name}"
    for token in ("--id-line-strong", "--id-well"):
        assert f"var({token})" in sheet, f"{token} is used"


def test_square_still_and_shrinks_to_1280():
    decls = _decls()
    radii = [(s, v) for s, p, v in decls if p == "border-radius" and v != "0"]
    assert not radii, f"corners are square: {radii}"
    sheet = _sheet()
    assert "animation" not in sheet and "@keyframes" not in sheet
    assert "transition" not in sheet or "prefers-reduced-motion: no-preference" in sheet
    flat = re.sub(r"\s+", "", sheet)
    assert ".idp-tiles{display:grid;grid-template-columns:repeat(14,minmax(0,1fr));" in flat
    assert re.search(r"@media\(max-width:1100px\)\{\.idp-tiles\{grid-template-columns:repeat\(7,minmax\(0,1fr\)\)\}", flat)
    assert ".idp-scroll{overflow-x:auto;" in flat
    assert ".idp-scroll:focus-visible{outline:2pxsolidvar(--room-white);outline-offset:2px}" in flat
    for s, p, v in decls:
        if p.startswith("grid-") and "fr" in v:
            bare = re.sub(r"minmax\(0,\s*\d*\.?\d+fr\)", "", v)
            assert not re.search(r"\d*\.?\d+fr\b", bare), f"{s}: a grid track is minmax(0, Nfr): {v}"
    assert 'viewBox="0 0 ${g.w} ${h}"' in _code() and "w: 1330, h: 210" in _code()


def test_plain_british_text():
    for name, text in (("js", _js()), ("css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
        assert "golden" not in text.lower(), f"{name} mentions the dropped golden set"
    assert not re.search(r"\b20\d\d-\d\d-\d\d", _code()), "no sample date typed into the script"
