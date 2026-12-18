"""DETERMINISTIC EVAL: the Wing's in-depth sections (views/indepth-wing.js and
views/indepth-wing.css).

Decision 0154, step 3 of 5. Six of Fox's seven sections are drawn by this module
and handed to the shell through indDraw: vitals, did, over_time, learned,
handoffs and rules. The works section belongs to another module. One check
runs the script in node (skipped without it) against a filled value and one with
every field null; the rest read the two files as text, as
test_indepth_precinct_page.py does: no
read of its own, "not recorded" left to indNone, every name it adds to the
shared scope starting idf, and a stylesheet scoped to the room, in its tokens."""

from __future__ import annotations

import json
import re

from evals.helpers import css_rules as _rules
from evals.helpers import run_node
from evals.helpers import view_source as _read

KEYS = ("vitals", "did", "over_time", "learned", "handoffs", "rules")
SCOPE = '.id-page[data-room="wing"]'
TOKENS = {f"--id-{n}" for n in ("ground", "accent", "fill", "ink", "muted", "line", "line-strong", "well")}
SCALE_VARS = ("--estate-", "--text-", "--font-weight-", "--face-", "--tracking-",
              "--leading-", "--space-", "--spacing")
COLOUR_PROPS = re.compile(r"^(?:color|background(?:-color)?|border(?:-[a-z]+)*|outline(?:-color)?|fill|stroke)$")
NAMED = r"(?<![\w-])(?:black|white|blue|red|green|grey|gray|navy|silver|yellow|orange|cyan|currentcolor)(?![\w-])"

NONE = "<i>NONE</i>"
STUBS = """
const DRAWN = {};
function indDraw(room, key, fn){ DRAWN[room + "/" + key] = fn; }
function indNone(){ return "<i>NONE</i>"; }
function esc(v){ return String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
""" + re.search(r"^function indFigure\(.*?^\}\n", _read("indepth.js"), re.MULTILINE | re.DOTALL)[0]

FILLED = {
    "vitals": {"tiles": [{"key": f"k{i}", "label": f"Tile {i}", "value": i, "unit": "jobs"} for i in range(14)]},
    "did": {
        "from": "2026-11-27T00:00:00+00:00", "to": "2026-12-11T00:00:00+00:00",
        "lanes": [
            # Half way through the seven days, for one day.
            {"job": 3, "label": "J3", "title": "Call greeting change", "status": "live", "start": "2026-12-07T12:00:00+00:00",
             "end": "2026-12-08T12:00:00+00:00", "by": "<b>opus</b>"},
            # Ended before the seven days began: not drawn.
            {"job": 1, "label": "J1", "title": "Old job", "status": "failed", "start": "2026-11-28T00:00:00+00:00",
             "end": "2026-11-29T00:00:00+00:00", "by": "sonnet"},
        ],
        "moves": [{"at": "2026-12-08T12:00:00+00:00", "job": 3, "move": "Live", "why": "shipped"}],
        "statuses": [{"status": "needs_you", "share": 50.0, "entered": 2, "total_min": 30, "median_min": 15}],
    },
    "over_time": {"days": 14,
                  "stages": [{"stage": "plan", "tokens": 1200, "calls": 3, "failures": 0}],
                  "models": [{"model": "opus", "tokens": 5000, "cached": 4000, "dollars": 1.5}],
                  "rungs": [{"model": "Sonnet", "slices": 4, "merged": 3, "back": 1}]},
    "learned": {"recipes": [{"name": "add a view", "status": "proven", "stale": "files moved"}],
                "audits": [{"name": "audit-2026-12-09.md", "day": "2026-12-09"},
                           {"name": "audit-2026-12-10.md", "day": "2026-12-10"}]},
    "handoffs": {"days": 14, "flows": [
        {"key": "jobs", "label": "Jobs taken on", "from": "Mr Nair", "to": "Fox", "count": 7}]},
    "rules": {"rules": [{"label": "Builders at once", "value": "3"}]},
}

# Every field null, with the number of missing marks each section must draw.
NULLS = {
    "vitals": ({"tiles": [{"key": None, "label": None, "value": None, "unit": None}]}, 2),
    # from, to; the lane's by, label, status, start (twice: track and times), end;
    # the move's four; the status row's five. A lane needs `to` to be placed.
    "did": ({"from": None, "to": "2026-12-11T00:00:00+00:00",
             "lanes": [{"job": None, "label": None, "title": None, "status": None, "start": None, "end": None, "by": None}],
             "moves": [{"at": None, "job": None, "move": None, "why": None}],
             "statuses": [{"status": None, "share": None, "entered": None, "total_min": None,
                           "median_min": None}]}, 17),
    "over_time": ({"days": None,
                   "stages": [{"stage": None, "tokens": None, "calls": None, "failures": None}],
                   "models": [{"model": None, "tokens": None, "cached": None, "dollars": None}],
                   "rungs": [{"model": None, "slices": None, "merged": None, "back": None}]}, 13),
    "learned": ({"recipes": [{"name": None, "status": None, "stale": None}],
                 "audits": [{"name": None, "day": None}]}, 5),
    "handoffs": ({"days": None, "flows": [
        {"key": None, "label": None, "from": None, "to": None, "count": None}]}, 5),
    "rules": ({"rules": [{"label": None, "value": None}]}, 2),
}


def _js() -> str:
    return _read("indepth-wing.js")


def _css() -> str:
    return _read("indepth-wing.css")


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


def _draw(values: dict) -> dict[str, str]:
    """Each section's HTML for those values, drawn by the script in node."""
    run = (f"const V = {json.dumps(values)};\n"
           "console.log(JSON.stringify(Object.fromEntries("
           'Object.keys(V).map(k => [k, DRAWN["wing/" + k](V[k])]))));')
    return run_node(f"{STUBS}\n{_js()}\n{run}")


def test_the_sheet_draws_six_sections_for_the_wing():
    code = _code()
    found = re.findall(r'^indDraw\("wing", "([a-z_]+)", (idf\w+)\);$', code, re.MULTILINE)
    assert tuple(k for k, _ in found) == KEYS, f"expected the six sections in order, found {found}"
    for _, fn in found:
        assert re.search(rf"^function {fn}\(", code, re.MULTILINE), f"{fn} is registered but not defined"
    assert code.count("indDraw(") == len(KEYS), "indDraw is called once per section, at the top level"
    assert '"works"' not in code and "'works'" not in code, "works is another module's section"

    # Every field of every value goes through a helper that draws indNone for null.
    helpers = ("idfText", "idfNum", "idfPct", "idfMinutes", "idfDollars", "idfStatus", "idfStamp")
    for helper in helpers:
        body = re.search(rf"^function {helper}\(.*?^\}}", code, re.MULTILINE | re.DOTALL)
        assert body and "return indNone();" in body[0], f"{helper} must draw the missing mark"
    through = rf"(?:{'|'.join(helpers)}|idfSpan)"
    for field in ("t.label", "v.from", "v.to", "v.days",
                  "lane.by", "lane.label", "lane.title", "lane.status", "lane.start", "lane.end",
                  "m.at", "m.job", "m.move", "m.why",
                  "s.status", "s.share", "s.entered", "s.total_min", "s.median_min",
                  "s.stage", "s.tokens", "s.calls", "s.failures",
                  "m.model", "m.tokens", "m.cached", "m.dollars",
                  "r.model", "r.slices", "r.merged", "r.back", "r.name", "r.status", "r.stale",
                  "a.name", "day", "f.label", "f.from", "f.to", "f.count", "r.label", "r.value"):
        assert re.search(rf"\b{through}\({re.escape(field)}\)", code), f"{field} is not drawn through a helper"
    # a tile's figure and unit go through the shared indFigure (indepth.js), which draws the missing mark
    assert "indFigure(t.value, t.unit)" in code


def test_the_sections_run_with_values_and_with_nulls():
    html = _draw(FILLED)
    for key, out in html.items():
        assert NONE not in out, f"{key} marks a recorded field as missing: {out}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", out), f"{key}: {out}"
    assert html["vitals"].count('class="idf-tile"') == 14

    did = html["did"]
    for head in ("WHEN", "MOVE", "WHY OR WHO", "STATUS", "SHARE", "ENTERED", "TOTAL", "MEDIAN"):
        assert f">{head}</th>" in did, f"missing column {head}"
    assert did.count('<li class="idf-lane">') == 1, "only the job inside the seven days has a lane"
    bar = re.search(r'<rect class="idf-bar idf-s-done" x="([\d.]+)" y="\d+" width="([\d.]+)"', did[did.index("<li"):])
    assert bar, "the live job's bar takes its status class"
    assert abs(float(bar[1]) - 500) < 0.01 and abs(float(bar[2]) - 1000 / 7) < 0.01, "bars are in true time"
    assert did.index("idf-lane-name") < did.index("idf-lane-track") and "Call greeting change" in did
    assert did.index("idf-lane-by") < did.index("idf-lane-track"), "by sits at the lane's left"
    assert "&lt;b&gt;opus" in did and "<b>" not in did, "payload text is escaped"

    for text in ("plan", "1,200", "$1.50", "4,000", "Sonnet"):
        assert text in html["over_time"]
    assert "proven" in html["learned"]
    assert html["learned"].index("<dt>2026-12-10") < html["learned"].index("<dt>2026-12-09")
    for text in ("Mr Nair", "Fox", ">7<"):
        assert text in html["handoffs"]
    assert "<dt>Builders at once</dt><dd>3</dd>" in html["rules"]

    empty = _draw({key: value for key, (value, _) in NULLS.items()})
    for key, (_, marks) in NULLS.items():
        assert empty[key].count(NONE) == marks, f"{key} draws {empty[key].count(NONE)} marks, not {marks}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", empty[key]), f"{key}: {empty[key]}"


def test_no_read_of_its_own_and_no_words_for_missing():
    code = _code()
    for call in ("fetch(", "lgFetch(", "postJSON(", "XMLHttpRequest"):
        assert call not in code, f"the shell reads the payload; this module calls no {call}"
    assert "not recorded" not in _js().lower(), "a missing value is drawn by indNone()"
    assert "innerHTML" not in code, "a draw function returns a string; the shell places it"
    assert not re.search(r"/api/", code)


def test_every_name_it_adds_starts_idf():
    code = _code()
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", code, re.MULTILINE)
    assert names, "no top-level names found"
    bad = [n for n in names if not n.startswith("idf")]
    assert not bad, f"top-level names must start idf: {bad}"
    assert not re.search(r"^window\.", code, re.MULTILINE)
    classes = [c for attr in re.findall(r'class="([^"$]*)', code) for c in attr.split()]
    assert classes and all(c.startswith("idf-") for c in classes), \
        f"every class the script writes starts idf-: {[c for c in classes if not c.startswith('idf-')]}"
    assert not re.search(r"\b(?:fill|stroke|stroke-width|color)=", code), "SVG colours come from classes in the CSS"


def test_the_sheet_is_scoped_to_the_wing():
    rules = _rules(_sheet())
    assert rules
    for sel, _ in rules:
        for part in sel.split(","):
            assert part.strip().startswith(SCOPE + " "), f"{part} is not scoped under {SCOPE}"


def test_colours_are_the_rooms_tokens():
    sheet = _sheet()
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", sheet), "no hex colours"
    assert not re.search(r"\b(?:rgba?|hsla?)\(", sheet), "no rgb or hsl colours"
    for name in re.findall(r"var\((--[\w-]+)", sheet):
        assert name in TOKENS or name.startswith(SCALE_VARS), f"{name} is not a room or scale token"
    for sel, prop, val in _decls():
        if COLOUR_PROPS.match(prop):
            assert not re.search(NAMED, val, re.IGNORECASE), f"{sel} {prop} names a colour: {val}"
            for name in re.findall(r"var\((--[\w-]+)", val):
                assert name in TOKENS or name == "--estate-px", f"{sel} {prop} takes colour from --id- only"


def test_square_focusable_still_and_holds_at_1280():
    decls = _decls()
    assert not [(s, v) for s, p, v in decls if p == "border-radius" and v != "0"], "corners are square"
    sheet = _sheet()
    assert "animation" not in sheet and "@keyframes" not in sheet
    flat = re.sub(r"\s+", "", sheet)
    assert re.search(r"@media\(prefers-reduced-motion:reduce\)\{[^{}]*\{transition:none\}\}", flat)
    assert ".idf-scroll:focus-visible{outline:2pxsolidvar(--id-ink);" in flat
    assert ".idf-scroll{overflow-x:auto;" in flat
    assert ".idf-tiles{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));" in flat
    assert all(int(w) < 1280 for w in re.findall(r"max-width:\s*(\d+)px", sheet)), "no narrow layout at 1280"
    for s, p, v in decls:
        if p.startswith("grid-") and "fr" in v:
            bare = re.sub(r"minmax\(0,\s*\d*\.?\d+fr\)", "", v)
            assert not re.search(r"\d*\.?\d+fr\b", bare), f"{s}: a grid track is minmax(0, Nfr): {v}"


def test_plain_british_text():
    for name, text in (("js", _js()), ("css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    assert not re.search(r"\b20\d\d-\d\d-\d\d", _code()), "no sample date typed into the script"
