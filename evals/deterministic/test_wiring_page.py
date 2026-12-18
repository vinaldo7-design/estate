"""DETERMINISTIC EVAL: the Graph page (views/wiring.js and views/wiring.css).

Decision 0091. The page draws GET /api/wiring and hides what is null. These
checks read the two files as text, as test_buildboard_page.py does for Builds:
no sample figure from the mockup, every panel and label of the spec, a null
panel or count drawn as nothing, the Estate's one colour family in tokens,
square corners, keyboard focus, moving lines that stop for reduced motion, and
the names it may use in the shared global scope. The data module
(estate/ops/wiring.py) is not imported: the page is pinned against the
answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"

PANEL_TITLES = ("How the Estate is wired", "Flow today", "Memory check", "Five walls", "Memory health")
# Each panel's draw function, and the guard that makes it draw nothing for null.
DRAWERS = ("wirMap", "wirFlow", "wirGate", "wirWalls", "wirHealth")
# Figures the mockup carries as sample text; none may be copied in.
SAMPLES = ("80", "51", "13", "59%", "128", "4,004", "412", "31", "388 of 412")
# The keys of the answer the page reads (decision 0091), and no others.
KEYS = ("flow", "gate", "counts", "stores", "health",
        "messages", "turns", "to_alfred", "to_fox", "alfred_asked_fox", "looked", "skipped",
        "asked", "waiting", "merge_asks", "merges", "jobs_today", "queued", "chats_saved", "fox_tools",
        "alfred", "fox", "who", "facts", "events", "skills", "lessons", "recipes", "decisions", "journal",
        "sourced", "total", "replaced", "unused_30d", "with_job")


def _js() -> str:
    return (VIEWS / "wiring.js").read_text(encoding="utf-8")


def _css() -> str:
    return (VIEWS / "wiring.css").read_text(encoding="utf-8")


def _code() -> str:
    """The script without its comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def _body(code: str, name: str) -> str:
    part = code[code.index(f"function {name}("):]
    return part[: part.index("\n}\n")]


def test_the_view_is_registered_and_reads_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.graph = lgView\(", code, re.MULTILINE)
    assert 'const WIR_URL = "/api/wiring";' in code
    assert "const WIR_POLL_MS = 5000;" in code
    assert re.search(r'lgFetch\("wiring", WIR_URL, WIR_POLL_MS\)', code)
    # lgFetch is the page's only read, and the page posts nothing
    assert not re.search(r"\bfetch\(|XMLHttpRequest", code)
    assert "postJSON(" not in code
    assert re.search(r"^const WIR = \{", code, re.MULTILINE)
    # the skeleton is kept between polls, so scrolls and focus survive
    assert "function wirHold(" in code and "function wirAttach(" in code
    assert re.search(r"WIR\.html\[part\] !== html", code)
    # a stale notice when the reads stop
    assert "const WIR_STALE_MS = " in code and "The server has stopped answering" in code
    # every member read from the answer is a key of the decision's shape
    read = set(re.findall(r"\b(?:d|data|flow|counts|gate|stores|health|facts|lessons|recipes|waiting)\.(\w+)", code))
    read -= {"error"}       # lgFetch's own failure answer
    assert read <= set(KEYS), f"keys not in GET /api/wiring: {sorted(read - set(KEYS))}"


def test_the_page_shows_no_sample_figure():
    js, sheet = _js(), _sheet()
    for sample in SAMPLES:
        token = rf"(?<![\w.,]){re.escape(sample)}(?![\w%,.])"
        assert not re.search(token, js), f"mockup sample in wiring.js: {sample}"
        if len(sample) >= 3:
            assert sample not in sheet, f"mockup sample in wiring.css: {sample}"
    # no figure is written into the copy: a digit next to a unit is computed or absent
    code = _code()
    units = r"messages?|turns?|tool calls|chats?|jobs?|queued|waiting|asked|files?|facts?|lessons?|recipes?"
    figure = re.search(rf"[\"'`>]\s*\d[\d,.]*\s*(?:%|{units})", code)
    assert not figure, f"a figure is written into the page: {figure.group(0) if figure else ''}"


def test_every_panel_and_label_of_the_spec_is_present():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    assert '<h2 class="wr-title">' in code, "panel headings are h2"
    for label in ("lines move the way data moves", "messages in", '"turns"', "asked of you",
                  "Went to Alfred", "Went to Fox", "Alfred asked Fox", "Merges through the switch",
                  "Looked ", "Skipped ", "Kept with your own words and date",
                  "Replaced by a newer fact, history kept", "Not used in 30 days",
                  "Lessons that point to the job behind them", "Recipes that point to the job behind them",
                  "Waiting for your word",
                  # the diagram
                  "messages today", "everyday asks", "builds, or by name", "looks in memory on", "chats saved",
                  "tool calls", "jobs today", "queued", "turns, both write it", "waiting", "asked today",
                  "merge asks", "gathers who you are, your diary, skills, memory", "Fox reads it with names masked",
                  "your ship", "Strongroom", "Reference room", "Job board", "Logbook", "Your in-tray", "Front door"):
        assert label in code, f"label missing: {label}"
    walls = re.search(r"^const WIR_WALLS = \[(.*?)\];", code, re.MULTILINE | re.DOTALL)
    assert walls and len(re.findall(r'^\s*"', walls.group(1), re.MULTILINE)) == 5, "five walls of copy"
    # the eight store cells, by the keys of stores.alfred and stores.fox
    for key in ("who", "facts", "events", "skills", "lessons", "recipes", "decisions", "journal"):
        assert f'["{key}", ' in code, f"store cell missing: {key}"


def test_the_diagram_keeps_the_mockup_geometry():
    code = _code()
    assert 'viewBox="0 0 1100 930"' in code
    assert 'role="img"' in code and 'aria-label="${esc(WIR_LABEL)}"' in code
    label = re.search(r"^const WIR_LABEL = (.*?);$", code, re.MULTILINE | re.DOTALL).group(1)
    assert len(label) > 200, "the aria-label describes the diagram in words"
    # three arrow markers, one per wing and one for the shared parts
    assert 'marker("alfred")' in code and 'marker("fox")' in code and 'marker("ice")' in code
    assert "<marker id=\"wr-ar-${wing}\"" in code and 'marker-end="url(#wr-ar-${wing})"' in code
    assert len(re.findall(r'wirLine\("[\d, ]+", "(?:alfred|fox|ice)"\)', code)) >= 10, "the lines"


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
    # the memory check is hidden when nothing was looked at or skipped
    gate = re.search(r"^function wirGate\(gate\)\{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE).group(1)
    assert "gate.looked" in gate and "gate.skipped" in gate and "<= 0" in gate
    # a figure that is not known leaves out its text, or only its number
    assert re.search(r"^const wirKnown = n => n != null", code, re.MULTILINE)
    assert 'return text ? `<text ' in _body(code, "wirTx")
    assert "wirKnown(n) ?" in code and "? `${words}, ${wirNum(n)}` : words" in code
    mp = _body(code, "wirMap")
    for key in ("flow.messages", "flow.to_alfred", "flow.to_fox", "flow.turns", "counts.chats_saved",
                "counts.fox_tools", "counts.jobs_today", "counts.queued", "counts.waiting", "counts.asked",
                "counts.merge_asks"):
        assert key in mp, f"the diagram does not read {key}"
    # a store cell with no count keeps its name and description
    store = _body(code, "wirStore")
    assert '!wirKnown(n) ? ""' in store and "label" in store and "says" in store
    # a failed read draws no panel at all
    assert re.search(r"const d = fail \? \{\} : data;", code)
    assert 'wirSet("map", fail ? "" : wirMap(d));' in code
    # every string and count from the server goes through the shared escaper
    assert "esc(Number(n).toLocaleString" in code
    assert code.count("esc(") >= 8


def test_one_colour_family_in_tokens_only():
    for name, text in (("wiring.js", _js()), ("wiring.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "orange", "red"):
            assert not re.search(rf"\b{colour}\b", text), f"{name}: names {colour}"
        assert "--estate-dot" not in text, f"{name}: the red dot is the canvas's alone"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline|fill|stroke):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--wr-", "--motion-", "--font-", "--text-", "--space")), \
                f"a colour that is not an Estate token: {value}"
    # no inline colour in the script, and no fill or stroke written as an attribute
    assert not re.search(r"style=\"[^\"]*(?:color|background)", _js())
    assert not re.search(r'\s(?:fill|stroke)="', _js())
    css = _css()
    for token in ("--estate-alfred", "--estate-fox", "--estate-line"):
        assert token in css
    assert "prefers-color-scheme" not in css, "no light theme"


def test_square_corners_focus_moving_lines_and_columns():
    css = _sheet()
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert not re.search(r'\srx="', _js()), "square boxes in the diagram"
    assert ".wr-mod::before" in css and ".wr-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus, "keyboard focus is visible"
    assert re.search(r"@keyframes wr-flow\{to\{stroke-dashoffset:", css), "the lines move"
    assert re.search(r"\.wr-ln\{[^}]*animation:wr-flow var\(--motion-", css)
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    assert "grid-template-columns:minmax(0,1fr) calc(340 * var(--estate-px))" in css
    assert re.search(r"\.wr-col\{[^}]*overflow-y:auto", css), "each column scrolls on its own"


def test_class_and_global_names_keep_to_the_page():
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("wr-") for c in classes), sorted(c for c in classes if not c.startswith("wr-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("wr-") for c in js_classes), sorted(js_classes)
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("wir", "WIR")), f"{name} does not start with wir or WIR"


def test_copy_rules():
    for name, text in (("wiring.js", _js()), ("wiring.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert "Master Nair" not in text, f"{name} invents a title"
        # "the Manor" is Alfred's area since 2026-12-11; the whole place is still the Estate
        assert "the whole manor" not in text.lower(), f"{name}: it is the Estate"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    strings = " ".join(re.findall(r'"([^"\\]*)"', _code()) + re.findall(r"`([^`]*)`", _code())).lower()
    for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "optimize", "learned", "color "):
        assert us not in strings, f"wiring.js: American spelling {us}"


def test_donna_and_gordon_are_on_the_diagram_with_their_lines():
    """The four-agent design: Donna's lookout and Gordon's watch, three
    floors each, with her brief to Alfred as data, her ideas and his verdicts
    to your in-tray, and Fox's changes to Gordon; and five walls."""
    script = (VIEWS / "wiring.js").read_text(encoding="utf-8") if "VIEWS" in globals() else \
        (Path(__file__).resolve().parents[2] / "estate/ops/static/views/wiring.js").read_text(encoding="utf-8")
    for words in ("The Library", "Reading room", "Editor's desk", "Shelf",
                  "The Precinct", "Evidence room", "Bench", "Records",
                  "her brief, as data", "build ideas", "changes and test results", "verdicts"):
        assert f'"{words}"' in script, words
    assert 'wirLine("410,760 410,124 450,124", "donna")' in script, "her brief goes to Alfred's context builder"
    assert script.count('"Five walls"') == 1
    css = (Path(__file__).resolve().parents[2] / "estate/ops/static/views/wiring.css").read_text(encoding="utf-8")
    assert "--wr-c:var(--estate-donna)" in css and "--wr-c:var(--estate-gordon)" in css
