"""DETERMINISTIC EVAL: the rooms' colour tokens (design/room-tokens.css).

Decision 0145: each room of The Estate has its own colours, and estate.css may
hold only greys and blues, so they live in a stylesheet of their own. It also
declares the three bundled typefaces for the desktop."""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
SHEET = STATIC / "design" / "room-tokens.css"
FONTS = STATIC / "design" / "fonts"

NAMES = ("ground", "accent", "fill", "ink", "muted", "line")
# room -> (ground, accent, fill)
ROOMS = {
    "manor": ("#04150c", "#38f28c", "#13894a"),
    "wing": ("#0b1a2c", "#3d8bff", "#2a78c8"),
    "library": ("#2b0612", "#ff5d7a", "#b4123a"),
    "precinct": ("#1d2024", "#c9ced4", "#59616c"),
}
FACES = {"display": "Michroma", "text": "Chakra Petch", "mono": "Share Tech Mono"}

FONT_FACE = re.compile(r"@font-face\s*\{([^{}]*)\}")
ROOT_BLOCK = re.compile(r":root\s*\{([^{}]*)\}")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\([^)]*\)")


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", SHEET.read_text(), flags=re.DOTALL)


def _tokens() -> dict[str, str]:
    """The :root block, as name -> value."""
    body = ROOT_BLOCK.search(_css()).group(1)
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", body)}


def test_every_room_has_its_colours_as_tokens():
    t = _tokens()
    for room, values in ROOMS.items():
        for name in NAMES:
            assert t.get(f"room-{room}-{name}"), f"--room-{room}-{name} is not declared"
        for name, value in zip(("ground", "accent", "fill"), values, strict=True):
            found = t[f"room-{room}-{name}"]
            assert found == value, f"--room-{room}-{name} must be {value}, found {found}"


def test_the_sheet_holds_only_font_faces_and_one_root_block():
    css = _css()
    assert len(ROOT_BLOCK.findall(css)) == 1
    rest = ROOT_BLOCK.sub("", FONT_FACE.sub("", css)).strip()
    assert not rest, f"room-tokens.css holds more than @font-face and :root: {rest[:200]!r}"
    outside = ROOT_BLOCK.sub("", css)
    assert not COLOUR.search(outside), f"a colour outside :root: {COLOUR.findall(outside)}"


def test_every_font_is_bundled_with_its_licence():
    faces = FONT_FACE.findall(_css())
    declared = []
    for face in faces:
        family = re.search(r'font-family\s*:\s*"([^"]+)"', face).group(1)
        weight = re.search(r"font-weight\s*:\s*(\d+)", face).group(1)
        declared.append((family, weight))
        urls = re.findall(r'url\("([^"]*)"\)', face)
        assert len(urls) == 1 and urls[0].startswith("/static/design/fonts/"), urls
        assert (FONTS / urls[0].removeprefix("/static/design/fonts/")).is_file(), f"{urls[0]} is not on disk"
    assert sorted(declared) == [("Chakra Petch", "300"), ("Chakra Petch", "400"), ("Chakra Petch", "600"),
                                ("Michroma", "400"), ("Share Tech Mono", "400")]
    for family in FACES.values():
        licence = FONTS / f"{family.lower().replace(' ', '-')}.LICENSE.txt"
        assert licence.is_file(), f"{family} has no licence file"


def test_each_face_token_starts_with_the_bundled_family():
    t = _tokens()
    for role, family in FACES.items():
        assert t[f"room-face-{role}"].startswith(f'"{family}",'), f"--room-face-{role}"


def test_the_precinct_holds_no_blue_and_no_red():
    """Silver only: red, green and blue sit within 24 of each other."""
    found = {name: value for name, value in _tokens().items() if name.startswith("room-precinct-")}
    assert found
    for name, value in found.items():
        for literal in COLOUR.findall(value):
            assert re.fullmatch(r"#[0-9a-fA-F]{6}", literal), f"--{name}: {literal} is not a six-digit hex"
            channels = [int(literal[i:i + 2], 16) for i in (1, 3, 5)]
            assert max(channels) - min(channels) <= 24, f"--{name}: {literal} is not a grey"


def test_no_em_dash():
    assert "—" not in SHEET.read_text()
