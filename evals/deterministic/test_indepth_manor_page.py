"""DETERMINISTIC EVAL: the Manor's in-depth sections (views/indepth-manor.js and
views/indepth-manor.css).

Decision 0155, step 4 of 5. Six of the Manor's seven sections are drawn by this
module and handed to the shell through indDraw: vitals, did, over_time, learned,
handoffs and rules. The works section belongs to another module. Two checks run
the script in node (skipped without it), one against a filled value and one with
every field null; the rest read the two files as text, as
test_indepth_wing_page.py does: no read of its own, "not recorded" left to
indNone, every name it adds to the shared scope starting idm, and a stylesheet
scoped to the room, in its tokens."""

from __future__ import annotations

import json
import re

from evals.helpers import css_rules as _rules
from evals.helpers import run_node
from evals.helpers import view_source as _read

KEYS = ("vitals", "did", "over_time", "learned", "handoffs", "rules")
SCOPE = '.id-page[data-room="manor"]'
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
    "vitals": {"tiles": [{"key": f"k{i}", "label": f"Tile {i}", "value": i, "unit": "turns",
                          "baseline": i * 2} for i in range(12)]},
    "did": {
        "from": "2026-12-10T00:00:00+00:00", "to": "2026-12-11T00:00:00+00:00",
        "channels": [{"channel": "<b>phone</b>", "count": 8}, {"channel": "chat", "count": 2}],
        "turns": [
            # Half way through the day.
            {"at": "2026-12-10T12:00:00+00:00", "channel": "phone"},
            # Before the window: not drawn.
            {"at": "2026-12-08T12:00:00+00:00", "channel": "chat"},
        ],
        "routes": [{"route": "fast", "count": 6}, {"route": "deep", "count": 4}],
        "escalated": 3, "sticky": 5,
        "logbook": [{"turn": "t-41", "at": "2026-12-10T12:00:00+00:00", "channel": "phone", "route": "fast",
                     "tools": 2, "tokens": 12000, "seconds": 4.5, "outcome": "Booked the table"}],
        "inbox": [{"category": "bills", "label": "Bills", "count": 3},
                  {"category": "news", "label": "Newsletters", "count": 9}],
    },
    "over_time": {"days": 7,
                  "tools": [{"tool": "gmail_search", "calls": 40, "fail": 1, "p50_ms": 300, "p95_ms": 1500}],
                  "models": [{"model": "opus", "turns": 12, "tokens": 5000, "dollars": 1.5}],
                  "cache": [{"day": "2026-12-09", "pct": 50}, {"day": "2026-12-10", "pct": 80}],
                  "dollars": [{"day": "2026-12-09", "dollars": 2.25}, {"day": "2026-12-10", "dollars": 4.5}],
                  "memory": [{"day": "2026-12-10", "hits": 6, "checks": 8}]},
    "learned": {"counts": [{"key": "facts", "label": "Facts", "value": 120, "week_ago": 110}],
                "superseded": [{"before": "Lives in Pune", "after": "Lives in Singapore",
                                "at": "2026-12-09T08:00:00+00:00"}],
                "lessons": [{"text": "Ask before booking", "status": "confirmed"}]},
    "handoffs": {"days": 7,
                 "flows": [{"key": "research", "label": "Research asked", "from": "Alfred", "to": "Donna", "count": 4}],
                 "approvals": [{"id": 17, "tool": "send_email", "verdict": "approved", "minutes": 3}]},
    "rules": {"rules": [{"label": "Sticky minutes", "value": "30"}]},
}

# Every field null, with the number of missing marks each section must draw.
NULLS = {
    # label, value, unit, baseline.
    "vitals": ({"tiles": [{"key": None, "label": None, "value": None, "unit": None, "baseline": None}]}, 3),
    # from, to; the loose turn's two; channel row two; route row two; escalated,
    # sticky; the logbook row's eight; the inbox row's label and count.
    "did": ({"from": None, "to": None,
             "channels": [{"channel": None, "count": None}],
             "turns": [{"at": None, "channel": None}],
             "routes": [{"route": None, "count": None}],
             "escalated": None, "sticky": None,
             "logbook": [{"turn": None, "at": None, "channel": None, "route": None, "tools": None,
                          "tokens": None, "seconds": None, "outcome": None}],
             "inbox": [{"category": None, "label": None, "count": None}]}, 20),
    # days; tools five; models four; cache two; dollars two; memory three.
    "over_time": ({"days": None,
                   "tools": [{"tool": None, "calls": None, "fail": None, "p50_ms": None, "p95_ms": None}],
                   "models": [{"model": None, "turns": None, "tokens": None, "dollars": None}],
                   "cache": [{"day": None, "pct": None}],
                   "dollars": [{"day": None, "dollars": None}],
                   "memory": [{"day": None, "hits": None, "checks": None}]}, 17),
    "learned": ({"counts": [{"key": None, "label": None, "value": None, "week_ago": None}],
                 "superseded": [{"before": None, "after": None, "at": None}],
                 "lessons": [{"text": None, "status": None}]}, 8),
    # days; the flow's label, from, to, count; the approval's four.
    "handoffs": ({"days": None,
                  "flows": [{"key": None, "label": None, "from": None, "to": None, "count": None}],
                  "approvals": [{"id": None, "tool": None, "verdict": None, "minutes": None}]}, 9),
    "rules": ({"rules": [{"label": None, "value": None}]}, 2),
}


def _js() -> str:
    return _read("indepth-manor.js")


def _css() -> str:
    return _read("indepth-manor.css")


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
           'Object.keys(V).map(k => [k, DRAWN["manor/" + k](V[k])]))));')
    return run_node(f"{STUBS}\n{_js()}\n{run}")


def test_the_sheet_draws_six_sections_for_the_manor():
    code = _code()
    found = re.findall(r'^indDraw\("manor", "([a-z_]+)", (idm\w+)\);$', code, re.MULTILINE)
    assert tuple(k for k, _ in found) == KEYS, f"expected the six sections in order, found {found}"
    for _, fn in found:
        assert re.search(rf"^function {fn}\(", code, re.MULTILINE), f"{fn} is registered but not defined"
    assert code.count("indDraw(") == len(KEYS), "indDraw is called once per section, at the top level"
    assert '"works"' not in code and "'works'" not in code, "works is another module's section"

    # Every field of every value goes through a helper that draws indNone for null.
    helpers = ("idmText", "idmNum", "idmPct", "idmSeconds", "idmMs", "idmMinutes", "idmDollars",
               "idmStamp", "idmDay", "idmTools")
    for helper in helpers:
        body = re.search(rf"^function {helper}\(.*?^\}}", code, re.MULTILINE | re.DOTALL)
        assert body and ("return indNone();" in body[0] or "return idmNum(v);" in body[0]), \
            f"{helper} must draw the missing mark"
    through = rf"(?:{'|'.join(helpers)}|idmSpan)"
    for field in ("t.label", "v.from", "v.to", "v.days",
                  "v.escalated", "v.sticky", "t.channel", "c.channel", "c.count", "r.route", "r.count",
                  "r.turn", "r.at", "r.channel", "r.tools", "r.tokens", "r.seconds", "r.outcome", "c.label",
                  "t.tool", "t.calls", "t.fail", "t.p50_ms", "t.p95_ms",
                  "m.model", "m.turns", "m.tokens", "m.dollars", "c.pct", "d.dollars", "r.day",
                  "m.day", "m.hits", "m.checks",
                  "c.value", "c.week_ago", "s.before", "s.after", "s.at", "l.text", "l.status",
                  "f.label", "f.from", "f.to", "f.count", "a.id", "a.tool", "a.verdict", "a.minutes",
                  "r.label", "r.value"):
        assert re.search(rf"\b{through}\({re.escape(field)}\)", code), f"{field} is not drawn through a helper"
    # a tile's figure and unit go through the shared indFigure (indepth.js), which draws the missing mark
    assert "indFigure(t.value, t.unit)" in code


def test_the_sections_run_with_values():
    html = _draw(FILLED)
    for key, out in html.items():
        assert NONE not in out, f"{key} marks a recorded field as missing: {out}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", out), f"{key}: {out}"

    vitals = html["vitals"]
    assert vitals.count('class="idm-tile"') == 12
    assert vitals.count("vs baseline") == 12 and "vs baseline 0<" in vitals, "a baseline of 0 is still drawn"

    did = html["did"]
    for head in ("TIME", "CHANNEL", "ROUTE", "TOOLS", "TOKENS", "TOOK", "WHAT CAME OF IT"):
        assert f">{head}</th>" in did, f"missing column {head}"
    ticks = re.findall(r'<line class="idm-tick" x1="([\d.]+)"', did)
    assert len(ticks) == 1 and abs(float(ticks[0]) - 500) < 0.01, "only the turn in the window, in true time"
    assert 'style="width:100%"' in did and 'style="width:25%"' in did, "bars are measured against the most"
    assert did.index("Newsletters") < did.index("Bills"), "the funnel runs from the most to the least"
    assert "&lt;b&gt;phone" in did and "<b>" not in did, "payload text is escaped"
    for text in ("Booked the table", "12,000", "4.5 s", ">3<", ">5<", "t-41"):
        assert text in did

    over = html["over_time"]
    for head in ("TOOL", "CALLS", "FAIL", "P50", "P95", "MODEL", "TURNS", "TOK", "$"):
        assert f">{head}</th>" in over, f"missing column {head}"
    for text in ("gmail_search", "1,500 ms", "$1.50", "80%", "$4.50", "10 Dec", 'style="height:80%"', "6", "8"):
        assert text in over

    learned = html["learned"]
    for head in ("BEFORE", "AFTER", "FROM"):
        assert f">{head}</th>" in learned
    for text in ("week ago 110", "Lives in Singapore", "Ask before booking", "confirmed"):
        assert text in learned

    handoffs = html["handoffs"]
    for head in ("NO.", "CLASS", "VERDICT", "TOOK"):
        assert f">{head}</th>" in handoffs
    for text in ("Alfred", "Donna", ">4<", "send_email", "approved", "3 min", ">17<"):
        assert text in handoffs
    assert "<dt>Sticky minutes</dt><dd>30</dd>" in html["rules"]


def test_every_null_field_reads_not_recorded():
    empty = _draw({key: value for key, (value, _) in NULLS.items()})
    for key, (_, marks) in NULLS.items():
        assert empty[key].count(NONE) == marks, f"{key} draws {empty[key].count(NONE)} marks, not {marks}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", empty[key]), f"{key}: {empty[key]}"
    assert f"vs baseline {NONE}" in empty["vitals"], "a null baseline still draws its line, with the mark"

    # Empty lists draw one mark each, never a bare table head.
    bare = _draw({"did": {"from": None, "to": None, "channels": [], "turns": [], "routes": [],
                          "escalated": 0, "sticky": 0, "logbook": [], "inbox": []}})
    assert bare["did"].count(NONE) == 7 and "<table" not in bare["did"]


def test_no_read_of_its_own_and_no_words_for_missing():
    code = _code()
    for call in ("fetch(", "lgFetch(", "postJSON(", "XMLHttpRequest", "localStorage", "sessionStorage"):
        assert call not in code, f"the shell reads the payload; this module calls no {call}"
    assert "not recorded" not in _js().lower(), "a missing value is drawn by indNone()"
    assert "innerHTML" not in code, "a draw function returns a string; the shell places it"
    assert not re.search(r"/api/", code)


def test_every_name_it_adds_starts_idm():
    code = _code()
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", code, re.MULTILINE)
    assert names, "no top-level names found"
    bad = [n for n in names if not n.startswith("idm")]
    assert not bad, f"top-level names must start idm: {bad}"
    assert not re.search(r"^window\.", code, re.MULTILINE)
    classes = [c for attr in re.findall(r'class="([^"$]*)', code) for c in attr.split()]
    assert classes and all(c.startswith("idm-") for c in classes), \
        f"every class the script writes starts idm-: {[c for c in classes if not c.startswith('idm-')]}"
    assert not re.search(r"\b(?:fill|stroke|stroke-width|color)=", code), "SVG colours come from classes in the CSS"


def test_the_sheet_is_scoped_to_the_manor():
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
    assert ".idm-scroll:focus-visible{outline:2pxsolidvar(--id-ink);" in flat
    assert ".idm-scroll{overflow-x:auto;" in flat
    assert ".idm-tiles{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));" in flat
    assert all(int(w) < 1280 for w in re.findall(r"max-width:\s*(\d+)px", sheet)), "no narrow layout at 1280"
    for _, p, v in decls:
        if p in ("width", "min-width"):
            assert not re.search(r"\b(?:1[3-9]\d\d|[2-9]\d\d\d)px", v), f"no fixed width over 1280: {v}"
    for s, p, v in decls:
        if p.startswith("grid-") and "fr" in v:
            bare = re.sub(r"minmax\(0,\s*\d*\.?\d+fr\)", "", v)
            assert not re.search(r"\d*\.?\d+fr\b", bare), f"{s}: a grid track is minmax(0, Nfr): {v}"


def test_plain_british_text():
    for name, text in (("js", _js()), ("css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    assert not re.search(r"\b20\d\d-\d\d-\d\d", _code()), "no sample date typed into the script"


def test_ticks_rise_with_the_route_and_a_legend_counts_them():
    turn = {"channel": "phone"}
    did = {**FILLED["did"], "turns": [
        {**turn, "at": "2026-12-10T06:00:00+00:00", "route": "quick", "escalated": False},
        {**turn, "at": "2026-12-10T07:00:00+00:00", "route": "deep", "escalated": True},
        {**turn, "at": "2026-12-10T08:00:00+00:00", "route": "deep", "escalated": False},
        {**turn, "at": "2026-12-10T09:00:00+00:00", "route": None, "escalated": None},
    ]}
    out = _draw({**FILLED, "did": did})["did"]
    tops = re.findall(r'<line class="idm-tick" x1="[\d.]+" y1="(\d+)"[^>]*data-route="(\w*)"', out)
    height = {route: int(y) for y, route in tops}
    assert height["deep"] < height[""] < height["quick"], "deep is full height, quick short"
    assert out.count('class="idm-esc"') == 1
    legend = re.sub(r"<[^>]+>", " ", re.search(r'<p class="idm-legend".*?</p>', out, re.DOTALL)[0])
    assert re.sub(r"\s+", " ", legend).strip() == "quick 1 standard 0 deep 2 escalated 1"
