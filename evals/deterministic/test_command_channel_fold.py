"""The Command channel draws an agent's reply from its markdown and folds a
long one (a build report) to its first line; your own words stay plain, and a long brief of yours folds too."""

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"


def test_an_agents_long_report_folds_and_is_drawn_from_markdown():
    js = (VIEWS / "command.js").read_text(encoding="utf-8")
    assert "${cmdText(l.text, you)}" in js, "every line goes through cmdText"
    body = js[js.index("function cmdText("):]
    body = body[:body.index("\n}\n")]
    assert 'if (you && said.length <= CMD_FOLD) return `<p class="cm-text">${esc(said)}</p>`;' in body, \
        "yours stays plain and escaped"
    assert body.count("renderMarkdown(said)") == 2, "an agent's reply is drawn from its markdown"
    assert '<details class="cm-fold">' in body and "CMD_FOLD" in body
    assert re.search(r"const CMD_FOLD = \d+;", js)
    css = (VIEWS / "command.css").read_text(encoding="utf-8")
    assert ".cm-md{white-space:normal}" in css and ".cm-fold summary" in css


def test_the_estate_has_no_left_rail():
    """Mr Nair, 2026-12-11: the left column goes; the top bar's tabs are the navigation."""
    css = (VIEWS.parent / "design" / "estate.css").read_text(encoding="utf-8")
    assert "body[data-tab] > .rail{display:none}" in css
