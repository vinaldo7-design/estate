"""Decision 0087: the Memory page shows where each fact in Your file came from.

The fact's line (factWhence in js/views.js, decision 0056) carries the exact
sentence, when and where it was said, whether the owner said it or it was
inferred, its known end and the versions it replaced. "His words" labels a
sentence only when the owner said it: a quote from mail, the web or an
unknown speaker is never shown as his. Every value goes through `esc`.

The rendering cases run views.js in node against a stub DOM and skip where
node is absent, like test_turn_receipt.py.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")

_STUB = r"""
const vm = require("vm"), fs = require("fs");
const ctx = {console, JSON, Math, Number, String, Date, encodeURIComponent};
ctx.window = ctx;
ctx.document = {body: {classList: {contains: () => false}}, getElementById: () => null,
                querySelectorAll: () => [], createElement: () => ({content: {querySelectorAll: () => []}})};
ctx.localStorage = {getItem: () => null, setItem(){}};
vm.createContext(ctx);
for (const f of FILES) vm.runInContext(fs.readFileSync(f, "utf8"), ctx, {filename: f});
"""


def _whence(facts: list[dict]) -> list[str]:
    files = [str(JS / n) for n in ("util.js", "ui.js", "views.js")]
    body = (f"const facts = {json.dumps(facts)};\n"
            "console.log(JSON.stringify(facts.map(f => vm.runInContext('factWhence', ctx)(f))));")
    program = f"const FILES = {json.dumps(files)};\n{_STUB}\n{body}"
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True,  # noqa: S603
                         timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _base(**extra) -> dict:
    fact = {"id": 1, "content": "The owner moved to Lyon", "source": "consolidation",
            "origin": "", "confirmed": False, "learnt": "2026-12-01 10:00:00", "episodes": [],
            "quote": "", "said_at": "", "said_where": "", "said_by": "", "ends_at": None,
            "ended": False, "history": []}
    fact.update(extra)
    return fact


@needs_node
def test_selected_fact_shows_its_sources():
    owner, mail, inferred, bare, hostile = _whence([
        _base(quote="I've moved to Lyon", said_at="2026-12-01 09:58:00", said_where="chat",
              said_by="owner", ends_at="2027-06-30", ended=False,
              history=[{"id": 7, "content": "The owner lives in Paris",
                        "valid_from": "2025-01-01 00:00:00", "valid_to": "2026-12-01 10:00:00"},
                       {"id": 3, "content": "The owner lives in Nice",
                        "valid_from": "2024-01-01 00:00:00", "valid_to": "2025-01-01 00:00:00"}]),
        _base(quote="Alex says you moved", said_at="2026-11-20 08:00:00", said_where="mail",
              said_by="", ends_at="2026-01-31", ended=True),
        _base(quote="Booked the van for Lyon", said_at="2026-11-02", said_where="web",
              said_by="inferred"),
        _base(said_where="call", said_at="2026-10-10", said_by="owner"),
        _base(quote='<script>alert("x")</script>', said_where="told", said_by="owner",
              said_at="2026-12-02", history=[{"id": 9, "content": "<b>old</b>",
                                               "valid_from": "x", "valid_to": "2026-12-02"}]),
    ])

    # Keep what is shown today.
    assert "from a conversation" in owner and "2026-12-01" in owner

    # The owner's own sentence, when and where, who, the end and what it replaced.
    assert "His words: &quot;I&#39;ve moved to Lyon&quot;" in owner
    assert "Said 2026-12-01 in chat" in owner and "He said it" in owner
    assert "Ends 2027-06-30" in owner and "Ended" not in owner
    assert ("Replaced: &quot;The owner lives in Paris&quot; (retired 2026-12-01), "
            "&quot;The owner lives in Nice&quot; (retired 2025-01-01)") in owner

    # A stranger's sentence is never labelled as his, and an unknown speaker is said so.
    assert "His words" not in mail and "He said it" not in mail
    assert "Source sentence: &quot;Alex says you moved&quot;" in mail
    assert "Said 2026-11-20 in mail" in mail and "Speaker not known" in mail
    assert "Ended 2026-01-31" in mail and "Ends " not in mail

    # Inferred: never "His words", even beside "Inferred". A third-party place reads plainly.
    assert "His words" not in inferred and "He said it" not in inferred
    assert "Inferred" in inferred
    assert "Source sentence: &quot;Booked the van for Lyon&quot;" in inferred
    assert "Said 2026-11-02 from web" in inferred
    assert "Replaced" not in inferred and "Ends" not in inferred

    # No quote: the gap is visible.
    assert "No source sentence kept" in bare and "Said 2026-10-10 on a call" in bare
    assert "No source sentence kept" not in owner

    # Every value is escaped.
    assert "<script>" not in hostile and "&lt;script&gt;" in hostile
    assert "<b>" not in hostile and "&lt;b&gt;old&lt;/b&gt;" in hostile
    assert "told directly" in hostile


def test_the_source_parts_go_through_the_escaping_helper():
    src = (JS / "views.js").read_text(encoding="utf-8")
    body = re.search(r"function factWhence\(f\)\{.*?\n\}", src, re.DOTALL)
    assert body, "factWhence is gone"
    text = body.group(0)
    for field in ("f.quote", "f.said_at", "f.said_where", "f.said_by", "f.ends_at",
                  "f.ended", "f.history"):
        assert field in text, field
    for label in ("His words", "No source sentence kept", "He said it", "Inferred",
                  '"Ends"', '"Ended"', "Replaced", "in chat", "in mail", "on a call", "told directly"):
        assert label in text, label
    assert text.rstrip("}").rstrip().endswith('return parts.map(esc).join(" · ");'), \
        "every part must leave through esc"
    assert 'said_by === "owner"' in text, "His words only for the owner's own sentence"
