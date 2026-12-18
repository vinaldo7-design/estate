"""DETERMINISTIC EVAL — the Wing's "How it works" draws one job as its build
tree (decision 0154): slices and their ladders, the review, the merge card, the
ship path and the spend; every null as indNone(); styled by tokens only."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from evals.helpers import view_source as _read

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCOPE = '.id-page[data-room="wing"] '

# A DOM just large enough for the view: it escapes text and attributes as a
# browser does when it serialises outerHTML.
STUB = r"""
const vm = require("vm");
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
function node(tag){
  const n = { tag, attrs: {}, kids: [], raw: null, className: "",
    appendChild(k){ this.kids.push(k); return k; },
    setAttribute(k, v){ this.attrs[k] = v; },
    set textContent(t){ this.kids = []; this.raw = esc(t); },
    set innerHTML(h){ if (h !== NONE) throw new Error("innerHTML with data: " + h); this.kids = []; this.raw = h; },
    get outerHTML(){
      const attrs = Object.entries(this.attrs).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
      const cls = this.className ? ` class="${esc(this.className)}"` : "";
      const body = this.raw !== null ? this.raw : this.kids.map(k => k.outerHTML).join("");
      return `<${this.tag}${cls}${attrs}>${body}</${this.tag}>`;
    } };
  return n;
}
const NONE = '<span class="id-none">not recorded</span>';
const drawn = {};
const ctx = { document: { createElement: node }, indNone: () => NONE,
  indDraw: (room, key, fn) => { drawn[room + "/" + key] = fn; } };
vm.createContext(ctx);
let input = "";
process.stdin.on("data", d => input += d);
process.stdin.on("end", () => {
  const { source, value } = JSON.parse(input);
  vm.runInContext(source, ctx);
  process.stdout.write(JSON.stringify({ keys: Object.keys(drawn), html: drawn["wing/works"](value) }));
});
"""


def _code() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-wing-works.js"), flags=re.DOTALL)


def _sheet() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-wing-works.css"), flags=re.DOTALL)


def _draw(value: dict) -> str:
    payload = json.dumps({"source": _read("indepth-wing-works.js"), "value": value})
    run = subprocess.run([NODE, "-e", STUB], input=payload, capture_output=True, text=True, timeout=30,
                         check=False)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["keys"] == ["wing/works"]
    return out["html"]


SHIP = ("Pull request", "Review", "Your ship", "Merge", "Restart", "Smoke check", "Live")

WORKS = {
    "job": {"id": 41, "brief": "Open up the wing\nsecond line of the brief", "status": "awaiting_mr",
            "label": "Awaits your ship"},
    "slices": [{"name": "wing-works", "files": ["a/view.js", "a/view.css"], "done": "It draws <b>one</b> job",
                "test": "evals/test_view.py::test_draws", "model": "claude-sonnet", "rungs": ["Haiku", "Sonnet"],
                "steps": 14, "minutes": 7, "step_ups": 1, "verdict": "back_to_fox", "reason": "test failed",
                "tokens": 123456}],
    "review": {"verdict": "pass", "reason": "reads well", "at": "2026-12-11T09:30:00"},
    "card": {"status": "pending", "at": "2026-12-11T09:40:00", "pr": 120},
    "ship": [{"step": s, "state": "PR 120" if s == "Pull request" else None, "at": None} for s in SHIP],
    "spend": [{"stage": "build", "model": "claude-sonnet", "tokens": 5000, "dollars": 1.5}],
}


def test_the_works_draws_the_build_tree():
    """Read from the source, so it holds on a machine with no node."""
    code = _code()
    assert 'indDraw("wing", "works", idxWorks);' in code
    assert "`Job ${job.id} opened up`" in code and 'split("\\n")[0]' in code
    for field in ("job.id", "job.label", "job.brief",
                  "slice.name", "slice.files", "slice.done", "slice.test", "slice.rungs", "slice.model",
                  "slice.step_ups", "slice.minutes", "slice.steps", "slice.tokens", "slice.verdict", "slice.reason",
                  "review.verdict", "review.reason", "review.at", "card.status", "card.pr", "card.at",
                  "s.step", "s.state", "s.at", "r.stage", "r.model", "r.tokens", "r.dollars"):
        assert re.search(rf"\b{re.escape(field)}\b", code), f"{field} is not drawn"
    assert 'const idxRungNames = ["Haiku", "Sonnet", "Opus", "Fable"];' in code
    for word in ('"merged"', '"back to Fox"', '"not merged"', "idx-climbed", "idx-last", "idx-lit"):
        assert word in code, word
    body = code[code.index("function idxWorks("):]
    parts = ("idxHeader(", "idxSlices(", "idxReview(", "idxCard(", "idxShip(", "idxSpend(")
    order = [body.index(p) for p in parts]
    assert order == sorted(order)
    assert "el.innerHTML = indNone();" in code and "el.textContent = String(text);" in code

    css = _sheet()
    assert re.search(r"\.idx-rung\.idx-climbed\{[^}]*background:var\(--id-fill\)", css)
    assert re.search(r"\.idx-rung\.idx-last\{[^}]*border-color:var\(--id-accent\)", css)
    assert re.search(r"\.idx-slices\{[^}]*flex-wrap:wrap", css)


@needs_node
def test_the_drawn_sheet_in_node():
    html = _draw(WORKS)
    for want in ("Job 41 opened up", "Awaits your ship", "Open up the wing", "a/view.js", "a/view.css",
                 "evals/test_view.py::test_draws", "claude-sonnet", "back to Fox", "test failed", "123,456",
                 "reads well", "2026-12-11 09:30", "pending", "PR 120", "5,000", "$1.50", *SHIP):
        assert want in html, f"{want!r} is not drawn"
    assert "second line of the brief" not in html
    assert "&lt;b&gt;one&lt;/b&gt;" in html and "<b>one" not in html

    rungs = re.findall(r'<li class="(idx-rung[^"]*)"[^>]*>(\w+)</li>', html)
    assert rungs == [("idx-rung idx-climbed", "Haiku"), ("idx-rung idx-climbed idx-last", "Sonnet"),
                     ("idx-rung", "Opus"), ("idx-rung", "Fable")]
    assert html.count("idx-step idx-lit") == 1 and html.count('class="idx-step') == len(SHIP)

    order = [html.index(t) for t in ("Slices", "blind review", "Merge card", "Ship path", "Spend by stage")]
    assert order == sorted(order)


@needs_node
def test_every_null_draws_not_recorded():
    none = '<span class="id-none">not recorded</span>'
    empty = _draw({"job": dict.fromkeys(("id", "brief", "status", "label")), "slices": [], "recipe": None,
                   "review": None, "card": None, "ship": [], "spend": []})
    # job id, status, brief, then slices, review, card, ship and spend.
    assert empty.count(none) == 8
    assert "null" not in empty and "undefined" not in empty

    blank = dict.fromkeys(WORKS["slices"][0])
    html = _draw({**WORKS, "slices": [{**blank, "files": [], "rungs": []}],
                  "review": dict.fromkeys(("verdict", "reason", "at")),
                  "card": dict.fromkeys(("status", "at", "pr")),
                  "spend": [dict.fromkeys(("stage", "model", "tokens", "dollars"))]})
    assert "null" not in html and "undefined" not in html and "NaN" not in html
    # 12 slice fields, 3 review, 3 card, 4 spend, 6 ship states and 7 ship times.
    assert html.count(none) == 35


def test_it_registers_once_and_fetches_nothing():
    code = _code()
    assert re.findall(r"\bindDraw\(([^)]*)\)", code) == ['"wing", "works", idxWorks']
    assert "not recorded" not in code
    for banned in ("fetch(", "lgFetch", "postJSON", "/api/"):
        assert banned not in code
    assert re.findall(r"innerHTML\s*=\s*([^;]+);", code) == ["indNone()"]
    names = re.findall(r"^(?:async )?(?:function|const|let|var)\s+(\w+)", code, re.MULTILINE)
    assert names and all(n.startswith("idx") for n in names), names


def test_the_sheet_is_scoped_and_drawn_from_tokens():
    css = _sheet()
    selectors = [s.strip() for group in re.findall(r"([^{}]+)\{[^{}]*\}", css) for s in group.split(",")]
    assert selectors and all(s.startswith(SCOPE) for s in selectors), selectors
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(", css)
    scales = ("--id-", "--estate-", "--space-", "--spacing", "--text-", "--face-", "--tracking-",
              "--font-weight-", "--leading-")
    assert all(v.startswith(scales) for v in re.findall(r"var\((--[\w-]+)", css))
    for prop, value in re.findall(r"(?<![\w-])(color|background|border-color)\s*:\s*([^;}]+)", css):
        assert value.strip().startswith("var(--id-"), f"{prop}: {value}"
    assert ":focus-visible" in css and "prefers-reduced-motion" in css and "@keyframes" not in css


def test_house_style():
    for name in ("indepth-wing-works.js", "indepth-wing-works.css"):
        src = _read(name)
        assert "—" not in src and "&mdash;" not in src, name
        assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", src), name
