"""DETERMINISTIC EVAL: the Builds page (views/buildboard.js and views/buildboard.css).

Decision 0090. The page draws GET /api/buildboard and hides what is null. These
checks read the two files as text, as test_logbook_page.py does for Traces:
no sample figure from the mockup, every panel of the spec, a null panel drawn
as nothing, the Estate's one colour family in tokens, square corners,
keyboard focus, reduced motion, and the names it may use in the shared global
scope. The data module (estate/ops/buildboard.py) is not imported: the page is
pinned against the answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"

PANEL_TITLES = ("Job board", "This week", "Builders", "Steps", "Workshop log", "Files changed",
                "Checks", "Build tree", "Recipe in use", "The change", "Cost of this job",
                "Last full test run", "Ready for you", "Gordon's check")
# Each panel's draw function, and the guard that makes it draw nothing for null.
DRAWERS = ("bbdBoard", "bbdWeek", "bbdBuilders", "bbdJob", "bbdSteps", "bbdLog", "bbdFiles",
           "bbdChecks", "bbdTree", "bbdRecipe", "bbdChange", "bbdCost", "bbdSuite", "bbdReady")
# Drawers whose argument is a list, or a panel whose rows are the whole of it.
LISTS = ("bbdSteps", "bbdLog", "bbdFiles", "bbdTree")
# Figures and names the mockup carries as sample text; none may be copied in.
SAMPLES = ("Gmail sorter rules", "Weather card", "Faster call pickup", "78%", "24 min", "431k",
           "$1.02", "3,410", "Sonnet 5.5", "sorter_rules")


def _js() -> str:
    return (VIEWS / "buildboard.js").read_text(encoding="utf-8")


def _css() -> str:
    return (VIEWS / "buildboard.css").read_text(encoding="utf-8")


def _code() -> str:
    """The script without its comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def test_the_view_is_registered_and_reads_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.builds = lgView\(", code, re.MULTILINE)
    assert 'const BBD_URL = "/api/buildboard";' in code
    assert "const BBD_POLL_MS = 5000;" in code
    assert re.search(r'lgFetch\("buildboard", BBD_URL, BBD_POLL_MS\)', code)
    assert re.search(r'lgFetch\("buildboard:" \+ id, BBD_URL \+ "\?job=" \+ encodeURIComponent\(id\), BBD_POLL_MS\)', code)
    # lgFetch is the page's only read; the one post is Approve merge, on the approvals route
    assert not re.search(r"\bfetch\(|XMLHttpRequest", code)
    assert len(re.findall(r"postJSON\(", code)) == 1
    assert re.search(r"postJSON\(\"/api/approvals/\" \+ id \+ \"/approve\", \{\}\)", code)
    approve = code[code.index("async function bbdApprove("):]
    assert "postJSON(" in approve[: approve.index("\n}\n")], "the post lives in bbdApprove"
    # the picked job lives in BBD, and a row picks it by click or by Enter
    assert re.search(r"^const BBD = \{", code, re.MULTILINE)
    assert '<button type="button" class="bb-row' in code and "data-job=" in code
    assert 'aria-current="true"' in code
    # the skeleton is kept between polls, so scrolls and focus survive
    assert "function bbdHold(" in code and "function bbdAttach(" in code
    assert re.search(r"BBD\.html\[part\] !== html", code)
    # the rail keeps its count of jobs that need him
    assert 'getElementById("n-builds")' in code and '"needs_you"' in code


def test_the_page_shows_no_sample_figure():
    js, css = _js(), _css()
    for sample in SAMPLES:
        assert sample not in js, f"mockup sample in buildboard.js: {sample}"
        assert sample not in css, f"mockup sample in buildboard.css: {sample}"
    # no figure is written into the copy: a digit next to a unit is computed or absent
    code = _code()
    units = r"tokens?|min\b|steps?|slices?|jobs?|files?|clear|failed|passed|skipped|step-ups"
    figure = re.search(rf"[\"'`>]\s*\$?\d[\d,.]*\s*(?:%|[MkB]\b|{units})", code)
    assert not figure, f"a figure is written into the page: {figure.group(0) if figure else ''}"


def test_every_panel_of_the_spec_is_present():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    for label in ("jobs today", "jobs shipped", "rolled back", "passed first time", "Typical job, ask to live",
                  "at once", "idle", "Asked at", "Confirmed at", '"Must"', '"Must not"', '"Done when"',
                  '"pass"', '"fail"', '"not run"', '"not bound"', "so far", '"live"', "failed",
                  "Blind review", "Merged", "Back to Fox", "Not merged", "Learnt from", "past jobs",
                  '"Followed"', "at API rates", "Fox's own turns only; slice workers are not counted",
                  "Gordon passed this. Approve merges it and restarts the house. Type ship in the chat, or approve here.",
                  "Approve merge", "Pick a job from the board."):
        assert label in code, f"label missing: {label}"
    # the merge button is disabled until the card is ready
    ready = code[code.index("function bbdReady("):]
    ready = ready[: ready.index("\n}\n")]
    assert "card.ready" in ready and "disabled" in ready


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
        if name in LISTS:
            assert ".length" in guard, f"{name} must draw nothing for an empty list"
    # an empty board says so; no builder means Fox idle
    board = code[code.index("function bbdBoard("):]
    assert "No jobs on the board." in board[: board.index("\n}\n")]
    # a failed read draws no panel at all
    assert re.search(r"const d = fail \? \{\} : data;", code)
    # every string from the server goes through the shared escaper
    assert code.count("esc(") > 40


def test_one_colour_family_in_tokens_only():
    for name, text in (("buildboard.js", _js()), ("buildboard.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "orange", "red"):
            assert not re.search(rf"\b{colour}\b", text), f"{name}: names {colour}"
        assert "--estate-dot" not in text, f"{name}: the red dot is the canvas's alone"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--bb-", "--motion-", "--font-", "--text-", "--space")), \
                f"a colour that is not an Estate token: {value}"
    # no inline colour in the script
    assert not re.search(r"style=\"[^\"]*(?:color|background)", _js())
    assert "--estate-fox" in _css()
    assert "prefers-color-scheme" not in _css(), "no light theme"


def test_square_corners_focus_reduced_motion_and_columns():
    css = _sheet()
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".bb-mod::before" in css and ".bb-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus and "button" in focus.group(1) and ".bb-row" in focus.group(1), "keyboard focus on rows and the button"
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css
    assert re.search(r"\.bb-col\{[^}]*overflow-y:auto", css), "each column scrolls on its own"


def test_class_and_global_names_keep_to_the_page():
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("bb-") for c in classes), sorted(c for c in classes if not c.startswith("bb-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("bb-") for c in js_classes), sorted(js_classes)
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("bbd", "BBD")), f"{name} does not start with bbd or BBD"
    # views/builds.js owns these
    assert not re.search(r"^(?:const|let|var|function)\s+(?:BD_MODEL|BD|bd[A-Z])", _js(), re.MULTILINE)


def test_copy_rules():
    for name, text in (("buildboard.js", _js()), ("buildboard.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert "Master Nair" not in text, f"{name} invents a title"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    # British spelling in the copy the page writes (CSS property names are not copy)
    strings = " ".join(re.findall(r'"([^"\\]*)"', _code()) + re.findall(r"`([^`]*)`", _code())).lower()
    for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "optimize", "learned"):
        assert us not in strings, f"buildboard.js: American spelling {us}"
