"""DETERMINISTIC EVAL: his first words after a reply are heard (decision 0066).

On 2026-12-09 the owner said Alfred missed his first sentence each time he
spoke. After every reply the phone ignored the mic for 700 ms, then (in
Speaker) reopened it, which takes iOS a moment more, while the screen
already said "Listening". Words in that gap were dropped.
"""

from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "phone"
      / "phone.js").read_text(encoding="utf-8")


def _body(name: str) -> str:
    start = JS.index(f"function {name}(")
    return JS[start:JS.index("\n}\n", start)]


def test_a_released_mic_reopens_at_once_and_handset_waits_less():
    drain = _body("phDrain")
    assert "const wait = PHC.released ? 0 : PHC.handset ? PH_HANDSET_TAIL_MS : PH_TAIL_MS;" in drain
    assert "PHC.tailUntil = tail ? Date.now() + wait : 0;" in drain
    assert re.search(r"const PH_HANDSET_TAIL_MS = 250;", JS)


def test_it_never_says_listening_before_the_mic_is_live():
    core = _body("phCoreState")
    assert '(PHC.released || PHC.reopening || Date.now() < PHC.tailUntil) ? "One moment"' in core
    assert core.index('"Hearing you"') < core.index('"One moment"')
    reopen = _body("phReopen")
    assert reopen.index("released: false") < reopen.index("phCoreState();")
    assert "setTimeout(phCoreState, wait)" in _body("phDrain")


def test_half_a_second_before_the_voice_is_kept():
    assert re.search(r"const PH_PRE = 6;", JS)
    assert "if (PHC.pre.length > PH_PRE) PHC.pre.shift();" in _body("phChunk")
