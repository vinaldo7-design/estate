"""DETERMINISTIC EVAL — the Manor's "How it works" draws one of Alfred's turns
(decision 0155): the turn, what was said, the context assembled, the loop and the
budget used; every null as indNone(); every string escaped; styled by tokens."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from evals.helpers import view_source as _read

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCOPE = '.id-page[data-room="manor"] '
NONE = '<span class="id-none">not recorded</span>'

# The view builds strings, so it needs only esc, indNone and indDraw.
STUB = r"""
const vm = require("vm");
const esc = s => (s??"").toString().replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const drawn = {};
const ctx = { esc, indNone: () => '<span class="id-none">not recorded</span>',
  indDraw: (room, key, fn) => { drawn[room + "/" + key] = fn; } };
vm.createContext(ctx);
let input = "";
process.stdin.on("data", d => input += d);
process.stdin.on("end", () => {
  const { source, value } = JSON.parse(input);
  vm.runInContext(source, ctx);
  process.stdout.write(JSON.stringify({ keys: Object.keys(drawn), html: drawn["manor/works"](value) }));
});
"""

TURN = ("id", "at", "channel", "seconds", "route", "model")
SAID = ("you", "alfred")
CONTEXT = ("source", "tokens", "cached")
LOOP = ("step", "in", "cached", "out", "tool", "ms", "result")
TOTALS = ("in", "cached", "out", "calls", "failed")
BUDGET = ("tokens", "tokens_limit", "seconds", "seconds_limit", "steps", "steps_limit", "cached_pct", "dollars")

WORKS = {
    "turn": {"id": "t-<41>", "at": "2026-12-11T09:30:00+00:00", "channel": "phone", "seconds": 8.4,
             "route": "everyday", "model": "claude-sonnet"},
    "said": {"you": "What is <b>on</b> today?", "alfred": "Two meetings & a call."},
    "context": [{"source": "system prompt", "tokens": 3000, "cached": 3000},
                {"source": "<img src=x>", "tokens": 1000, "cached": 0}],
    "loop": [{"step": 1, "in": 4000, "cached": 3000, "out": 120, "tool": "calendar_today", "ms": 640,
              "result": "<script>2 events</script>"}],
    "totals": {"in": 4100, "cached": 3050, "out": 130, "calls": 7, "failed": 2},
    "budget": {"tokens": 4230, "tokens_limit": 200000, "seconds": 9, "seconds_limit": 300,
               "steps": 3, "steps_limit": 21, "cached_pct": 74, "dollars": 0.0123},
}


def _code() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-manor-works.js"), flags=re.DOTALL)


def _sheet() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-manor-works.css"), flags=re.DOTALL)


def _draw(value: dict | None) -> str:
    payload = json.dumps({"source": _read("indepth-manor-works.js"), "value": value})
    run = subprocess.run([NODE, "-e", STUB], input=payload, capture_output=True, text=True, timeout=30,
                         check=False)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["keys"] == ["manor/works"]
    return out["html"]


def _clean(html: str) -> None:
    for bad in ("null", "undefined", "NaN", "Infinity"):
        assert bad not in html, bad


@needs_node
def test_every_null_field_reads_not_recorded():
    assert _draw(None) == NONE

    whole = _draw(dict.fromkeys(("turn", "said", "context", "loop", "totals", "budget")))
    _clean(whole)
    # turn, said, context, loop and budget.
    assert whole.count(NONE) == 5

    html = _draw({"turn": dict.fromkeys(TURN), "said": dict.fromkeys(SAID),
                  "context": [dict.fromkeys(CONTEXT)], "loop": [dict.fromkeys(LOOP)],
                  "totals": dict.fromkeys(TOTALS), "budget": dict.fromkeys(BUDGET)})
    _clean(html)
    # Every field once, and the context caption's share.
    fields = sum(map(len, (TURN, SAID, CONTEXT, LOOP, TOTALS, BUDGET)))
    assert html.count(NONE) == fields + 1
    assert 'role="meter"' not in html

    # One null at a time, so no field is silently dropped.
    for key, value in WORKS.items():
        rows = value if isinstance(value, list) else [value]
        for field in rows[0]:
            blank = {**rows[0], field: None}
            one = _draw({**WORKS, key: [blank, *rows[1:]] if isinstance(value, list) else blank})
            _clean(one)
            assert NONE in one, f"{key}.{field}"

    # No steps recorded, but totals that are.
    assert NONE in _draw({**WORKS, "loop": []})
    assert NONE in _draw({**WORKS, "totals": None})


@needs_node
def test_the_drawn_turn_in_node():
    html = _draw(WORKS)
    for want in ("Turn t-&lt;41&gt;", "2026-12-11 09:30 UTC", "phone", "everyday", "claude-sonnet", "8.4",
                 "You", "Alfred", "Two meetings &amp; a call.", "system prompt", "3,000",
                 "Cached share of the context: 75%", "calendar_today", "640", "4,100", "3,050", "130",
                 "7 calls", "2 failed", "4,230", "200,000", "300", "74%", "$0.0123"):
        assert want in html, f"{want!r} is not drawn"
    for raw in ("<b>on", "<img", "<script", "t-<41>"):
        assert raw not in html, raw

    order = [html.index(t) for t in ("idwm-head", "What was said", "Context assembled", "The loop", "Budget used")]
    assert order == sorted(order)
    heads = re.findall(r'<th scope="col">([^<]*)</th>', html)
    assert heads == ["Source", "Tokens", "Cache", "Step", "In", "Cached", "Out", "Tool asked", "ms", "Result"]
    assert re.findall(r'aria-valuemax="(\d+)" aria-valuenow="(\d+)"', html) == [
        ("200000", "4230"), ("300", "9"), ("21", "3")]


@needs_node
def test_a_yes_or_no_cache_and_a_meter_over_its_limit():
    html = _draw({**WORKS, "context": [{"source": "a", "tokens": 100, "cached": True},
                                       {"source": "b", "tokens": 300, "cached": False}],
                  "budget": {**WORKS["budget"], "steps": 30}})
    assert "<td>cached</td>" in html and "<td>not cached</td>" in html
    assert "Cached share of the context: 25%" in html
    assert html.count("idwm-over") == 1 and 'width="100.0"' in html


def test_it_registers_once_and_fetches_nothing():
    code = _code()
    assert re.findall(r"\bindDraw\(([^)]*)\)", code) == ['"manor", "works", idwmWorks']
    assert "not recorded" not in code
    for banned in ("fetch(", "lgFetch", "postJSON", "/api/", "innerHTML"):
        assert banned not in code
    assert not re.search(r"\b(?:12|15)\b", code), "the step limit is data"
    assert "budget.steps_limit" in code


def test_its_names_do_not_meet_the_precinct_works():
    """Classic scripts share one scope, and the Precinct's works holds idw."""
    names = re.findall(r"^(?:async )?(?:function|const|let|var)\s+(\w+)", _code(), re.MULTILINE)
    assert names and all(n.startswith("idwm") for n in names), names
    other = _read("indepth-precinct-works.js") + _read("indepth-precinct-works.css")
    assert "idwm" not in other
    classes = re.findall(r"\.(idw[\w-]*)", _sheet())
    assert classes and all(c.startswith("idwm-") for c in classes), classes


def test_the_sheet_is_scoped_and_drawn_from_tokens():
    css = _sheet()
    selectors = [s.strip() for group in re.findall(r"([^{}]+)\{[^{}]*\}", css) for s in group.split(",")]
    assert selectors and all(s.startswith(SCOPE) for s in selectors), selectors
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(", css)
    scales = ("--id-", "--estate-", "--space-", "--spacing", "--text-", "--face-", "--tracking-",
              "--font-weight-", "--leading-")
    assert all(v.startswith(scales) for v in re.findall(r"var\((--[\w-]+)", css))
    for prop, value in re.findall(r"(?<![\w-])(color|background|border-color|fill)\s*:\s*([^;}]+)", css):
        assert value.strip().startswith("var(--id-"), f"{prop}: {value}"
    assert ":focus-visible" in css and "prefers-reduced-motion" in css and "@keyframes" not in css


def test_house_style():
    for name in ("indepth-manor-works.js", "indepth-manor-works.css"):
        src = _read(name)
        assert "—" not in src and "&mdash;" not in src, name
        assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", src), name
