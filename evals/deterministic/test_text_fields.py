"""Mr Nair, 2026-12-10: one look for every text field. Fox's composer is the
chat dock's (one line that grows, Send beside it, Enter sends), and a base
rule styles every text input and textarea the way the composer is styled."""
from __future__ import annotations

from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def test_foxs_composer_is_the_docks():
    js = (STATIC / "views" / "fox.js").read_text()
    css = (STATIC / "views" / "fox.css").read_text()
    assert 'id="fx-msg" rows="1"' in js and "autogrow(this)" in js and "event.key==='Enter'" in js
    assert 'uiButton("Send",' in js
    assert ".fx-compose{display:flex;align-items:flex-end" in css and "resize:none" in css


def test_every_text_field_shares_one_base_style():
    css = (STATIC / "style.css").read_text()
    base = css[css.index(":where(input:not("):css.index("::placeholder")]
    for token in ("var(--input)", "var(--face-sans)", "var(--text-sm)", "background:transparent",
                  "border-color:var(--accent)"):
        assert token in base
