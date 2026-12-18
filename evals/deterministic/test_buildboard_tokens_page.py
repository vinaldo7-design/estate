"""DETERMINISTIC EVAL: the stored tokens on the Builds page (decision 0151).

The Build tree shows each slice's tokens in, out and cached and its start and
end clock times; the Cost panel shows the job's own. A figure that was never
recorded reads "not recorded". The script is read as text, as
test_buildboard_page.py does, so no browser or node is needed."""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"


def _code() -> str:
    """The script without its comments."""
    js = (VIEWS / "buildboard.js").read_text(encoding="utf-8")
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", js)


def _function(name: str) -> str:
    code = _code()
    body = code[code.index(f"function {name}("):]
    return body[: body.index("\n}\n")]


def test_a_slice_shows_its_tokens_or_not_recorded():
    helper = _function("bbdTokLine")
    assert 'const none = "not recorded";' in helper
    # no tokens at all: one phrase; a missing figure: named, then the same words
    assert 'if (!t || typeof t !== "object") return [what + none];' in helper
    assert '["in", "out", "cached"]' in helper
    assert "t[k] != null ? `${bbdTok(t[k])} ${k}` : `${k} ${none}`" in helper
    tree = _function("bbdTree")
    assert 'bbdTokLine(s.tokens, "tokens ")' in tree
    assert '<span class="bb-sub">${esc(b)}</span>' in tree
    # a second line under the first, titled with the work the slice cost
    assert tree.count('<div class="bb-line"') == 2
    assert '<div class="bb-line"${used}>${tokens}</div>' in tree
    assert "esc(`in minus cached plus out: ${bbdTok(s.tokens.used)}`)" in tree
    # the clock times show only when both are there
    assert "const from = bbdClock(s.started_at), to = bbdClock(s.ended_at);" in tree
    assert "if (from && to) bits.push(`${from} to ${to}`);" in tree


def test_the_cost_panel_shows_what_the_job_store_holds():
    cost = _function("bbdCost")
    assert 'esc("In the job store: " + bbdTokLine(cost.stored, "").join(", "))' in cost
    assert "usd + stored + partial" in cost
    # the wording lives in the helper alone
    assert _code().count("not recorded") == 1


def test_the_stylesheet_gained_no_colour_literal():
    css = (VIEWS / "buildboard.css").read_text(encoding="utf-8")
    assert not re.search(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b", css)
    assert not re.search(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(", css)
    rule = re.search(r"\.bb-stored\{([^}]*)\}", css)
    assert rule and "color" not in rule.group(1) and "font-size" not in rule.group(1)
