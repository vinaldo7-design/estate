"""DETERMINISTIC EVAL: the Command page (views/command.js and views/command.css).

Decision 0088. The page draws GET /api/command and hides what is null. These
checks read the two files as text: no sample figure from the mockup, every
panel of the spec, a null panel drawn as nothing, the Estate's one colour
family in tokens, square corners, keyboard focus, reduced motion, no keyword
list of its own, and the names it may use in the shared global scope."""

from __future__ import annotations

import re
from pathlib import Path

from estate.ops import command

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"

PANEL_TITLES = ("The Estate, live", "Waiting for you", "Tokens and cost today", "The channel",
                "Tokens by hour", "Fox's pipeline", "Alfred's desk", "Your next 24 hours", "The Studio")
# Each panel's draw function, and the guard that makes it draw nothing for null.
DRAWERS = ("cmdWaiting", "cmdSpend", "cmdLog", "cmdHours", "cmdPipeline", "cmdDesk", "cmdDay", "cmdStudio")
SAMPLES = ("123M", "$290", "$0.07", "300M", "Gmail sorter rules", "Dentist", "Priya", "35 min",
           "3,410", "2 days 9 h", "412")


def _js() -> str:
    return (VIEWS / "command.js").read_text(encoding="utf-8")


def _css() -> str:
    return (VIEWS / "command.css").read_text(encoding="utf-8")


def _code() -> str:
    """The script without its comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", _js())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def test_the_command_page_shows_no_sample_figure():
    js, css = _js(), _css()
    for sample in SAMPLES:
        assert sample not in js, f"mockup sample in command.js: {sample}"
        assert sample not in css, f"mockup sample in command.css: {sample}"
    # no figure is written into the copy: a digit next to a unit is computed or absent
    code = _code()
    units = r"tokens?|days?|h\b|min\b|tests?|jobs?|queued|waiting|nudges?|sorted|flagged"
    figure = re.search(rf"[\"'`>]\s*\$?\d[\d,.]*\s*(?:%|[MkB]\b|{units})", code)
    assert not figure, f"a figure is written into the page: {figure.group(0) if figure else ''}"
    assert "about 35" not in code and "Replay the handoff" not in code
    assert "first word" not in code.lower()


def test_every_panel_of_the_spec_is_present():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    assert "each icon is an agent, drag to turn" in code
    assert "Nothing is waiting." in code
    assert "Alfred answers unless you start with Fox's name. Tab switches who gets it." in code
    for label in ("if paid at API rates", "actually spent", "Processor", "Memory", "Storage",
                  "Phone link", "Voice", "tests pass", "Next: "):
        assert label in code, f"label missing: {label}"
    assert re.search(r'CMD_STAGES = \["Plan", "Build", "Test", "Review", "Merge"\]', code)


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
    # the canvas panel is hidden when the estate is null or its script is missing
    assert re.search(r'const drawn = !!d\.estate && typeof cmdEstSet === "function";', code)
    assert 'typeof cmdEstMount === "function"' in code
    # a failed read draws no panel at all
    assert re.search(r"const d = fail \? \{\} : data;", code)


def test_one_colour_family_in_tokens_only():
    for name, text in (("command.js", _js()), ("command.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
        for colour in ("green", "amber", "yellow", "purple", "orange", "red"):
            assert not re.search(rf"\b{colour}\b", text.replace("red dots", "")), f"{name}: names {colour}"
        assert "--estate-dot" not in text, f"{name}: the red dot is the canvas's alone"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--cm-", "--motion-", "--font-", "--text-", "--space")), \
                f"a colour that is not an Estate token: {value}"


def test_square_corners_focus_and_reduced_motion():
    css = _sheet()
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".cm-mod::before" in css and ".cm-mod::after" in css, "the corner ticks"
    assert re.search(r":focus-visible[^{]*\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css  # the centre keeps a floor


def test_the_routing_lists_come_from_the_server():
    """The chip uses only the lists in the answer, so it agrees with the log."""
    code = _code()
    strings = set(re.findall(r'"([^"\\]*)"', code)) | set(re.findall(r"'([^'\\]*)'", code))
    words = {"lucius"}
    assert not strings & words, f"a routing word is written into the script: {sorted(strings & words)}"
    assert "r.names" in code and "r.keywords" not in code and "r.last" not in code
    assert f'CMD_PICKED = "{command.PICKED}"' in code


def test_a_message_is_never_dropped_without_a_word():
    """Decision 0174: a send that cannot go, or a reply the log will not draw
    (a job queued for a busy Fox, a refusal), is said under the command line."""
    code = _code()
    send = code[code.index("async function cmdSend(){"):code.index("function cmdUnlogged(")]
    assert send.count("return cmdNote(") == 2 and "cmdUnlogged(to)" in send
    assert 'data-part="note" role="status"' in code
    assert "if (!text) return;" in send   # only an empty box sends nothing, silently


def test_tab_flips_only_with_text_so_focus_is_never_trapped():
    code = _code()
    assert re.search(r'e\.key === "Tab" && !e\.shiftKey[^)]*CMD\.input\.value\.trim\(\)\)', code)
    assert "never trapped" in _js()


def test_class_and_global_names_keep_to_the_page():
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("cm-") for c in classes), sorted(c for c in classes if not c.startswith("cm-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    # tpk- is the shared talk-model picker's (views/talkpick.js, decision 0229)
    assert js_classes and all(c.startswith(("cm-", "tpk-")) for c in js_classes), sorted(js_classes)
    names = re.findall(r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("cmd", "CMD")), f"{name} does not start with cmd or CMD"
        assert not name.startswith(("cmdEst", "CMD_EST")), f"{name} belongs to command-estate.js"


def test_no_em_dash():
    for name, text in (("command.js", _js()), ("command.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"


def test_the_view_is_registered_and_reads_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.command = lgView\(", code, re.MULTILINE)
    assert re.search(r'lgFetch\("command", CMD_URL, CMD_POLL_MS\)', code)
    assert 'const CMD_URL = "/api/command";' in code
    # the send goes through the dock, to the agent the chip shows
    assert "chatAgentNext = to;" in code and "sendChat(dock)" in code
    # Approve and Decline post to the approvals routes that exist
    assert '"/api/approvals/" + Number(id) + "/" + verb' in code
