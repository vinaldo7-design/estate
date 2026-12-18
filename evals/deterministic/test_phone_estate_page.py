"""The Estate tab on the phone (decision 0161): static checks on the app's files.
Offline, no server, 0/1.

1. the tabs run Estate, Alfred, Fox, Donna, Gordon, and only Estate is pressed
2. phone.js starts on the estate face
3. estate.js and estate_chat.js load before phone.js and are served
4. /phone/api/estate is routed in dashboard.py
5. phone.css keeps colour literals in :root; the one loop is not doubled
"""
from __future__ import annotations

import re
from pathlib import Path

from estate.ops import dashboard, phone
from evals.deterministic.test_phone_round3 import COLOUR, _rules

HTML = (phone.APP / "index.html").read_text(encoding="utf-8")
JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
DASH = Path(dashboard.__file__).read_text(encoding="utf-8")

TABS = re.compile(r"<button\b[^>]*\bdata-face=\"(\w+)\"[^>]*>(.*?)</button>", re.DOTALL)


def test_tabs_run_estate_first_with_their_labels():
    tabs = [(m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()) for m in TABS.finditer(HTML)]
    assert tabs == [("estate", "Estate"), ("alfred", "Alfred"), ("fox", "Fox"),
                    ("donna", "Donna"), ("gordon", "Gordon")]


def test_only_estate_is_pressed():
    pressed = {m.group(1) for m in re.finditer(
        r"<button\b(?=[^>]*aria-pressed=\"true\")[^>]*\bdata-face=\"(\w+)\"", HTML)}
    pressed |= {m.group(1) for m in re.finditer(
        r"<button\b(?=[^>]*\bdata-face=\"(\w+)\")[^>]*aria-pressed=\"true\"", HTML)}
    assert pressed == {"estate"}


def test_phone_js_starts_on_estate():
    assert re.search(r"face:\s*\"estate\"", JS)


def test_estate_scripts_load_before_phone_js():
    order = re.findall(r"<script[^>]*\bsrc=\"([^\"]+)\"", HTML)
    names = [s.rsplit("/", 1)[-1].split("?")[0] for s in order]
    for name in ("estate.js", "estate_chat.js"):
        assert name in names, name
        assert names.index(name) < names.index("phone.js"), name


def test_both_files_are_served():
    for name in ("estate.js", "estate_chat.js"):
        assert name in phone.FILES
        assert dashboard.PHONE_FILES[f"/phone/{name}"] == name


def test_estate_api_is_routed():
    assert '"/phone/api/estate"' in DASH or "'/phone/api/estate'" in DASH


def test_no_colour_literal_outside_root():
    blocks = [sel for sel, body in _rules(CSS) if COLOUR.search(body)]
    assert blocks == [":root"], blocks


def test_one_frame_loop():
    assert JS.count("requestAnimationFrame(phFrame)") == 2
