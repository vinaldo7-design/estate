"""DETERMINISTIC EVAL — the Library's "How it works" draws one of Donna's night
runs stage by stage (decision 0156): plan, read, edit, file, requests and wild
cards; the two long tables folded; a private row showing only what the contract
carries; every null as indNone(); every string escaped; styled by tokens."""

from __future__ import annotations

import json
import re
import subprocess

from evals.deterministic.test_indepth_wing_works import NODE, needs_node  # the same node check
from evals.helpers import view_source as _read

SCOPE = '.id-page[data-room="library"] '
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
  process.stdout.write(JSON.stringify({ keys: Object.keys(drawn), html: drawn["library/works"](value) }));
});
"""

RUN = ("id", "day", "status")
PLAN = ("ledger_rows", "topics", "requests_due", "tasks")
TASK = ("task", "desk")
READER = ("task", "desk", "started", "minutes", "searches", "pages", "found", "tokens", "refused")
TOTAL = ("tasks", "searches", "pages", "found", "tokens", "minutes")
BUDGET = ("desk", "request")
REFUSAL = ("at", "task", "reason")
FINDING = ("desk", "title", "claim", "source_url", "source_type", "quote", "published")
SCORE = ("n", "desk", "title", "claim", "source_type", "score", "fate", "item", "reason")
COUNTS = ("brief", "shelf", "dropped")
FILED = ("alfred", "fox", "private", "ledger", "shelf", "brief_file")
REQUEST = ("id", "asker", "kind", "question", "status", "tokens", "at")
WILD = ("sent", "cap")
TOP = ("run", "plan", "readers", "refusals", "finding", "scoring", "filed", "requests", "wildcards")

PUBLIC_ROW = {"n": 1, "desk": "markets", "title": "Rates <held>", "claim": "The bank held & waited.",
              "source_type": "primary", "score": 87, "fate": "brief", "item": 3, "private": False,
              "reason": "new today"}
PRIVATE_ROW = {"n": 2, "desk": "personal", "title": "SECRET-TITLE", "claim": "A <private> headline",
               "source_type": "SECRET-TYPE", "score": 64, "fate": "shelf", "item": "SECRET-ITEM",
               "private": True, "reason": "SECRET-REASON",
               # Not in the contract: nothing may ever draw these.
               "source_url": "https://secret.example/page", "quote": "SECRET-QUOTE"}

WORKS = {
    "run": {"id": "run-<7>", "day": "2026-12-11", "status": "done"},
    "plan": {"ledger_rows": 1240, "topics": 18, "requests_due": 2,
             "tasks": [{"task": "watch <i>rates</i>", "desk": "markets"}]},
    "readers": {
        "rows": [{"task": "t-one", "desk": "markets", "started": "2026-12-11T02:05:00+00:00", "minutes": 4.5,
                  "searches": 6, "pages": 11, "found": 3, "tokens": 45210, "refused": 1},
                 {"task": "t-two", "desk": "personal", "started": "2026-12-11T02:07:00+00:00", "minutes": 2,
                  "searches": 0, "pages": 0, "found": 0, "tokens": 900, "refused": 0}],
        "total": {"tasks": 2, "searches": 6, "pages": 11, "found": 3, "tokens": 46110, "minutes": 6.5},
        "budget": {"desk": 9, "request": 17},
    },
    "refusals": [{"at": "2026-12-11T02:06:00+00:00", "task": "t-one", "reason": "<script>names a contact"}],
    "finding": {"desk": "markets", "title": "Rates held", "claim": "The bank held.",
                "source_url": "javascript:alert(1)//<x>", "source_type": "primary",
                "quote": 'We "held" <b>firm</b>', "published": "2026-12-10"},
    "scoring": {"rows": [PUBLIC_ROW, PRIVATE_ROW], "counts": {"brief": 4, "shelf": 5, "dropped": 13},
                "parts": None},
    "filed": {"alfred": 2, "fox": 1, "private": 3, "ledger": 22, "shelf": 5, "brief_file": "briefs/<day>.md"},
    "requests": [{"id": "r-9", "asker": "Alfred", "kind": "once", "question": "Is <it> true?",
                  "status": "filed", "tokens": 7001, "at": "2026-12-10T18:00:00+00:00"}],
    "wildcards": {"sent": 1, "cap": 8},
}


def _code() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-library-works.js"), flags=re.DOTALL)


def _sheet() -> str:
    return re.sub(r"/\*.*?\*/", "", _read("indepth-library-works.css"), flags=re.DOTALL)


def _draw(value: dict | None) -> str:
    payload = json.dumps({"source": _read("indepth-library-works.js"), "value": value})
    run = subprocess.run([NODE, "-e", STUB], input=payload, capture_output=True, text=True, timeout=30,
                         check=False)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["keys"] == ["library/works"]
    return out["html"]


def _clean(html: str) -> None:
    for bad in ("null", "undefined", "NaN", "Infinity", "[object"):
        assert bad not in html, bad


def _with(path: tuple, value) -> dict:
    """WORKS with the one value at `path` replaced."""
    out = json.loads(json.dumps(WORKS))
    at = out
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = value
    return out


@needs_node
def test_every_null_field_reads_not_recorded():
    assert _draw(None) == NONE

    whole = _draw(dict.fromkeys(TOP))
    _clean(whole)
    assert whole.count(NONE) == len(TOP)

    # The whole fixture has one thing not recorded: the score's parts, said once.
    assert _draw(WORKS).count(NONE) == 1

    paths = [(key,) for key in TOP]
    for fields, at in ((RUN, ("run",)), (PLAN, ("plan",)), (TASK, ("plan", "tasks", 0)),
                       (READER, ("readers", "rows", 0)), (TOTAL, ("readers", "total")),
                       (BUDGET, ("readers", "budget")), (("rows", "total"), ("readers",)),
                       (REFUSAL, ("refusals", 0)), (FINDING, ("finding",)),
                       (SCORE, ("scoring", "rows", 0)), (COUNTS, ("scoring", "counts")),
                       (FILED, ("filed",)), (REQUEST, ("requests", 0)), (WILD, ("wildcards",))):
        paths += [(*at, field) for field in fields]
    for path in paths:
        html = _draw(_with(path, None))
        _clean(html)
        # This one and the score's parts, which go when the whole scoring does.
        assert html.count(NONE) >= (1 if path == ("scoring",) else 2), path

    # A null request budget says so, and the desk's stays.
    html = _draw(_with(("readers", "budget", "request"), None))
    assert re.search(r"request reader</dt><dd class=\"idlw-figure\">" + re.escape(NONE), html)
    assert re.search(r"desk reader</dt><dd class=\"idlw-figure\">9<", html)

    # Empty lists are a real none, not a missing record.
    html = _draw({**WORKS, "refusals": [], "requests": []})
    assert "No refusals." in html and "No requests." in html


@needs_node
def test_the_drawn_run_in_node():
    html = _draw(WORKS)
    for want in ("Night run run-&lt;7&gt;", "2026-12-11", "done", "1,240", "watch &lt;i&gt;rates&lt;/i&gt;",
                 "t-one", "2026-12-11 02:05 UTC", "45,210", "46,110", "tasks: 2",
                 "&lt;script&gt;names a contact", "javascript:alert(1)//&lt;x&gt;",
                 "We &quot;held&quot; &lt;b&gt;firm&lt;/b&gt;", "Rates &lt;held&gt;",
                 "The bank held &amp; waited.", "87", "new today", "briefs/&lt;day&gt;.md",
                 "Is &lt;it&gt; true?", "7,001"):
        assert want in html, f"{want!r} is not drawn"
    for raw in ("<i>", "<script", "<b>", "<held>", "<x>", "<it>", "<day>", "<private>", "href="):
        assert raw not in html, raw

    order = [html.index(t) for t in ("idlw-head", "> Plan</h3>", "> Read</h3>", ">Readers</h4>",
                                     ">Refusals</h4>", ">One finding</h4>", "> Edit</h3>", "> File</h3>",
                                     ">Requests</h3>", ">Wild cards</h3>")]
    assert order == sorted(order)
    assert html.count("The three parts of each score") == 1

    private = re.search(r'<tr class="idlw-withheld">.*?</tr>', html).group(0)
    for want in (">private</span>", "personal", ">64<", ">shelf<", "A &lt;private&gt; headline"):
        assert want in private, want
    for secret in ("SECRET", "secret.example"):
        assert secret not in html, secret

    # No claim given: the word and nothing in its place.
    bare = _draw(_with(("scoring", "rows", 1, "claim"), None))
    row = re.search(r'<tr class="idlw-withheld">.*?</tr>', bare).group(0)
    assert "private" in row and "idlw-claim" not in row and NONE not in row

    # A row not marked either way is withheld too.
    unmarked = _draw(_with(("scoring", "rows", 1, "private"), None))
    assert "SECRET" not in unmarked and "headline" not in unmarked


@needs_node
def test_the_two_tables_are_folded_behind_show_all():
    html = _draw(WORKS)
    folds = re.findall(r"<details([^>]*)><summary[^>]*>(.*?)</summary>(.*?)</details>", html)
    assert len(folds) == 2 == html.count("<details")
    assert all("open" not in attrs for attrs, _, _ in folds)
    (_, readers, reader_table), (_, scoring, score_table) = folds
    assert readers == "Show all (rows: 2)"
    assert scoring == "Show all (rows: 2; brief: 4, shelf: 5, dropped: 13)"
    assert "t-two" in reader_table and "<table" in reader_table
    assert "idlw-withheld" in score_table and "<table" in score_table
    # Every table scrolls inside its own region.
    assert html.count("<table") == html.count('class="idlw-scroll"')


def test_it_registers_once_and_fetches_nothing():
    code = _code()
    assert re.findall(r"\bindDraw\(([^)]*)\)", code) == ['"library", "works", idlwWorks']
    assert "not recorded" not in code
    for banned in ("fetch(", "lgFetch", "postJSON", "/api/", "innerHTML", "addEventListener",
                   "source_url\"", "href", "id-select"):
        assert banned not in code, banned
    assert not re.search(r"\b(?:12|20)\b", code), "the search budgets are data"
    assert "budget.desk" in code and "budget.request" in code


def test_its_names_do_not_meet_the_other_works():
    """Classic scripts share one scope, and each room's works holds its own prefix."""
    names = re.findall(r"^(?:async )?(?:function|const|let|var)\s+(\w+)", _code(), re.MULTILINE)
    assert names and all(n.startswith(("idlw", "IDLW")) for n in names), names
    for room in ("manor", "wing", "precinct"):
        other = _read(f"indepth-{room}-works.js") + _read(f"indepth-{room}-works.css")
        assert "idlw" not in other.lower(), room
    classes = re.findall(r"\.(id[a-z]*-[\w-]*)", _sheet())
    assert all(c.startswith("idlw-") or c == "id-page" for c in classes), classes


def test_the_sheet_is_scoped_and_drawn_from_tokens():
    css = _sheet()
    selectors = [s.strip() for group in re.findall(r"([^{}]+)\{[^{}]*\}", css) for s in group.split(",")]
    assert selectors and all(s.startswith(SCOPE) for s in selectors), selectors
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(", css)
    scales = ("--id-", "--room-library-", "--estate-", "--space-", "--spacing", "--text-", "--face-",
              "--tracking-", "--font-weight-", "--leading-")
    assert all(v.startswith(scales) for v in re.findall(r"var\((--[\w-]+)", css))
    colours = ("var(--id-", "var(--room-library-")
    for prop, value in re.findall(r"(?<![\w-])(color|background|border-color|fill)\s*:\s*([^;}]+)", css):
        assert value.strip().startswith(colours), f"{prop}: {value}"
    assert ".idlw-summary:focus-visible" in css
    assert "prefers-reduced-motion" in css and "@keyframes" not in css


def test_house_style():
    for name in ("indepth-library-works.js", "indepth-library-works.css"):
        src = _read(name)
        assert "—" not in src and "&mdash;" not in src, name
        assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", src), name
