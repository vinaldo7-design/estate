"""DETERMINISTIC EVAL: the Library's in-depth sections (views/indepth-library.js
and views/indepth-library.css).

Decision 0156, step 5 of 5. Six of the Library's seven sections are drawn by
this module and handed to the shell through indDraw: vitals, did, over_time,
learned, handoffs and rules. The works section belongs to another module. Two
checks run the script in node (skipped without it), one against a filled value
and one with every field null; the rest read the two files as text, as
test_indepth_manor_page.py does: no read of its own, "not recorded" left to
indNone, every name it adds to the shared scope starting idl, and a stylesheet
scoped to the room, in its tokens."""

from __future__ import annotations

import json
import re

from evals.helpers import css_rules as _rules
from evals.helpers import run_node
from evals.helpers import view_source as _read

KEYS = ("vitals", "did", "over_time", "learned", "handoffs", "rules")
SCOPE = '.id-page[data-room="library"]'
TOKENS = {f"--id-{n}" for n in ("ground", "accent", "fill", "ink", "muted", "line", "line-strong", "well")} | {
    f"--room-library-{n}" for n in ("ground", "accent", "fill", "ink", "muted", "line")}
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

TILE_KEYS = ("finished", "run_minutes", "tokens", "pages", "searches", "refusals", "reader_turns",
             "findings", "repeats", "kept", "requests_filed", "cache_hit", "dollars", "sourcing")
AT = "2026-12-10T02:00:00+00:00"

FILLED = {
    "vitals": {"tiles": [
        {"key": "finished", "label": "Finished", "value": AT, "unit": "clock", "baseline": AT},
        *({"key": k, "label": f"Tile {k}", "value": i, "unit": "units", "baseline": i * 2}
          for i, k in enumerate(TILE_KEYS[1:])),
    ]},
    "did": {
        "run": {"id": 41, "day": "2026-12-10", "status": "done", "started": AT, "ended": AT,
                "minutes": 37, "tokens": 12000, "budget": 48000, "budget_pct": 25,
                "window": [AT, AT], "briefed": 3, "note": "<b>quiet</b> night"},
        "stages": [{"key": "read", "label": "Reading", "from": AT, "to": AT, "minutes": 12, "tokens": 9000}],
        "desks": [{"desk": "markets", "title": "Markets", "state": "capped", "found": 7, "kept": 2}],
        "log": [{"at": AT, "stage": "read", "what": "Opened the filings"}],
    },
    "over_time": {
        "nights": [
            {"id": 40, "day": "2026-12-09", "status": "done", "minutes": 30, "tokens": 5000,
             "budget_pct": 10, "findings": 4, "kept": 1, "ended": AT},
            {"id": 41, "day": "2026-12-10", "status": "done", "minutes": 37, "tokens": 10000,
             "budget_pct": 25, "findings": 7, "kept": 2, "ended": AT},
        ],
        "stages": [{"key": "read", "label": "Reading", "calls": 20, "failed": 1, "p50": 300,
                    "p95": 1500, "tokens": 9000}],
        "tools": [{"tool": "web_search", "calls": 40, "failed": 0, "p50": 200, "p95": 900}],
        "models": [{"model": "opus", "tokens": 8000, "share": 80}],
        "cache_hit": 64, "dollars": 1.5, "share_of_daily": 8,
    },
    "learned": {
        "stores": [{"key": "findings", "label": "Findings", "before": 110, "after": 120}],
        "patterns": [{"topic": "Chip supply", "weeks": 3, "this_week": 5, "label": "rising"}],
        "thumbs": {"since": "2026-12-01", "desks": [{"desk": "markets", "title": "Markets", "up": 6, "down": 1}]},
        # The contract holds sourcing at None; a value here keeps this fixture free of marks.
        "sourcing": "two sources each",
        "predictions": [{"prediction": "Rates hold", "made": "2026-12-01", "check_by": "2027-01-15",
                         "outcome": "open"}],
    },
    "handoffs": {"in": [{"key": "asked", "label": "Research asked", "count": 4}],
                 "out": [{"key": "briefs", "label": "Briefs sent", "to": "Alfred", "count": 9}]},
    "rules": {"rules": [{"key": "cap", "label": "Night budget", "value": "48,000", "source": "night.py"}]},
}

# Every field null, with the number of missing marks each section must draw.
NULLS = {
    # label, value, unit, baseline.
    "vitals": ({"tiles": [{"key": None, "label": None, "value": None, "unit": None, "baseline": None}]}, 3),
    # the run's twelve; the stage's five; the desk's four; the log line's three.
    "did": ({"run": {"id": None, "day": None, "status": None, "started": None, "ended": None,
                     "minutes": None, "tokens": None, "budget": None, "budget_pct": None,
                     "window": None, "briefed": None, "note": None},
             "stages": [{"key": None, "label": None, "from": None, "to": None, "minutes": None,
                         "tokens": None}],
             "desks": [{"desk": None, "title": None, "state": None, "found": None, "kept": None}],
             "log": [{"at": None, "stage": None, "what": None}]}, 24),
    # three figures; two columns of two; the night's eight; stage six; tool five; model three.
    "over_time": ({"nights": [{"id": None, "day": None, "status": None, "minutes": None, "tokens": None,
                               "budget_pct": None, "findings": None, "kept": None, "ended": None}],
                   "stages": [{"key": None, "label": None, "calls": None, "failed": None, "p50": None,
                               "p95": None, "tokens": None}],
                   "tools": [{"tool": None, "calls": None, "failed": None, "p50": None, "p95": None}],
                   "models": [{"model": None, "tokens": None, "share": None}],
                   "cache_hit": None, "dollars": None, "share_of_daily": None}, 29),
    # store three; pattern four; thumbs since and three; sourcing; prediction four.
    "learned": ({"stores": [{"key": None, "label": None, "before": None, "after": None}],
                 "patterns": [{"topic": None, "weeks": None, "this_week": None, "label": None}],
                 "thumbs": {"since": None, "desks": [{"desk": None, "title": None, "up": None, "down": None}]},
                 "sourcing": None,
                 "predictions": [{"prediction": None, "made": None, "check_by": None, "outcome": None}]}, 16),
    "handoffs": ({"in": [{"key": None, "label": None, "count": None}],
                  "out": [{"key": None, "label": None, "to": None, "count": None}]}, 5),
    "rules": ({"rules": [{"key": None, "label": None, "value": None, "source": None}]}, 3),
}


def _js() -> str:
    return _read("indepth-library.js")


def _css() -> str:
    return _read("indepth-library.css")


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
           'Object.keys(V).map(k => [k, DRAWN["library/" + k](V[k])]))));')
    return run_node(f"{STUBS}\n{_js()}\n{run}")


def test_the_sheet_draws_six_sections_for_the_library():
    code = _code()
    found = re.findall(r'^indDraw\("library", "([a-z_]+)", (idl\w+)\);$', code, re.MULTILINE)
    assert tuple(k for k, _ in found) == KEYS, f"expected the six sections in order, found {found}"
    for _, fn in found:
        assert re.search(rf"^function {fn}\(", code, re.MULTILINE), f"{fn} is registered but not defined"
    assert code.count("indDraw(") == len(KEYS), "indDraw is called once per section, at the top level"
    assert '"works"' not in code and "'works'" not in code, "works is another module's section"

    # Every field of every value goes through a helper that draws indNone for null.
    helpers = ("idlText", "idlNum", "idlCount", "idlPct", "idlMs", "idlMinutes", "idlDollars",
               "idlStamp", "idlClock", "idlDay")
    for helper in helpers:
        body = re.search(rf"^function {helper}\(.*?^\}}", code, re.MULTILINE | re.DOTALL)
        assert body and ("return indNone();" in body[0] or "return idlNum(v);" in body[0]), \
            f"{helper} must draw the missing mark"
    through = rf"(?:{'|'.join(helpers)})"
    for field in ("t.label", "t.value", "t.baseline",
                  "run.id", "run.day", "run.status", "run.started", "run.ended", "run.minutes",
                  "run.tokens", "run.budget", "run.budget_pct", "run.briefed", "run.note",
                  "s.label", "s.from", "s.to", "s.minutes", "s.tokens",
                  "d.title", "d.state", "d.found", "d.kept", "e.at", "e.stage", "e.what",
                  "n.day", "n.status", "n.minutes", "n.tokens", "n.budget_pct", "n.findings", "n.kept",
                  "n.ended", "s.calls", "s.failed", "s.p50", "s.p95",
                  "t.tool", "t.calls", "t.failed", "t.p50", "t.p95", "m.model", "m.tokens", "m.share",
                  "v.cache_hit", "v.dollars", "v.share_of_daily",
                  "s.after", "s.before", "p.topic", "p.weeks", "p.this_week", "p.label",
                  "thumbs.since", "d.up", "d.down", "v.sourcing",
                  "p.prediction", "p.made", "p.check_by", "p.outcome",
                  "f.label", "f.to", "f.count", "r.label", "r.value", "r.source"):
        assert re.search(rf"\b{through}\({re.escape(field)}\)", code), f"{field} is not drawn through a helper"
    # a tile's figure and unit go through the shared indFigure (indepth.js), which draws the missing mark
    assert "indFigure(t.value, t.unit)" in code


def test_the_sections_run_with_values():
    html = _draw(FILLED)
    for key, out in html.items():
        assert NONE not in out, f"{key} marks a recorded field as missing: {out}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", out), f"{key}: {out}"

    vitals = html["vitals"]
    assert vitals.count('class="idl-tile"') == 14
    assert vitals.count("vs baseline") == 14 and "vs baseline 0<" in vitals, "a baseline of 0 is still drawn"
    assert re.search(r'class="idl-tile-n">\d\d:\d\d<', vitals), "the finished tile is a time of day"
    assert ">clock<" not in vitals

    did = html["did"]
    for head in ("STAGE", "FROM", "TO", "TOOK", "TOKENS", "DESK", "STATE", "FOUND", "KEPT", "TIME", "WHAT"):
        assert f">{head}</th>" in did, f"missing column {head}"
    for text in ("12,000", "48,000", "25%", 'style="width:25%"', "37 min", "Reading", "Markets",
                 "capped", "Opened the filings", "10 Dec"):
        assert text in did
    assert "&lt;b&gt;quiet" in did and "<b>" not in did, "payload text is escaped"

    over = html["over_time"]
    for head in ("DAY", "STATUS", "OF BUDGET", "CALLS", "FAILED", "P50", "P95", "TOOL"):
        assert f">{head}</th>" in over, f"missing column {head}"
    assert over.index("9 Dec") < over.index("10 Dec"), "nights run oldest first"
    assert 'style="height:50%"' in over and 'style="height:100%"' in over, "columns are measured against the most"
    for text in ("web_search", "1,500 ms", "$1.50", "opus", "80%", "64%", "8%"):
        assert text in over

    learned = html["learned"]
    for head in ("TOPIC", "WEEKS", "THIS WEEK", "UP", "DOWN", "PREDICTION", "CHECK BY", "OUTCOME"):
        assert f">{head}</th>" in learned
    for text in (">120<", "before 110", "Chip supply", "rising", "since 1 Dec", "Rates hold", "15 Jan"):
        assert text in learned

    handoffs = html["handoffs"]
    for text in ("Came in", "Went out", "Research asked", "Briefs sent", "to Alfred", ">4<", ">9<"):
        assert text in handoffs
    assert ">Night budget</dt><dd>48,000<" in html["rules"] and "night.py" in html["rules"]


def test_every_null_field_reads_not_recorded():
    empty = _draw({key: value for key, (value, _) in NULLS.items()})
    for key, (_, marks) in NULLS.items():
        assert empty[key].count(NONE) == marks, f"{key} draws {empty[key].count(NONE)} marks, not {marks}"
        assert not re.search(r"\b(?:null|undefined|NaN)\b", empty[key]), f"{key}: {empty[key]}"
    assert f"vs baseline {NONE}" in empty["vitals"], "a null baseline still draws its line, with the mark"

    # A null part or an empty list draws one mark, never a bare table head.
    bare = _draw({
        "vitals": {"tiles": []},
        "did": {"run": None, "stages": None, "desks": [], "log": None},
        "over_time": {"nights": [], "stages": None, "tools": None, "models": None,
                      "cache_hit": None, "dollars": None, "share_of_daily": None},
        "learned": {"stores": [], "patterns": None, "thumbs": None, "sourcing": None, "predictions": None},
        "handoffs": {"in": [], "out": []},
        "rules": {"rules": []},
    })
    for key, marks in (("vitals", 1), ("did", 4), ("over_time", 9), ("learned", 5), ("handoffs", 2), ("rules", 1)):
        assert bare[key].count(NONE) == marks, f"{key} draws {bare[key].count(NONE)} marks, not {marks}"
        assert "<table" not in bare[key]


def test_no_read_of_its_own_and_no_words_for_missing():
    code = _code()
    for call in ("fetch(", "lgFetch(", "postJSON(", "XMLHttpRequest", "localStorage", "sessionStorage"):
        assert call not in code, f"the shell reads the payload; this module calls no {call}"
    assert "not recorded" not in _js().lower(), "a missing value is drawn by indNone()"
    assert "innerHTML" not in code, "a draw function returns a string; the shell places it"
    assert not re.search(r"/api/", code)


def test_every_name_it_adds_starts_idl():
    code = _code()
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", code, re.MULTILINE)
    assert names, "no top-level names found"
    bad = [n for n in names if not n.startswith("idl") or n.startswith("idlw")]
    assert not bad, f"top-level names must start idl, and idlw is the works module's: {bad}"
    assert not re.search(r"^window\.", code, re.MULTILINE)
    classes = [c for attr in re.findall(r'class="([^"$]*)', code) for c in attr.split()]
    assert classes and all(c.startswith("idl-") for c in classes), \
        f"every class the script writes starts idl-: {[c for c in classes if not c.startswith('idl-')]}"
    assert not re.search(r"\b(?:fill|stroke|stroke-width|color)=", code), "SVG colours come from classes in the CSS"


def test_the_sheet_is_scoped_to_the_library():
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
                assert name in TOKENS or name == "--estate-px", f"{sel} {prop} takes colour from room tokens only"


def test_square_focusable_still_and_holds_at_1280():
    decls = _decls()
    assert not [(s, v) for s, p, v in decls if p == "border-radius" and v != "0"], "corners are square"
    sheet = _sheet()
    assert "animation" not in sheet and "@keyframes" not in sheet
    flat = re.sub(r"\s+", "", sheet)
    assert re.search(r"@media\(prefers-reduced-motion:reduce\)\{[^{}]*\{transition:none\}\}", flat)
    assert ".idl-scroll:focus-visible{outline:2pxsolidvar(--id-ink);" in flat
    assert ".idl-scroll{overflow-x:auto;" in flat
    assert ".idl-tiles{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));" in flat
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
        assert "\u2014" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text), f"{name} has an emoji"
        assert ("roof" + "top") not in text.lower(), f"{name}: the room is the Library"
    assert not re.search(r"\b20\d\d-\d\d-\d\d", _code()), "no sample date typed into the script"
