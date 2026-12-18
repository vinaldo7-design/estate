"""DETERMINISTIC EVAL: the Overview page (views/rooms.js, views/rooms-estate.js, views/rooms.css).

Decision 0091. The page draws GET /api/rooms and hides what is null; the large
3D Estate is its own drawing module beside views/command-estate.js. These
checks read the three files as text, as test_buildboard_page.py does for
Builds: no sample figure from the mockup, every panel of the spec, a null panel
drawn as nothing, the Estate's one colour family in tokens with the dot colour
for the two dots alone, square corners, keyboard focus, reduced motion, the
canvas that turns by hand and stops off the page, and the names each file may
use in the shared global scope. The data module (estate/ops/rooms.py) is not
imported: the page is pinned against the answer's shape in the decision alone."""

from __future__ import annotations

import re
from pathlib import Path

from evals.helpers import js_block as _body
from evals.helpers import view_source as _read

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"

PANEL_TITLES = ("Rooms", "The Estate today", "The Estate", "Today through the rooms", "How work moves")
# Each panel's draw function, and the guard that makes it draw nothing for null data.
DRAWERS = ("rmsList", "rmsToday", "rmsRoom", "rmsVisits")
# Drawers whose argument is a list.
LISTS = ("rmsList", "rmsVisits")
# The thirteen rooms, by group, as the room list and the descriptions name them.
ROOMS = ("Strongroom", "Sorting room", "Briefing room", "Office",
         "Your in-tray", "Job board", "Logbook", "Master switch",
         "Reference room", "Drafting room", "Workshop", "Workshop copy", "Inspection bay")
# Figures the mockup carries as sample text; none may be copied in. The short
# ones are matched as whole figures, the rest anywhere.
SAMPLES = ("64", "9", "412", "4.2k", "02:00", "3,410", "7 jobs", "2 days 9 h", "19 tables, 54 MB", "54 MB",
           "14 min ago", "1 of 3 busy", "41 min", "1 file")


def _js() -> str:
    return _read("rooms.js")


def _est() -> str:
    return _read("rooms-estate.js")


def _css() -> str:
    return _read("rooms.css")


def _strip(text: str) -> str:
    """A script without its line comments."""
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", text)


def _code() -> str:
    return _strip(_js())


def _est_code() -> str:
    return _strip(_est())


def _sheet() -> str:
    """The stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", _css(), flags=re.DOTALL)


def test_the_view_is_registered_and_reads_its_route():
    code = _code()
    assert re.search(r"^VIEWS\.overview = lgView\(", code, re.MULTILINE)
    assert 'const RMS_URL = "/api/rooms";' in code
    assert "const RMS_POLL_MS = 5000;" in code
    assert re.search(r'lgFetch\("rooms", RMS_URL, RMS_POLL_MS\)', code)
    # lgFetch is the page's only read, and neither script posts anything
    for name, text in (("rooms.js", code), ("rooms-estate.js", _est_code())):
        assert not re.search(r"\bfetch\(|XMLHttpRequest|postJSON\(|WebSocket|EventSource|sendBeacon", text), name
    # the picked room lives in RMS, Office first, and a row picks it by click or by Enter
    assert re.search(r"^const RMS = \{", code, re.MULTILINE)
    assert 'const RMS_DEFAULT_ROOM = "Office";' in code and "pick: RMS_DEFAULT_ROOM" in code
    assert '<button type="button" class="rm-row' in code and "data-room=" in code
    assert 'aria-current="true"' in code
    # the skeleton is kept between polls, so scrolls, focus and the canvas survive
    assert "function rmsHold(" in code and "function rmsAttach(" in code
    assert re.search(r"RMS\.html\[part\] !== html", code)
    assert code.count("<canvas") == 1 and "<canvas" in _body(code, "function rmsBuild(")
    assert 'RMS.canvas = root.querySelector(".rm-canvas")' in code
    # the drawing is mounted once per visit and handed the estate only when it changed
    assert 'if (!RMS.live && typeof rmsEstMount === "function") rmsEstMount(RMS.canvas);' in code
    assert re.search(r'typeof rmsEstSet === "function"', code)
    assert "if (text !== RMS.estate){ RMS.estate = text; rmsEstSet(d.estate); }" in code
    assert "rmsEstPick(RMS.pick)" in code
    # a stale notice when the server stops answering
    assert "The server has stopped answering, so nothing is shown." in code


def test_the_page_shows_no_sample_figure():
    for name, text in (("rooms.js", _js()), ("rooms-estate.js", _est()), ("rooms.css", _css())):
        for sample in SAMPLES:
            if re.fullmatch(r"[\d.,]+", sample):
                found = re.search(rf"(?<![\w.,]){re.escape(sample)}(?![\w.,%])", _strip(text) if name.endswith(".js") else text)
                # numbers in the drawing are geometry; a sample figure is one inside a string
                if found and name.endswith(".js"):
                    strings = re.findall(r'"([^"\\]*)"|`([^`]*)`', _strip(text))
                    found = any(re.search(rf"(?<![\w.,]){re.escape(sample)}(?![\w.,%])", a or b) for a, b in strings)
                assert not found, f"mockup sample in {name}: {sample}"
            else:
                assert sample not in text, f"mockup sample in {name}: {sample}"
    # no figure is written into the copy: a digit next to a unit is computed or absent
    units = r"turns?|jobs?|visits?|tables?|MB|min\b|h\b|s\b|days?|waiting|busy|ago|wait"
    for name, code in (("rooms.js", _code()), ("rooms-estate.js", _est_code())):
        figure = re.search(rf"[\"'`>]\s*\d[\d,.]*\s*(?:%|[MkB]\b|{units})", code)
        assert not figure, f"a figure is written into {name}: {figure.group(0) if figure else ''}"
    # the descriptions are copy about how the Estate is built: no figure in them
    about = _body(_code(), "const RMS_ABOUT = {").replace("};", "")
    assert not re.search(r"\d", about), "a figure in the room descriptions"


def test_every_panel_of_the_spec_is_present():
    code = _code()
    for title in PANEL_TITLES:
        assert f'"{title}"' in code, f"panel title missing: {title}"
    for label in ("The Manor", "Corridor", "The Wing", "Alfred is here", "Fox is here",
                  '"turns"', '"jobs"', '"asked of you"', '"Up since"', '"Records kept"', "tables",
                  "pick a room on the left", "visits, time inside"):
        assert label in code, f"label missing: {label}"
    # the groups in the order the room list draws them, read from rooms[i].group
    assert re.search(r'key: "alfred".*\n.*key: "corridor".*\n.*key: "fox"', code)
    assert "r.group === g.key" in code
    # the thirteen descriptions, each a wing and one sentence
    about = _body(code, "const RMS_ABOUT = {")
    pairs = re.findall(r'^\s*"([^"]+)": \["([^"]+)", "([^"]+)"\],$', about, re.MULTILINE)
    assert [p[0] for p in pairs] == list(ROOMS)
    for name, wing, sentence in pairs:
        assert wing in ("The Manor", "Corridor", "The Wing"), name
        assert sentence.endswith(".") and sentence.count(". ") == 0, f"{name}: one sentence"
    # a room the copy does not know shows its name and facts only
    room = _body(code, "function rmsRoom(")
    assert "RMS_ABOUT[room.name] || null" in room and 'about ? about[0] : ""' in room
    assert "f.k" in room and "f.v" in room
    # the durations: seconds, minutes and seconds, hours and minutes
    dur = _body(code, "function rmsDur(")
    assert "`${s} s`" in dur and "min" in dur and " h " in dur
    # Up since is worked out from today.up_since and the answer's clock
    assert "rmsSince(today.up_since, now)" in code


def test_each_panel_draws_nothing_for_null_data():
    code = _code()
    for name in DRAWERS:
        found = re.search(rf"^function {name}\((\w+)[^)]*\)\{{\n\s*if \(([^\n]*)\) return \"\";", code, re.MULTILINE)
        assert found, f'{name} must start with a guard that returns "" for null data'
        arg, guard = found.group(1), found.group(2)
        assert arg in guard, f"{name}'s guard does not test its argument"
        if name in LISTS:
            assert ".length" in guard, f"{name} must draw nothing for an empty list"
    # each figure of the Estate today is hidden when null
    today = _body(code, "function rmsToday(")
    for field in ("turns", "jobs", "asked"):
        assert f"today.{field} != null" in today, f"today.{field} is not hidden when null"
    assert "rec.tables != null" in today and "rec.bytes != null" in today
    # a room is listed under today's visits only above none, and its time only when known
    visits = _body(code, "function rmsVisits(")
    assert "r.visits != null && Number(r.visits) > 0" in visits and "r.seconds != null" in visits
    # who is in a room is said only for the two agents the server names
    assert "RMS_WHO[w]" in _body(code, "function rmsList(")
    # a failed read draws no panel at all, and a null estate hides the canvas's panel
    assert re.search(r"const d = fail \? \{\} : data;", code)
    assert "const drawn = !!d.estate &&" in code and "RMS.parts.estate.hidden = !drawn;" in code
    # every string from the server goes through the shared escaper
    assert code.count("esc(") > 20


def test_one_colour_family_in_tokens_only():
    for name, text in (("rooms.js", _js()), ("rooms-estate.js", _est()), ("rooms.css", _css())):
        assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", text), f"{name}: a hex colour"
        assert not re.search(r"\b(?:rgba?|hsla?)\(", text), f"{name}: a colour function"
    for name, text in (("rooms.js", _js()), ("rooms.css", _css()), ("rooms-estate.js", _est_code())):
        for colour in ("green", "amber", "yellow", "purple", "orange", "red"):
            assert not re.search(rf"\b{colour}\b", text), f"{name}: names {colour}"
    # the dot colour is the canvas's, and there only for the two dots
    for name, text in (("rooms.js", _js()), ("rooms.css", _css())):
        assert "--estate-dot" not in text, f"{name}: the dot colour is the canvas's alone"
    est = _est_code()
    assert 'dot: "--estate-dot"' in est and 'ring: "--estate-dot-ring"' in est
    assert est.count("--estate-dot\"") == 1
    assert est.count("look.dot") == 1 and re.search(r"fillStyle = look\.dot;", est)
    assert re.search(r"strokeStyle = look\.ring;", est)
    # the drawing reads every colour and face from the tokens, each one defined
    assert "getComputedStyle(rmsEstView.canvas)" in est
    tokens = (STATIC / "design" / "estate.css").read_text(encoding="utf-8")
    names = set(re.findall(r'"(--estate-[\w-]+)"', _est()))
    assert {"--estate-face-display", "--estate-face-text"} <= names
    for token in names:
        assert f"{token}:" in tokens, f"{token} is not in design/estate.css"
    colours = re.findall(r"(?:color|background|border[\w-]*|outline):\s*([^;}]+)", _sheet())
    assert colours
    for value in colours:
        for var in re.findall(r"var\((--[\w-]+)", value):
            assert var.startswith(("--estate-", "--rm-", "--motion-", "--font-", "--text-", "--space")), \
                f"a colour that is not an Estate token: {value}"
    # no inline colour in the scripts
    for text in (_js(), _est()):
        assert not re.search(r"style=\"[^\"]*(?:color|background)", text)
    assert "--estate-fox" in _css()
    assert "prefers-color-scheme" not in _css(), "no light theme"


def test_square_corners_focus_reduced_motion_and_columns():
    css = _sheet()
    for value in re.findall(r"border-radius:\s*([^;}]+)", css):
        assert value.strip() == "0", f"a rounded corner: {value}"
    assert ".rm-mod::before" in css and ".rm-mod::after" in css, "the corner ticks"
    focus = re.search(r"([^{}]*:focus-visible[^{]*)\{[^}]*outline:\s*2px solid var\(--estate-highlight\)", css)
    assert focus and "button" in focus.group(1) and ".rm-row" in focus.group(1) and ".rm-canvas" in focus.group(1), \
        "keyboard focus on rows, buttons and the canvas"
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    # the centre canvas keeps a floor and the side columns give way, so the
    # 3D Estate is not squeezed when the chat panel is open (1440 wide)
    assert "minmax(calc(280 * var(--estate-px)),1.6fr)" in css
    assert re.search(r"\.rm-col\{[^}]*overflow-y:auto", css), "each column scrolls on its own"
    canvas = re.search(r"\.rm-canvas\{([^}]*)\}", css)
    assert canvas and "max-width:100%" in canvas.group(1) and "height:auto" in canvas.group(1)
    assert "calc(694 * var(--estate-px))" in canvas.group(1)
    # headings are h2
    assert '<h2 class="rm-title">' in _code() and "<h1" not in _code()


def test_the_large_estate_draws_and_turns_like_the_command_one():
    est = _est_code()
    for name in ("rmsEstMount", "rmsEstSet", "rmsEstPick"):
        assert re.search(rf"^function {name}\(", est, re.MULTILINE), f"{name} is not defined"
    assert "const RMS_EST_W = 694;" in est and "const RMS_EST_H = 636;" in est
    assert "window.devicePixelRatio" in est
    # the shared label placer, guarded so a missing one does not throw
    assert 'typeof cmdEstPlaceLabels === "function"' in est
    assert "cmdEstPlaceLabels(labels, RMS_EST_W, RMS_EST_H)" in est
    # its own state: the Command canvas's is never read or written
    assert "cmdEstView" not in _est() and re.search(r"^const rmsEstView = \{", est, re.MULTILINE)
    # the two wings, the corridor boxes and the in-tray
    drawn = re.findall(r'\{name: "([^"]+)", wing: "([af])"', est)
    assert drawn == [(n, "a") for n in ROOMS[:4]] + [(n, "f") for n in ROOMS[8:]]
    for place in ("Master switch", "Job board", "Logbook", "Your in-tray", "Front door"):
        assert f'"{place}"' in est
    assert "rmsEstTrayHeight(" in est and "waiting" in est
    # the picked room is drawn lit and labelled, corridor box or not
    assert est.count("rmsEstPicked(") >= 4
    # still under reduced motion, and it still drags
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in est
    assert re.search(r"const t = rmsEstReduced\(\) \? 0 :", est)
    assert re.search(r"const moving = !rmsEstReduced\(\)", est), "no pulsing or bobbing when still"
    for event in ("pointerdown", "pointermove", "pointerup", "pointercancel", "keydown"):
        assert f'addEventListener("{event}"' in est, f"no {event} handler"
    assert '"ArrowLeft"' in est and '"ArrowRight"' in est
    # stops when the page moves on; a picture in words, reachable by keyboard
    assert "requestAnimationFrame(tick)" in est and "if (!canvas.isConnected) return;" in est
    assert 'setAttribute("role", "img")' in est and 'setAttribute("aria-label"' in est
    assert 'setAttribute("tabindex", "0")' in est
    # labels fade when the view is end-on
    assert "Math.abs(Math.cos(yaw))" in est


def test_class_and_global_names_keep_to_the_page():
    css = _sheet()
    classes = set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.sub(r"\d+\.\d+", "", css)))
    assert classes and all(c.startswith("rm-") for c in classes), sorted(c for c in classes if not c.startswith("rm-"))
    js_classes = {c for attr in re.findall(r'class="([^"$]*)"', _js()) for c in attr.split()}
    assert js_classes and all(c.startswith("rm-") for c in js_classes), sorted(js_classes)
    top = r"^(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)"
    names = re.findall(top, _js(), re.MULTILINE)
    assert names
    for name in names:
        assert name.startswith(("rms", "RMS")), f"{name} does not start with rms or RMS"
        assert not name.startswith(("rmsEst", "RMS_EST")), f"{name} belongs to views/rooms-estate.js"
    est = re.findall(top, _est(), re.MULTILINE)
    assert est
    for name in est:
        assert name.startswith(("rmsEst", "RMS_EST")), f"{name} does not start with rmsEst or RMS_EST"


def test_copy_rules():
    for name, text in (("rooms.js", _js()), ("rooms-estate.js", _est()), ("rooms.css", _css())):
        assert "—" not in text and "&mdash;" not in text, f"{name} has an em-dash"
        assert "Master Nair" not in text, f"{name} invents a title"
        # "the Manor" is Alfred's area since 2026-12-11; the whole place is still the Estate
        assert "the whole manor" not in text.lower(), f"{name}: it is the Estate"
        assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text), f"{name} has an emoji"
    # British spelling in the copy the scripts write (CSS property names are not copy)
    for name, code in (("rooms.js", _code()), ("rooms-estate.js", _est_code())):
        strings = " ".join(re.findall(r'"([^"\\]*)"', code) + re.findall(r"`([^`]*)`", code)).lower()
        for us in ("behavior", "analyze", "summarize", "favorite", "canceled", "optimize", "learned", "center of"):
            assert us not in strings, f"{name}: American spelling {us}"
