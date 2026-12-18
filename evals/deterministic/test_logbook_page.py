"""DETERMINISTIC EVAL: the Traces page (views/logbook.js and views/logbook.css).

Decision 0089. The page draws GET /api/logbook and hides what is null. These
checks read the two files as text, as test_command_page.py does for Command:
no sample figure from the mockup, every panel of the spec, a null panel drawn
as nothing, the Estate's one colour family in tokens, square corners,
keyboard focus, reduced motion, and the names it may use in the shared global
scope. The data module (estate/ops/logbook.py) is not imported: the page is
pinned against the answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"

PANEL_TITLES = ("Logbook, today", "Tools used most", "Every loop of this turn",
                "Every piece of context he was given", "What he said back", "Workers on this job",
                "Today in numbers", "Slowest steps", "Paths worth keeping", "Front door by channel",
                "Turns by hour")
# Each panel's draw function, and the guard that makes it draw nothing for null.
DRAWERS = ("lbkLog", "lbkTools", "lbkLoops", "lbkContext", "lbkReply", "lbkWorkers", "lbkNumbers",
           "lbkSlowest", "lbkPaths", "lbkDoors", "lbkHours")
# Figures and names a mockup page carries as sample text; none may be copied in.
SAMPLES = ("memory_search", "briefing.md", "Strongroom read", "$4.12", "1.2M", "38k", "4.2 s",
           "12 turns", "Gmail sorter rules", "Dentist", "Priya")


def _js() -> str:
    return (VIEWS / "logbook.js").read_text(encoding="utf-8")


def _css() -> str:
    return (VIEWS / "logbook.css").read_text(encoding="utf-8")


def _code() -> str:
    """The script without its comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def test_the_view_is_registered_and_reads_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.logbook = lgView\(", code, re.MULTILINE)
    assert 'const LBK_URL = "/api/logbook";' in code
    assert "const LBK_POLL_MS = 5000;" in code
    assert re.search(r'lgFetch\("logbook", LBK_URL, LBK_POLL_MS\)', code)
    assert re.search(r'lgFetch\("logbook:" \+ id, LBK_URL \+ "\?turn=" \+ encodeURIComponent\(id\), LBK_POLL_MS\)', code)
    # lgFetch is the page's only read: no fetch or post of its own
    assert not re.search(r"\bfetch\(|postJSON\(|XMLHttpRequest", code)
    # the picked turn lives in LBK, and a row picks it by click or by Enter
    assert re.search(r"^const LBK = \{", code, re.MULTILINE)
    assert '<button type="button" class="lk-row' in code and "data-turn=" in code
    assert 'aria-current="true"' in code
    # the skeleton is kept between polls, so scrolls survive
    assert "function lbkHold(" in code and "function lbkAttach(" in code
    assert re.search(r"LBK\.html\[part\] !== html", code)


def test_the_page_shows_no_sample_figure():
    js, css = _js(), _css()
    for sample in SAMPLES:
        assert sample not in js, f"mockup sample in logbook.js: {sample}"
        assert sample not in css, f"mockup sample in logbook.css: {sample}"
    # no figure is written into the copy: a digit next to a unit is computed or absent
    code = _code()
    units = r"tokens?|turns?|ms\b|s\b|min\b|loops?|calls?|steps?|cached|jobs?|failed"
    figure = re.search(rf"[\"'`>]\s*\$?\d[\d,.]*\s*(?:%|[MkB]\b|{units})", code)
    assert not figure, f"a figure is written into the page: {figure.group(0) if figure else ''}"
    assert "first word" not in (js + css).lower()


def test_every_panel_of_the_spec_is_present():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    for label in ("if paid at API rates", "typical reply", "No turns yet today.",
                  "Pick a turn from the logbook.", "as sent in loop", "running", "failed", "cached"):
        assert label in code, f"label missing: {label}"
    assert '" > "' in code, "a path's tools are joined with ' > '"


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
        if name not in ("lbkLog", "lbkNumbers", "lbkContext", "lbkReply"):
            assert ".length" in guard, f"{name} must draw nothing for an empty list"
    # an empty logbook says so; it does not vanish
    log = code[code.index("function lbkLog("):]
    log = log[: log.index("\n}\n")]
    assert "No turns yet today." in log
    # a failed read draws no panel at all
    assert re.search(r"const d = fail \? \{\} : data;", code)
    # every string from the server goes through the shared escaper
    assert code.count("esc(") > 20


def test_one_colour_family_in_tokens_only():
    for name, text in (("logbook.js", _js()), ("logbook.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "orange", "red"):
            assert not re.search(rf"\b{colour}\b", text), f"{name}: names {colour}"
        assert "--estate-dot" not in text, f"{name}: the red dot is the canvas's alone"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--lk-", "--motion-", "--font-", "--text-", "--space")), \
                f"a colour that is not an Estate token: {value}"
    # no inline colour in the script: cached and uncached differ by class
    assert not re.search(r"style=\"[^\"]*(?:color|background)", _js())
    assert "--estate-alfred" in _css() and "--estate-fox" in _css()


def test_square_corners_focus_reduced_motion_and_columns():
    css = _sheet()
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".lk-mod::before" in css and ".lk-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus and "button" in focus.group(1), "keyboard focus on the row buttons"
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css


def test_class_and_global_names_keep_to_the_page():
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("lk-") for c in classes), sorted(c for c in classes if not c.startswith("lk-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("lk-") for c in js_classes), sorted(js_classes)
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("lbk", "LBK")), f"{name} does not start with lbk or LBK"


def test_copy_rules():
    for name, text in (("logbook.js", _js()), ("logbook.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert "Master Nair" not in text, f"{name} invents a title"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    # British spelling in the copy the page writes (CSS property names are not copy)
    strings = " ".join(re.findall(r'"([^"\\]*)"', _code()) + re.findall(r"`([^`]*)`", _code())).lower()
    for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "optimize"):
        assert us not in strings, f"logbook.js: American spelling {us}"
