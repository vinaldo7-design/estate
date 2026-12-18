"""DETERMINISTIC EVAL: the Settings page (views/switchboard.js, views/switchboard.css).

Decision 0093. The page draws GET /api/switchboard and hides what is null; its
three writes post to routes that already exist (/api/route, /api/ladder and
/api/chat/stop). These checks read the two files as text, as
test_memorybook_page.py does for Memory: one route to read and three to post
to, the ten panels with their titles, every top-level key of the decision's
answer read, a null panel drawn as nothing, a stop that needs two presses, the
Estate's colour family in tokens with no red, square panels with corner ticks,
keyboard focus, reduced motion, and the names the files may use in the shared
global scope. The data module (estate/ops/switchboard.py) is not imported: the
page is pinned against the answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

from evals.helpers import js_block as _body
from evals.helpers import view_source as _read

ROOT = Path(__file__).resolve().parents[2]
DECISION = ROOT / "docs" / "decisions" / "0093-estate-settings.md"

PANEL_TITLES = ("Settings", "Recent changes", "Records", "Models", "Paid by", "What they may do", "Voices",
                "Quiet hours", "Services", "Phone", "Master switch")
# Each panel's draw function, and the guard that makes it draw nothing for null data.
DRAWERS = ("swbSections", "swbChanges", "swbRecords", "swbModels", "swbPaid", "swbMay", "swbVoices", "swbQuiet",
           "swbServices", "swbPhone", "swbMaster")
LISTS = ("swbSections", "swbChanges")
# The top-level keys of the answer when the decision cannot be read.
SHAPE = ("now", "changes", "records", "models", "paid", "may", "voices", "quiet", "services", "phone", "master")
# Figures from the mockup that must never be drawn as if they were his.
SAMPLES = ("300M", "41%", "54 MB", "older British butler", "23:00")


def _js() -> str:
    return _read("switchboard.js")


def _css() -> str:
    return _read("switchboard.css")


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


def test_the_page_reads_one_route_and_posts_to_three():
    code = _code()
    assert re.search(r"^VIEWS\.switchboard = lgView\(", code, re.MULTILINE)
    assert 'const SWB_URL = "/api/switchboard";' in code
    # the only path it reads is /api/switchboard, through lgFetch
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon", code)
    assert set(re.findall(r'"(/api/[^"?]*)', code)) == {
        "/api/switchboard", "/api/route", "/api/ladder", "/api/chat/stop"}
    reads = re.findall(r"lgFetch\(([^;]*)\)", code)
    assert reads == ['"switchboard", SWB_URL, SWB_POLL_MS'], reads
    # the only posts go through postJSON, once, to the three routes the decision names
    assert re.findall(r"postJSON\(([^,]+),", code) == ["url"]
    for const, path in (("SWB_ROUTE_URL", "/api/route"), ("SWB_LADDER_URL", "/api/ladder"),
                        ("SWB_STOP_URL", "/api/chat/stop")):
        assert f'const {const} = "{path}";' in code
    act = _body(code, "function swbAct(")
    assert "swbWrite(SWB_ROUTE_URL, {route}" in act
    assert "swbWrite(SWB_LADDER_URL, {klass, rung}" in act
    stop = _body(code, "async function swbStopAll(")
    assert 'swbSend(SWB_STOP_URL, {agent: "alfred"})' in stop and 'swbSend(SWB_STOP_URL, {agent: "fox"})' in stop
    assert "a.stopping" in stop
    # the stop and the route switch each need two presses, and no dialog
    assert "STOP EVERYTHING" in code and "PRESS AGAIN TO STOP" in code
    assert "if (!SWB.stopArm){" in act and "SWB.stopArm = true" in act
    assert "if (SWB.payArm !== route){" in act
    assert "Switch to the API?" in code and "Switch to the Claude plan?" in code
    assert not re.search(r"\b(?:window\.)?(?:confirm|alert|prompt)\(", re.sub(r'"[^"]*"', "", code))
    # an armed stop clears after a while and on blur
    assert "setTimeout(swbDisarmStop, SWB_ARM_MS)" in act
    assert 'addEventListener("blur"' in _body(code, "function swbBuild(")
    # a refusal is said in its panel, and after a write the page reads again
    write = _body(code, "async function swbWrite(")
    assert "out.error" in write and "out.ok === false" in write
    assert 'lgStale("switchboard")' in write and "lgRedraw()" in write
    assert "swbNote(SWB.mayNote)" in code and "swbNote(SWB.payNote)" in code
    # the skeleton is kept between polls, so scrolls and focus survive, and the
    # stop button is in it, so its armed state is never redrawn away
    assert "function swbHold(" in code and "function swbAttach(" in code
    assert "SWB.html[part] !== html" in code
    assert 'data-act="stop">STOP EVERYTHING</button>' in _body(code, "function swbBuild(")
    assert "The server has stopped answering, so nothing is shown." in code


def test_the_script_reads_every_key_of_the_answer():
    code = _code()
    keys = _shape_keys()
    assert set(SHAPE) <= set(keys), keys
    for key in keys:
        assert re.search(rf"\bd\.{key}\b", code), f"the page does not read {key}"
    for field in ("records.total_bytes", "records.rows", "r.bytes", "models.routing", "models.rows",
                  "models.retry", "r.work", "r.model", "r.why", "r.agent", "paid.route", "paid.plan_available",
                  "paid.limit", "paid.tokens_today", "paid.builders", "paid.supervisor", "sup.event", "sup.ts",
                  "may.enabled", "may.rungs", "may.after", "may.over_days", "may.classes", "c.klass", "c.label",
                  "c.covers", "c.capped", "c.rung", "c.count", "c.days", "c.proposed", "voices.alfred.voice",
                  "voices.fox.ready", "quiet.from", "quiet.to", "services.running", "services.rows", "r.on",
                  "phone.linked", "phone.keys", "master.alfred", "master.fox", "c.what", "c.ts"):
        assert field in code, f"the page does not read {field}"
    for label in ("Changes made on this page and the old settings pages.", "A failed slice is retried one model up: ",
                  "Change a model", 'href="#models"', 'href="#fox"', "Claude plan", "API", "Daily token limit",
                  "% used today", "Builders at once", "up to ", "Supervisor", "allowed", "ask me",
                  "The permission ladder is off.", "from your recording", "not set", " running", "linked",
                  "no live key", "Keys", "Stops the running turn of Alfred and of Fox at its next step. ",
                  "A stopped build is marked cancelled on the job board."):
        assert label in code, f"label missing: {label}"
    # earned reads allowed (sb-tago), ask reads ask me (sb-tagw)
    tag = _body(code, "function swbTag(")
    assert 'rung === "earned"' in tag and "sb-tago" in tag and 'rung === "ask"' in tag and "sb-tagw" in tag
    # Up to earned only once proposed and never for a capped class; no buttons when off
    cls = _body(code, "function swbClass(")
    assert '(up !== "earned" || (c.proposed && !c.capped))' in cls and "if (may.enabled){" in cls
    # the plan row is not offered when the plan is not there
    assert 'paid.plan_available !== false' in _body(code, "function swbPaid(")
    # sizes are KB, MB and GB
    assert '["B", "KB", "MB", "GB"]' in _body(code, "function swbBytes(")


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
    paid = _body(code, "function swbPaid(")
    assert "if (paid.limit != null)" in paid and "paid.tokens_today != null" in paid
    assert "if (paid.builders != null)" in paid and "if (sup && sup.event)" in paid
    assert "if (services.running != null" not in code and "services.running != null ?" in code
    assert "if (on == null) return" in _body(code, "function swbSwitch(")
    # the section list names only the panels drawn
    assert "!SWB.parts[p].hidden" in _body(code, "function swbPaint(")
    # a failed read draws no panel at all
    assert "const d = fail ? {} : data;" in code
    assert code.count("esc(") > 40


def test_names_classes_and_columns_keep_to_the_page():
    top = r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)"
    names = re.findall(top, _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("swb", "SWB")), f"{name} does not start with swb or SWB"
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("sb-") for c in classes), sorted(c for c in classes if not c.startswith("sb-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    js_classes |= set(re.findall(r'"(sb-[\w-]+)', _js()))
    assert js_classes and all(c.startswith("sb-") for c in js_classes), sorted(js_classes)
    assert re.search(r"^\.sb-page\{", css, re.MULTILINE)
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css
    assert re.search(r"\.sb-col\{[^}]*overflow-y:auto", css), "each column scrolls on its own"
    for name in (".sb-ro{", ".sb-sw{", ".sb-tagw{", ".sb-tago{", ".sb-sub{", ".sb-stop{"):
        assert name in css, f"{name} is not styled"


def test_colours_square_panels_focus_and_reduced_motion():
    for name, text in (("switchboard.js", _js()), ("switchboard.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "red"):
            assert not re.search(rf"\b{colour}\b", text, re.IGNORECASE), f"{name}: names {colour}"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--sb-", "--motion-")), f"a colour that is not an Estate token: {value}"
    for bad in ("--bad", "--danger", "--approve", "--warn"):
        assert bad not in _css(), f"{bad}: no red or approve colour on this page"
    css = _sheet()
    assert "prefers-color-scheme" not in css, "no light theme"
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".sb-mod::before" in css and ".sb-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus and "button" in focus.group(1) and ".sb-link" in focus.group(1)
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):].replace(" ", "")
    assert "animation:none" in reduced and "transition:none" in reduced
    # sizes are in design pixels, scaled by --estate-px
    hairlines = re.sub(r"\b[12]px solid|-width:1px", "", css)
    assert not re.search(r"(?<![\w.(-])\d+(?:\.\d+)?(?:px|rem|em)\b", hairlines), "a raw size; use --estate-px"


def test_copy_rules():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    for name, text in (("switchboard.js", _js()), ("switchboard.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
        for sample in SAMPLES:
            assert sample not in text, f"{name} carries the mockup's figure {sample}"
    strings = " ".join(re.findall(r'"([^"\\]*)"', code) + re.findall(r"`([^`]*)`", code)).lower()
    for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "learned", "color "):
        assert us not in strings, f"American spelling {us}"
    # headings are h2
    assert '<h2 class="sb-title">' in code and "<h1" not in code
