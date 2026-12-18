"""DETERMINISTIC EVAL — the dashboard draws every value from design/tokens.css.

These checks keep style.css and the inline styles in js/ from writing values of
their own: colours, sizes, faces and spacing all come from the tokens, so a
redesign is a change to design/ alone."""

from __future__ import annotations

import re
from pathlib import Path

from evals.helpers import css_rules as _blocks
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
DESIGN = STATIC / "design"


def _style() -> str:
    return (STATIC / "style.css").read_text()


def _js() -> dict[str, str]:
    """Every dashboard script: js/ and the view modules under views/."""
    files = sorted((STATIC / "js").glob("*.js")) + sorted((STATIC / "views").glob("*.js"))
    return {f.name: f.read_text() for f in files}


def _sheets() -> dict[str, str]:
    """style.css and each view stylesheet under views/, by file name."""
    files = [STATIC / "style.css", *sorted((STATIC / "views").glob("*.css"))]
    return {f.name: f.read_text() for f in files}


def _decls(body: str) -> list[tuple[str, str]]:
    out = []
    for part in body.split(";"):
        if ":" in part:
            prop, val = part.split(":", 1)
            out.append((prop.strip().lower(), val.strip()))
    return out


def _declarations() -> list[tuple[str, str, str, str]]:
    """(file, selector, property, value) for style.css, each view stylesheet
    and every inline style="…" in the scripts."""
    rows = [(name, sel, p, v) for name, css in _sheets().items()
            for sel, body in _blocks(css) for p, v in _decls(body)]
    for name, src in _js().items():
        for m in re.finditer(r'style="([^"]*)"|style=\'([^\']*)\'', src):
            rows += [(name, "style=", p, v) for p, v in _decls(m.group(1) or m.group(2) or "")]
    return rows


def _is_svg_text(selector: str) -> bool:
    """The architecture and scatter charts are SVG. Their text sizes are in the
    viewBox's own units, drawn to fit boxes whose geometry is frozen, so the
    type scale does not apply to them."""
    return all(re.match(r"\.(arch|scatter)\b(?!-)", s.strip()) for s in selector.split(","))


def test_woff2_is_served_as_a_font():
    from estate.ops.dashboard import STATIC_TYPES

    assert STATIC_TYPES[".woff2"] == "font/woff2"


FONTS = DESIGN / "fonts"


def _all_css() -> dict[str, str]:
    """Every stylesheet under static/, by path relative to it."""
    return {str(f.relative_to(STATIC)): f.read_text() for f in sorted(STATIC.rglob("*.css"))}


def _font_faces() -> list[tuple[str, str]]:
    """(family, src url) for every @font-face in every stylesheet."""
    out = []
    for css in _all_css().values():
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
        for body in re.findall(r"@font-face\s*\{([^{}]*)\}", css):
            family = re.search(r"font-family:\s*\"([^\"]+)\"", body).group(1)
            out += [(family, u) for u in re.findall(r"url\(\"?([^\")]+)\"?\)", body)]
    return out


def test_every_font_face_is_a_local_file_with_its_licence_beside_it():
    faces = _font_faces()
    assert faces, "no @font-face found"
    licences = [p.name.removesuffix(".LICENSE.txt") for p in FONTS.glob("*.LICENSE.txt")]
    for family, url in faces:
        # The phone app names the same files under /phone/fonts/ (decision 0028).
        assert url.startswith(("/static/design/fonts/", "/phone/fonts/")), \
            f"{family}: {url} is not served from /static/design/fonts/ or /phone/fonts/"
        path = FONTS / url.rsplit("/", 1)[1]
        assert path.is_file(), f"{family}: {url} is not on disk"
        assert any(path.stem.startswith(lic) for lic in licences), f"{family}: no licence file beside {path.name}"


def test_each_face_token_names_a_bundled_face():
    tokens = (DESIGN / "tokens.css").read_text()
    bundled = {family for family, _ in _font_faces()}
    for name in ("display", "sans", "mono"):
        first = re.search(rf"--face-{name}:\s*\"([^\"]+)\"", tokens).group(1)
        assert first in bundled, f"--face-{name} starts with {first!r}, which has no @font-face"


def test_no_font_loads_from_the_network():
    texts = {**_all_css(), "index.html": _index()}
    for name, text in texts.items():
        assert not re.search(r"url\(\s*[\"']?(https?:)?//", text), f"{name} loads a url from the network"
        assert "fonts.googleapis" not in text and "fonts.gstatic" not in text, f"{name} loads a web font"


def test_design_files_load_before_style():
    html = _index()
    order = ["design/tokens.css", "design/type.css", "design/controls.css", "style.css"]
    pos = [html.find(f'href="/static/{name}"') for name in order]
    assert -1 not in pos, dict(zip(order, pos))
    assert pos == sorted(pos), "the design files must load before style.css"


COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def test_no_colour_literals():
    """Every colour is a token. (An HTML entity such as &#9662; is not a colour.)"""
    found = [(f, s, p, v) for f, s, p, v in _declarations() if COLOUR.search(v)]
    assert not found, f"raw colours — use a token: {found[:10]}"
    for name, src in _js().items():
        literal = re.findall(r"""["'`]\s*#[0-9a-fA-F]{3,8}\s*["'`]""", src)
        assert not literal, f"{name} has a colour literal: {literal}"


def test_accent_is_never_text():
    """Amber measures 1.56:1 on bone — a surface, not a text colour. Text uses
    --accent-fg; text on an amber fill uses --accent-ink."""
    found = [(f, s) for f, s, p, v in _declarations() if p == "color" and v == "var(--accent)"]
    assert not found, f"use --accent-fg for amber text: {found}"


LIGHT = re.compile(r"var\(--(?:shadow|glow)-[a-z]+\)")


def test_shadows_and_glows_are_tokens():
    """Dashboard v2 uses depth and light: a floating layer casts a shadow and a
    live or selected element glows. Each is a --shadow-* or --glow-* token, so
    one file decides how much light the dashboard has."""
    found = [(f, s, v) for f, s, p, v in _declarations()
             if p in ("box-shadow", "text-shadow") and v != "none"
             and not all(LIGHT.fullmatch(part.strip()) for part in v.split(","))]
    assert not found, f"box-shadow takes --shadow-* or --glow-* tokens only: {found}"


def test_a_glow_marks_live_or_selected():
    """A glow encodes a state. It sits on a selected element (.on, .is-on,
    [aria-selected]), a live one (.is-live, .live, .badge-live), or a focus."""
    marks = (".on", ".is-on", ".is-live", ".is-hot", "-live", "aria-selected", ":focus", ":hover", ".lg-readout")
    found = [(f, s) for f, s, p, v in _declarations()
             if p == "box-shadow" and "--glow-" in v and not any(m in s for m in marks)]
    assert not found, f"a glow marks a live or selected element only: {found}"


BUTTONS = re.compile(r"(?:^|[\s,>+~])(?:button|\.save|\.btn|\.sessbtn|#dsend|#mic|#dock-reopen|#nav-reopen)\b")


def test_buttons_never_fill():
    """Shared Memory's button has four levels and none of them is a colour fill."""
    grounds = {"transparent", "none", "var(--surface-paper)", "var(--surface-raised)", "var(--surface-sunk)", "var(--surface-bg)"}
    found = [(s, v) for f, s, p, v in _declarations()
             if f.endswith(".css") and BUTTONS.search(s) and p in ("background", "background-color") and v not in grounds]
    assert not found, f"buttons never fill: {found}"


def test_disabled_is_a_colour_not_an_opacity():
    found = [s for s, body in _blocks(_style()) if ":disabled" in s and "opacity" in body]
    assert not found, f"controls.css colours disabled controls; drop the opacity: {found}"


SIZES = {f"var(--text-{s})" for s in ("2xs", "xs", "sm", "base", "lg", "xl", "2xl", "3xl")}
# Four weights since dashboard v2: the display face needs a heavy cut beside
# the text face's two. A weight is a token (or the two numbers the port used).
WEIGHTS = {"400", "500", "normal", "var(--font-weight-normal)", "var(--font-weight-medium)",
           "var(--font-weight-bold)", "var(--font-weight-black)"}


def test_font_sizes_use_the_scale():
    found = [(f, s, v) for f, s, p, v in _declarations()
             if p == "font-size" and v not in SIZES | {"inherit"} and not _is_svg_text(s)]
    assert not found, f"font-size must be a --text-* token: {found[:10]}"
    shorthand = [(f, s, v) for f, s, p, v in _declarations() if p == "font" and v != "inherit"]
    assert not shorthand, f"use font-family/font-size, not the font shorthand: {shorthand}"


def test_weights_come_from_tokens():
    found = [(f, s, v) for f, s, p, v in _declarations() if p == "font-weight" and v not in WEIGHTS]
    assert not found, f"font-weight must be a --font-weight-* token: {found[:10]}"


def test_faces_come_from_tokens():
    found = [(f, s, v) for f, s, p, v in _declarations()
             if p == "font-family" and v != "inherit" and not v.startswith("var(--face-")]
    assert not found, f"font-family must be a --face-* token: {found}"


TRACKING = {"var(--tracking-label)", "var(--tracking-display)", "var(--tracking-tight)", "0", "normal"}


def test_tracking_comes_from_tokens():
    found = [(f, s, v) for f, s, p, v in _declarations()
             if p == "letter-spacing" and v not in TRACKING and not _is_svg_text(s)]
    assert not found, f"letter-spacing is a --tracking-* token or 0: {found}"


SHAPES = {"0", "var(--radius)", "var(--shape-chip)", "var(--shape-circle)", "var(--shape-pill)",
          "var(--shape-bubble)"}


def test_corners_come_from_tokens():
    found = [(f, s, v) for f, s, p, v in _declarations()
             if p == "border-radius" and not set(v.split()) <= SHAPES]
    assert not found, f"border-radius must be --radius or a --shape-* token: {found[:10]}"


def test_bubble_shape_is_only_the_chat_bubble():
    found = [(f, s) for f, s, p, v in _declarations() if "--shape-bubble" in v and ".bubble" not in s]
    assert not found, f"--shape-bubble is for the chat bubble only: {found}"


RAW_TIME = re.compile(r"(?<![\w-])\d*\.?\d+m?s\b")


def test_durations_come_from_tokens():
    """A transition anywhere, and any motion in a view stylesheet, takes its
    time from a --motion-* token. (The port's own keyframe animations in
    style.css keep the times they came with.)"""
    found = [(f, s, v) for f, s, p, v in _declarations()
             if RAW_TIME.search(v) and (p in ("transition", "transition-duration", "transition-delay")
                 or (f != "style.css" and p in ("animation", "animation-duration", "animation-delay")))]
    assert not found, f"motion uses the --motion-* tokens: {found}"


def test_native_controls_get_a_data_slot():
    """controls.css styles by data-slot. The views build controls as HTML
    strings, so util.js stamps the attribute instead of every string."""
    js = _js()
    assert re.search(r"^function stampSlots\(", js["util.js"], re.MULTILINE)
    assert re.search(r"^function watchSlots\(", js["util.js"], re.MULTILINE)
    assert "MutationObserver" in js["util.js"]
    assert re.search(r"^watchSlots\(\);", js["main.js"], re.MULTILINE), "main.js must call watchSlots() at bootstrap"


def test_title_has_no_ligatures():
    """Playfair Display SC's fi and fl ligatures are lowercase glyphs, so a
    title like "Graph workflows" rendered as "WORKfLOWS" between small caps."""
    title = "".join(body for sel, body in _blocks(_style()) if sel == "h1")
    assert "font-variant-ligatures:none" in title.replace(" ", "")


def test_theme_is_applied_before_paint():
    """The stored theme is applied in <head>, before the design files load,
    so a reader who chose dark never sees a flash of the light ground."""
    html = _index()
    head = html[: html.index("</head>")]
    script = head.find("alfred-theme")
    assert script != -1, "<head> must apply the stored alfred-theme"
    assert script < head.find('href="/static/design/tokens.css"'), "apply the theme before the design files load"


def test_theme_toggle_is_wired():
    assert 'id="theme-toggle"' in _index()
    assert re.search(r"^function cycleTheme\(", _js().get("theme.js", ""), re.MULTILINE)


def test_rail_links_carry_their_letter():
    """Collapsed, the rail shows each item's first letter (from data-short);
    the full name stays in aria-label for a screen reader and the tooltip."""
    links = re.findall(r'(<a href="#[^"]*"[^>]*data-v="[^"]*"[^>]*>)<span class="lbl">([^<]+)</span>', _index())
    # 29 since decision 0022 added Workshop stats; 26 since the three arena
    # races were removed (PORT_LOG 2026-12-09); 28 with Fox's page (decision 0074); 29 with Builds (decision 0079);
    # 30 with Command (decision 0088); 31 with Traces (decision 0089);
    # 32 with the Job table (decision 0090); 34 with Harness and Workflows (decision 0091);
    # 35 with the Estate's Memory page beside Memory pillars (decision 0092);
    # 36 with the Estate's Settings page (decision 0093); 37 with the Estate log (decision 0215)
    assert len(links) == 37, f"expected 37 rail links with a .lbl label, found {len(links)}"
    for tag, label in links:
        assert f'data-short="{label[0]}"' in tag, f"{label}: data-short must be its first letter"
        assert f'aria-label="{label}"' in tag, f"{label}: aria-label must be its full name"


def test_rail_resize_and_model_line_are_gone():
    """The rail collapses instead of resizing, and the model line moved to the
    chat dock's model chip."""
    src = _index() + "".join(_js().values())
    for gone in ("navW", "navHidden", "nav-resizer", "nav-reopen", 'id="model"', 'getElementById("model")'):
        assert gone not in src, f"{gone} belongs to the old sidebar"


UI_FUNCTIONS = ("uiCard", "uiBadge", "uiTable", "uiTabs", "uiNotice", "uiStatBand", "uiRow", "openDialog", "closeDialog",
                "uiButton", "uiLink", "openMenu", "closeMenu", "uiMenuLabel", "uiMenuItem", "uiMenuSep")

# Buttons and actions the views used to style by hand. index.html is the one
# exception: it is static, so its few buttons use the btn classes directly.
HAND_BUTTON = re.compile(r'<button[^>]*class="(save|sessbtn|msg-copy|mdcode-copy|connmodal-close|model-picker-toggle)[ "]')


def test_cards_buttons_and_actions_call_the_primitives():
    for name, src in _js().items():
        if name == "ui.js":
            continue
        assert not re.search(r'class="card[ "]', src), f"{name} writes a card by hand — call uiCard()"
        assert not re.search(r'class="reveal[ "]', src), f"{name} has an <a class=\"reveal\"> action — call uiButton() or uiLink()"
        hand = HAND_BUTTON.search(src)
        assert not hand, f"{name} styles a button by hand ({hand.group(1) if hand else ''}) — call uiButton()"


def test_line_heights_use_tokens():
    """--leading-normal is 1.55 in the dashboard and in Memory (design owner,
    2026-09-13); every other line height is one of the three tokens, or 1 for
    a single-line control."""
    allowed = {"1", "var(--leading-tight)", "var(--leading-snug)", "var(--leading-normal)"}
    found = [(f, s, v) for f, s, p, v in _declarations() if p == "line-height" and v not in allowed]
    assert not found, f"line-height must be a --leading-* token: {found[:10]}"
    assert re.search(r"--leading-normal:\s*1\.55;", (DESIGN / "type.css").read_text())


def test_primitives_are_defined_and_load_first():
    """Views build screens from js/ui.js, so it must define every primitive
    and load before any view calls one."""
    src = _js().get("ui.js", "")
    for fn in UI_FUNCTIONS:
        assert re.search(rf"^function {fn}\(", src, re.MULTILINE), f"js/ui.js must define {fn}"
    html = _index()
    assert "/static/js/ui.js" in html, "index.html must load js/ui.js"
    assert html.index("/static/js/ui.js") < html.index("/static/js/views.js"), "ui.js loads before the views"


OLD_NAME = re.compile(r"var\(--(?:bg|panel|line2?|ink[23]?|accent-soft|good-soft|bad-soft|good|mono)\)")

def test_no_old_names():
    """PR 1 kept the short names (--ink2, --line, …) as aliases so it could
    stay small. PR 3 moved every use onto the token name and deleted them."""
    assert not OLD_NAME.search(_style()), "style.css still reads an old name"
    for name, src in _js().items():
        assert not OLD_NAME.search(src), f"{name} still reads an old name"
    root = "".join(body for sel, body in _blocks(_style()) if sel == ":root")
    assert not re.search(r"--(bg|panel|line2?|ink[23]?|good|mono)\s*:", root), "the alias block is gone"


# Spacing comes from Memory's steps: the five named ones between things, and
# small multiples of --spacing inside one control (a badge's 2px, a menu's 6px).
SPACING_PART = re.compile(
    r"0|auto|var\(--space-[23468]\)|var\(--spacing\)|var\(--(control-pad-[xy]|field-pad-x|control-gap)\)"
    r"|calc\(var\(--spacing\) \* (0\.5|1|1\.5|5)\)|calc\(var\(--space-[23468]\) \* -1\)")


def _parts(value: str) -> list[str]:
    """Split a CSS value on spaces that are not inside parentheses."""
    parts, depth, cur = [], 0, ""
    for ch in value:
        depth += ch == "("
        depth -= ch == ")"
        if ch == " " and depth == 0:
            if cur:
                parts.append(cur)
            cur = ""
        else:
            cur += ch
    return parts + ([cur] if cur else [])


def test_spacing_comes_from_tokens():
    found = []
    for f, s, p, v in _declarations():
        if not (p.startswith(("padding", "margin")) or p in ("gap", "row-gap", "column-gap")):
            continue
        for part in _parts(v.replace("!important", "").strip()):
            if "${" not in part and not SPACING_PART.fullmatch(part):
                found.append((f, s, p, v))
                break
    assert not found, f"padding/margin/gap must use --space-* or calc(var(--spacing) * N): {found[:10]}"


PRIMITIVE_CLASSES = ("notice", "stat-band", "tabs", "tbl", "list-row", "badge")


def test_views_call_the_primitives():
    """A view calls uiNotice(), uiBadge() and the rest instead of writing
    their markup, so every Badge on screen is the same Badge."""
    for name, src in _js().items():
        if name == "ui.js":
            continue
        for cls in PRIMITIVE_CLASSES:
            assert not re.search(rf'class="{cls}[ "]', src), f"{name} writes a {cls} by hand — call the ui.js function"


def _dark_tokens() -> str:
    css = re.sub(r"/\*.*?\*/", "", (DESIGN / "tokens.css").read_text(), flags=re.DOTALL)
    return next(body for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css) if '[data-theme="dark"]' in sel)


def test_the_sonar_palette():
    """Decision 0024: a black ground under a 24px accent grid, and the named
    ink, accent, rule and state values."""
    dark = _dark_tokens()
    want = {"surface-bg": "#000000", "text-ink": "#DCEBF5", "accent": "#7CCBFF", "accent-fg": "#C9ECFF",
            "ok": "#6FE3D0", "warn": "#E9EE8A", "bad": "#FF4438", "approve": "#C29A5B", "ground-dense": "#000000"}
    for name, value in want.items():
        assert re.search(rf"--{name}:\s*{value};", dark), f"--{name} must be {value}"
    assert re.search(r"--rule:\s*color-mix\(in srgb, var\(--accent\) 22%, transparent\);", dark)
    assert re.search(r"--rule-hard:\s*color-mix\(in srgb, var\(--accent\) 55%, transparent\);", dark)
    ground = re.search(r"--ground:([^;]*);", dark).group(1)
    assert ground.count("rgb(124 203 255 / 0.045)") == 2 and ground.count("24px 24px") == 2


def test_approve_colour_is_only_approve_and_confirm():
    """--approve marks the two buttons that say yes to Alfred: Approve on a
    write, and Confirm on a lesson. Nothing else takes it."""
    found = [(f, s) for f, s, p, v in _declarations() if "--approve" in v and not re.search(r"approve|confirm", s)]
    assert not found, f"--approve is for Approve and Confirm only: {found}"
    # a busy (disabled) button keeps the disabled colour from controls.css
    loud = [s for f, s, p, v in _declarations() if "--approve" in v
            and not all(":not(:disabled)" in part for part in s.split(","))]
    assert not loud, f"--approve must skip a disabled button: {loud}"


def test_motion_is_three_movements_and_stops_for_reduced_motion():
    """Decision 0024: design/motion.css holds the sweep, the brackets drawing
    in and the number flash, times from --motion-* tokens, all off under
    prefers-reduced-motion. It loads after style.css."""
    css = re.sub(r"/\*.*?\*/", "", (DESIGN / "motion.css").read_text(), flags=re.DOTALL)
    assert sorted(re.findall(r"@keyframes ([\w-]+)", css)) == ["sonar-flash", "sonar-frame-in", "sonar-sweep"]
    assert not RAW_TIME.search(css.replace("1.015", "")), "motion.css takes its times from --motion-* tokens"
    assert "--motion-sweep: 6s;" in (DESIGN / "tokens.css").read_text()
    reduced = css[css.index("prefers-reduced-motion"):]
    for name in (".badge-live", ".page-in", ".num-flash"):
        assert name in reduced, f"{name} must stop under prefers-reduced-motion"
    assert "animation:none" in reduced.replace(" ", "")
    html = _index()
    assert html.index('href="/static/style.css"') < html.index('href="/static/design/motion.css"')
    main = _js()["main.js"]
    assert re.search(r"^function sonarMark\(", main, re.MULTILINE) and "num-flash" in main and "page-in" in main


def test_brackets_only_on_panels_you_can_act_on():
    found = [(f, s) for f, s, p, v in _declarations()
             if "--frame-brackets" in v and not all(re.search(r"card-action|ap-req", part) for part in s.split(","))]
    assert not found, f"corner brackets are for actionable panels only: {found}"
    assert any("--frame-brackets" in v for f, s, p, v in _declarations()), "style.css must draw the brackets"


def test_dense_pages_drop_the_grid_and_the_receipt_is_one_mono_line():
    rules = dict(_blocks(_style()))
    dense = next(sel for sel, body in rules.items() if "var(--ground-dense)" in body)
    for view in ("database", "observability", "evals"):
        assert f'body[data-view="{view}"]' in dense
    assert "document.body.dataset.view = view" in _js()["main.js"]
    line = "".join(body for sel, body in _blocks(_style()) if sel == ".btn.receipt-line").replace(" ", "")
    assert "white-space:nowrap" in line and "font-family:var(--face-mono)" in line


def test_overview_a1_square_hairlines_dotted_harness_mono_numbers_glowing_path():
    rules = {sel: body.replace(" ", "") for sel, body in _blocks(_style())}
    square = next(sel for sel, body in rules.items() if body == "rx:0")
    assert all(f".arch .{c}" in square for c in ("bx", "loopbox", "memgroup", "container"))
    assert "stroke-dasharray:14" in rules[".arch .container:not(.ops)"]
    assert "font-family:var(--face-mono)" in rules[".arch .ns"]
    assert "drop-shadow" in rules[".arch .flow.live"] and "var(--accent)" in rules[".arch .flow.live"]


SEG_TOKENS = re.compile(r"var\(--(rule|chart-[1-5]|accent|radius|spacing)\)")


def test_the_segmented_bar_is_drawn_from_tokens():
    """Spec 016: the segmented bar is a modifier class (.seg) on the existing
    bars, not a new primitive. Its rules read only --rule, --chart-*,
    --accent, --radius and --spacing, and draw no glyph."""
    rules = [(sel, body) for sel, body in _blocks(_style()) if re.search(r"\.seg\b", sel)]
    assert rules, "style.css must define the .seg modifier"
    assert any("mask-image" in body and "repeating-linear-gradient" in body for _, body in rules)
    for sel, body in rules:
        for prop, value in _decls(body):
            assert prop != "content", f"{sel} draws glyph content"
            for var in re.findall(r"var\([^)]*\)", value):
                assert SEG_TOKENS.fullmatch(var), f"{sel} {prop} reads {var}"
    js = _js()["observe.js"]
    assert 'class="obs-bar seg"' in js and 'class="wf-track seg"' in js


def test_the_command_page_is_titled_command_center():
    # the owner, 12 Dec: the header stays, with the live line, and reads "Command Center"
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "estate/ops/static/js/main.js").read_text()
    assert 'command:"Command Center"' in js


def test_the_website_estate_panel_draws_with_the_phone_hologram():
    # the owner, 12 Dec: the website shows the same Estate as the phone
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "estate/ops/static"
    html = (root / "index.html").read_text()
    order = [html.index(s) for s in ('views/command-estate.js', '/phone/holo.js', '/phone/estate.js', 'views/command-holo.js')]
    assert order == sorted(order)
    holo = (root / "views/command-holo.js").read_text()
    assert "function cmdHoloMount" in holo and "phDrawEstate(" in holo and "if (!CMD_HOLO.tokens) return;" in holo
