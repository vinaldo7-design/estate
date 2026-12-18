"""DETERMINISTIC EVAL: the chat asks again for a reply its stream stopped passing on.

2026-12-08: in Safari, a turn's stream stopped reaching the page after the
reply's first words. The turn finished on the server, but the card said
"writing" until the page was reloaded. Now every message carries a key, and
when the stream says nothing for RESUME_QUIET_MS, or ends without a `done`,
sendChat posts the same key with resume: true. The server runs nothing for
that (test_gateway_door.py pins it) and sends the turn's `done`.

There is no JS test runner here (static/README.md), so these are text checks
on render.js, as in test_static_composer.py.
"""

from __future__ import annotations

import re
from pathlib import Path

RENDER_JS = (Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "js"
             / "render.js").read_text()
_FROM = RENDER_JS[RENDER_JS.index("async function sendChat("):]
SEND = _FROM[:_FROM.index("\n}\n")]


def test_every_message_carries_a_key():
    assert "idempotency_key: chatKey()" in SEND


def test_a_quiet_stream_asks_again_with_the_same_key_and_resume():
    assert re.search(r"JSON\.stringify\(\{\.\.\.body, resume:true\}\)", SEND)
    assert "now - (pending.lastEvent || pending.started) > RESUME_QUIET_MS" in SEND
    # and once per quiet spell, not every second (a test copy asked every second)
    assert "&& now - asked > RESUME_QUIET_MS) resume();" in SEND
    assert re.search(r"const RESUME_QUIET_MS = \d{4,5};", RENDER_JS)


def test_a_stream_that_ends_without_done_asks_again_before_giving_up():
    assert "await readEvents(res, apply, primary.signal);\n    if (pending.pending){ await resume();" in SEND


def test_a_resumed_error_never_replaces_a_turn_still_streaming():
    # the server gives up waiting after 15 minutes; a long workshop turn's own
    # stream must still be the one that ends it
    assert "if (ev.error) { lost = ev; return; }" in SEND
    assert "if (pending.pending && lost) apply(lost);" in SEND


def test_the_first_done_wins_and_a_late_one_is_ignored():
    assert "if (!pending.pending) return;" in SEND
    assert "primary.abort();" in SEND and "resumeCtl.abort();" in SEND
    # the aborted stream must not turn a finished card into an error
    assert 'catch(e){ if (pending.pending) Object.assign(pending, {pending:false, reply:"Error: "+e}); }' in SEND


def test_ending_a_read_cancels_its_reader_so_a_silent_stream_lets_go():
    # aborting the fetch alone left a test page's silent stream waiting, and
    # the Send button stayed a Stop button
    assert 'signal.addEventListener("abort", () => reader.cancel()' in RENDER_JS
