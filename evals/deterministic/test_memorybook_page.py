"""DETERMINISTIC EVAL: the Memory page (views/memorybook.js, views/memorybook.css).

Decision 0092. The page draws GET /api/memorybook, with ?store=&q=&entry= once
something is picked, and hides what is null; its four writes post to routes
that already exist. These checks read the two files as text, as
test_rooms_page.py does for Overview: one route to read and three to post to,
the ten panels with honest titles, every top-level key of the decision's answer
read, a null panel drawn as nothing, the Estate's colour family in tokens with
no red, square panels with corner ticks, keyboard focus, reduced motion, and
the names the files may use in the shared global scope. The data module
(estate/ops/memorybook.py) is not imported: the page is pinned against the
answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

from evals.helpers import js_block as _body
from evals.helpers import view_source as _read

ROOT = Path(__file__).resolve().parents[2]
DECISION = ROOT / "docs" / "decisions" / "0092-estate-memory.md"

PANEL_TITLES = ("Alfred's strongroom", "Fox's reference room", "Set aside", "Kept each day", "Not used in 30 days",
                "Events on record", "Latest sorting", "Where memories come from", "Used this week",
                "Needs your word")
# Each panel's draw function, and the guard that makes it draw nothing for null data.
DRAWERS = ("mbkStores", "mbkAside", "mbkKept", "mbkUnused", "mbkEvents", "mbkEntries", "mbkEntryView",
           "mbkActs", "mbkSorting", "mbkSources", "mbkUsedWeek", "mbkNeeds")
LISTS = ("mbkStores", "mbkKept", "mbkSources", "mbkUsedWeek", "mbkNeeds")
# The top-level keys of the answer when the decision cannot be read.
SHAPE = ("now", "stores", "kept", "unused_30d", "events", "store", "q", "entries", "entry", "sorting",
         "sources", "used_week", "needs")


def _js() -> str:
    return _read("memorybook.js")


def _css() -> str:
    return _read("memorybook.css")


def _code() -> str:
    """The script without its line comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def _shape_keys() -> tuple[str, ...]:
    """The top-level keys of the answer, read from the decision's shape block."""
    if not DECISION.exists():
        return SHAPE
    text = DECISION.read_text(encoding="utf-8")
    block = text[text.index("### The answer's shape"):]
    block = block[block.index("```") + 3:]
    block = block[: block.index("```")]
    # a top-level key opens the block or sits one space in; nested keys sit deeper
    keys = re.findall(r'^(?:\{| )"(\w+)":', block, re.MULTILINE)
    return tuple(keys) or SHAPE


def test_the_page_registers_and_reads_one_route():
    code = _code()
    assert re.search(r"^VIEWS\.memorybook = lgView\(", code, re.MULTILINE)
    assert 'const MBK_URL = "/api/memorybook";' in code
    # the only path it reads is /api/memorybook, through lgFetch, each selection cached apart
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon", code)
    assert set(re.findall(r'"(/api/[^"?]*)', code)) == {
        "/api/memorybook", "/api/memory", "/api/self/lesson/confirm", "/api/self/lesson/retire"}
    reads = re.findall(r"lgFetch\(([^;]*)\)", code)
    assert reads and all("MBK_URL" in r for r in reads)
    assert 'lgFetch("memorybook:" + query, MBK_URL + "?" + query, MBK_POLL_MS)' in code
    assert 'lgFetch("memorybook", MBK_URL, MBK_POLL_MS)' in code
    query = _body(code, "function mbkQueryString(")
    for name, var in (("store", "mbkStore"), ("q", "mbkQuery"), ("entry", "mbkEntry")):
        assert f'"{name}=" + encodeURIComponent({var})' in query, f"?{name}= is not built from {var}"
    # the only posts go through postJSON, to the three routes the decision names
    posts = re.findall(r"postJSON\(([^,]+),", code)
    assert posts == ["url"], posts
    for const, path in (("MBK_MEMORY_URL", "/api/memory"), ("MBK_CONFIRM_URL", "/api/self/lesson/confirm"),
                        ("MBK_RETIRE_URL", "/api/self/lesson/retire")):
        assert f'const {const} = "{path}";' in code
    act = _body(code, "function mbkAct(")
    for action in ("correct_fact", "forget_fact", "confirm_pending", "reject_pending"):
        assert f'action: "{action}"' in act, f"{action} is not posted"
    assert 'mbkPost(MBK_MEMORY_URL, {action: "correct_fact", id: num, content}' in act
    assert "mbkPost(MBK_CONFIRM_URL, {id: num}" in act and "mbkPost(MBK_RETIRE_URL, {id: num}" in act
    # the number is the part of the id after the colon
    assert 's.slice(s.indexOf(":") + 1)' in _body(code, "function mbkNum(")
    # Forget takes two clicks and no dialog; after a post the page reads again
    assert "Forget, sure?" in code
    assert not re.search(r"\b(?:window\.)?(?:confirm|alert|prompt)\(", re.sub(r'"[^"]*"', "", code))
    post = _body(code, "async function mbkPost(")
    assert 'lgStale("memorybook")' in post and "lgRedraw()" in post
    # the skeleton is kept between polls, so scrolls, focus and typed text survive
    assert "function mbkHold(" in code and "function mbkAttach(" in code
    assert "MBK.html[part] !== html" in code
    assert "setSelectionRange(held.caret[0], held.caret[1])" in code
    # the search box sits in the skeleton, is labelled, and waits ~250 ms
    build = _body(code, "function mbkBuild(")
    assert "Search this store" in build and 'class="mk-q"' in build
    assert "const MBK_DEBOUNCE_MS = 250;" in code and "setTimeout(mbkSearch, MBK_DEBOUNCE_MS)" in code
    # a picked row is a real button, marked aria-current
    assert '<button type="button" class="mk-row' in code and 'aria-current="true"' in code
    assert "The server has stopped answering, so nothing is shown." in code


def test_the_script_reads_every_key_of_the_answer():
    code = _code()
    keys = _shape_keys()
    assert set(SHAPE) <= set(keys), keys
    # q is sent, never read back: the search box belongs to the page, so an
    # answer that is one search behind cannot blank what he typed
    assert not re.search(r"\bd\.q\b", code) and "MBK.search.value = String(" not in code
    for key in set(keys) - {"q"}:
        assert re.search(rf"\bd\.{key}\b", code), f"the page does not read {key}"
    # a time with no zone is UTC, as the server reads it; a bare day stays local
    assert '(zoned ? "" : "Z")' in _body(code, "function mbkDay(")
    # Save keeps his words through the repaint, and a refused write is said
    assert "MBK.editFrom = area.value;" in _body(code, "function mbkAct(")
    assert "out.ok === false" in _body(code, "async function mbkPost(")
    # the fields inside the panels the decision names
    for field in ("entries.rows", "entries.total", "stores.alfred", "stores.fox", "stores.aside", "events.first",
                  "events.last", "events.count", "entry.quote", "entry.said_at", "entry.said_where", "entry.said_by",
                  "entry.source", "entry.learnt", "entry.uses", "entry.last_used", "entry.sure", "entry.history",
                  "entry.jobs", "entry.can", "s.exchanges", "s.proposed", "s.kept", "s.dropped", "s.waiting_rows",
                  "s.ts", "sure.confirmed", "sure.confidence", "sure.status", "n.reason", "n.replaces", "n.kind"):
        assert field in code, f"the page does not read {field}"
    for label in ("Original words", "Confirmed by you", "Not confirmed", "Replaced", "would replace: ",
                  "used ${r.uses}", "last used ", " of ", "Keep", "Reject", "Confirm", "Retire", "Edit",
                  "Save", "Cancel"):
        assert label in code, f"label missing: {label}"


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
        if name in LISTS:
            assert ".length" in guard, f"{name} must draw nothing for an empty list"
    # each nullable field is left out with its label
    view = _body(code, "function mbkEntryView(")
    for field in ("quote", "said_at", "said_where", "said_by", "source", "learnt", "last_used"):
        assert f"if (entry.{field}) rows.push" in view, f"entry.{field} is not hidden when null"
    assert "if (entry.uses != null) rows.push" in view
    entries = _body(code, "function mbkEntryRow(")
    assert "if (r.uses != null)" in entries and "if (r.last_used)" in entries
    sorting = _body(code, "function mbkSorting(")
    for field in ("exchanges", "proposed", "kept", "waiting_rows"):
        assert f"s.{field} != null" in sorting
    assert "total > rows.length" in _body(code, "function mbkEntries(")
    # a failed read draws no panel at all
    assert "const d = fail ? {} : data;" in code
    assert code.count("esc(") > 40


def test_names_classes_and_columns_keep_to_the_page():
    top = r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)"
    names = re.findall(top, _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("mbk", "MBK")), f"{name} does not start with mbk or MBK"
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("mk-") for c in classes), sorted(c for c in classes if not c.startswith("mk-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("mk-") for c in js_classes), sorted(js_classes)
    assert re.search(r"^\.mk-page\{", css, re.MULTILINE)
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css
    assert re.search(r"\.mk-col\{[^}]*overflow-y:auto", css), "each column scrolls on its own"
    # the picked row's rule outranks the plain button rule
    assert ".mk-page .mk-on{" in css


def test_colours_square_panels_focus_and_reduced_motion():
    for name, text in (("memorybook.js", _js()), ("memorybook.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "red"):
            assert not re.search(rf"\b{colour}\b", text, re.IGNORECASE), f"{name}: names {colour}"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--mk-", "--motion-")), f"a colour that is not an Estate token: {value}"
    for bad in ("--bad", "--danger", "--approve", "--warn"):
        assert bad not in _css(), f"{bad}: no red or approve colour on this page"
    css = _sheet()
    assert "--estate-fox" in css and "--estate-alfred" in css
    build = _body(_code(), "function mbkBuild(")
    assert 'data-part="alfred" data-agent="alfred"' in build and 'data-part="fox" data-agent="fox"' in build
    assert "prefers-color-scheme" not in css, "no light theme"
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".mk-mod::before" in css and ".mk-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus and "button" in focus.group(1) and ".mk-q" in focus.group(1) and ".mk-edit" in focus.group(1)
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):].replace(" ", "")
    assert "animation:none" in reduced and "transition:none" in reduced
    # sizes are in design pixels, scaled by --estate-px
    hairlines = re.sub(r"\b[12]px solid|-width:1px", "", css)
    assert not re.search(r"(?<![\w.(-])\d+(?:\.\d+)?(?:px|rem|em)\b", hairlines), "a raw size; use --estate-px"


def test_copy_rules():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    for name, text in (("memorybook.js", _js()), ("memorybook.css", _css())):
        assert "each night" not in text.lower() and "onight's" not in text, f"{name}: nothing runs nightly"
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    strings = " ".join(re.findall(r'"([^"\\]*)"', code) + re.findall(r"`([^`]*)`", code)).lower()
    for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "learned", "color "):
        assert us not in strings, f"American spelling {us}"
    # headings are h2
    assert '<h2 class="mk-title">' in code and "<h1" not in code
