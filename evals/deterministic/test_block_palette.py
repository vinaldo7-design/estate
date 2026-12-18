"""The block palette stays readable for people who do not see red and green apart.

The dashboard gives each kind of prompt block one hue and uses a separate set
of hues for states (ok, warning, dropped, blocked). This test reads those
tokens out of design/tokens.css, simulates protanopia and deuteranopia, and
fails when two hues that can sit side by side come out too close in any of the
three ways of seeing.

The simulation uses the full-severity matrices from Machado, Oliveira and
Fernandes (2009) on linear RGB. The distance is CIE76 (plain Euclidean
distance in CIELAB), where about 2 is a just-noticeable difference.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

TOKENS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "design" / "tokens.css"

# Prompt order: the order blocks sit in a call's bar.
ORDER = ["tools", "soul", "system_other", "fact", "episode", "skill", "brain", "history",
         "user", "assistant_text", "tool_use", "tool_result"]
STATES = ["ok", "warn", "bad", "blocked"]
# Pairs that touch in a real bar besides prompt-order neighbours: a block type
# can be absent, and the loop appends assistant text, tool calls and results.
ALSO_ADJACENT = [
    ("tool_result", "assistant_text"), ("tool_result", "tool_use"), ("history", "assistant_text"),
    ("soul", "fact"), ("soul", "skill"), ("system_other", "skill"), ("system_other", "history"),
    ("episode", "history"), ("fact", "history"), ("skill", "history"), ("brain", "history"),
    ("user", "tool_use"), ("user", "assistant_text"), ("soul", "history"), ("system_other", "user"),
    ("tools", "system_other"),
]
ADJACENT = list(itertools.pairwise(ORDER)) + ALSO_ADJACENT

MIN_ADJACENT = 20     # two blocks that touch in a bar
MIN_ANY_BLOCKS = 11   # any two blocks, which meet in a legend
MIN_STATE_BLOCK = 11  # a state mark drawn on or beside a block
MIN_STATES = 16       # two state marks

PROTAN = [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]]
DEUTAN = [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]]
VISIONS = {"normal vision": None, "protanopia": PROTAN, "deuteranopia": DEUTAN}


def _linear(colour: str) -> list[float]:
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]


def _seen(rgb: list[float], matrix) -> list[float]:
    if matrix is None:
        return rgb
    return [min(1.0, max(0.0, sum(matrix[i][j] * rgb[j] for j in range(3)))) for i in range(3)]


def _lab(rgb: list[float]) -> tuple[float, float, float]:
    r, g, b = rgb
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _distance(a: str, b: str) -> tuple[float, str]:
    """The smallest distance between two colours over the three ways of seeing."""
    worst = (float("inf"), "")
    for name, matrix in VISIONS.items():
        la, lb = _lab(_seen(_linear(a), matrix)), _lab(_seen(_linear(b), matrix))
        d = sum((p - q) ** 2 for p, q in zip(la, lb, strict=True)) ** 0.5
        worst = min(worst, (d, name))
    return worst


def _theme(selector: str) -> dict[str, str]:
    """The colour tokens of the first rule in tokens.css whose selector is `selector`."""
    css = re.sub(r"/\*.*?\*/", "", TOKENS.read_text(), flags=re.DOTALL)
    for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
        if sel.strip().split("{")[-1].strip() == selector:
            return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\s*;", body))
    raise AssertionError(f"tokens.css has no rule for {selector!r}")


THEMES = {"dark": ':root,\n[data-theme="dark"]', "light": '[data-theme="light"]'}


@pytest.fixture(params=sorted(THEMES))
def palette(request) -> tuple[str, dict[str, str], dict[str, str]]:
    tokens = _theme(THEMES[request.param])
    blocks = {t: tokens[f"block-{t}"] for t in ORDER}
    states = {s: tokens[s] for s in STATES}
    return request.param, blocks, states


def test_every_block_type_and_state_has_a_colour_in_both_themes(palette):
    _, blocks, states = palette
    assert list(blocks) == ORDER and list(states) == STATES


def test_blocks_that_touch_are_far_apart(palette):
    theme, blocks, _ = palette
    close = [(a, b, round(d, 1), vision) for a, b in ADJACENT
             for d, vision in [_distance(blocks[a], blocks[b])] if d < MIN_ADJACENT]
    assert not close, f"{theme}: neighbouring block hues closer than {MIN_ADJACENT}: {close}"


def test_any_two_blocks_can_be_told_apart(palette):
    theme, blocks, _ = palette
    close = [(a, b, round(d, 1), vision) for a, b in itertools.combinations(ORDER, 2)
             for d, vision in [_distance(blocks[a], blocks[b])] if d < MIN_ANY_BLOCKS]
    assert not close, f"{theme}: block hues closer than {MIN_ANY_BLOCKS}: {close}"


def test_a_state_never_looks_like_a_block(palette):
    theme, blocks, states = palette
    close = [(s, b, round(d, 1), vision) for s in STATES for b in ORDER
             for d, vision in [_distance(states[s], blocks[b])] if d < MIN_STATE_BLOCK]
    assert not close, f"{theme}: a state hue is closer than {MIN_STATE_BLOCK} to a block hue: {close}"


def test_states_can_be_told_apart(palette):
    theme, _, states = palette
    close = [(a, b, round(d, 1), vision) for a, b in itertools.combinations(STATES, 2)
             for d, vision in [_distance(states[a], states[b])] if d < MIN_STATES]
    assert not close, f"{theme}: state hues closer than {MIN_STATES}: {close}"


def test_the_system_preference_rule_repeats_the_light_theme():
    """tokens.css states the light theme twice: for the toggle and for a
    browser that prefers light. The two copies must not drift apart."""
    css = re.sub(r"/\*.*?\*/", "", TOKENS.read_text(), flags=re.DOTALL)
    auto = next(body for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css) if ":root:not([data-theme])" in sel)
    assert dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\s*;", auto)) == _theme(THEMES["light"])
