"""The Estate page's chat sheet (decision 0161): its pure parts run in node
(skipped where node is not installed), and static checks on the file."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from estate.ops import phone

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
JS = (phone.APP / "estate_chat.js").read_text(encoding="utf-8")
COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def _run(expression: str):
    script = (f"const src = require('fs').readFileSync({json.dumps(str(phone.APP / 'estate_chat.js'))}, 'utf8');"
              f"const m = new Function(src + '; return {{phEstStatus, phEstChatLines, phEstCard}};')();"
              f"process.stdout.write(JSON.stringify({expression}));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_status_counts_what_waits():
    assert _run("m.phEstStatus({waiting: 0, approvals: []})") == "nothing waiting"
    assert _run("m.phEstStatus({waiting: 3, approvals: [{}, {}, {}]})") == "3 waiting for you"
    assert _run("m.phEstStatus({waiting: null, approvals: []})") == ""   # an unread in-tray claims nothing


@needs_node
def test_collapsed_shows_two_and_open_shows_all():
    data = "{lines: [{id: 1, text: 'a'}, {id: 2, text: 'b'}, {id: 3, text: 'c'}, {id: 4, text: 'd'}]}"
    assert [x["id"] for x in _run(f"m.phEstChatLines({data}, false)")] == [3, 4]
    assert len(_run(f"m.phEstChatLines({data}, true)")) == 4
    assert len(_run("m.phEstChatLines({lines: [{id: 1, text: 'hi'}]}, false)")) == 1
    # the preview is conversation only: a line with no words, or naming a path, is left out
    assert _run("m.phEstChatLines({lines: [{id: 1}, {id: 2, text: 'see estate/ops/phone.py'}]}, false)") == []


@needs_node
def test_a_json_summary_becomes_words_with_both_verbs():
    html = _run("""m.phEstCard({id: 7, tool: "write_file", summary: '{"path": "/a", "x": 1}'})""")
    assert "Waiting for you" in html and "{" not in html
    assert 'data-est-verb="approve"' in html and 'data-est-verb="decline"' in html
    assert "write file" in html


@needs_node
def test_card_text_is_escaped():
    html = _run("""m.phEstCard({id: 1, tool: "x", summary: "<script>alert(1)</script>"})""")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_no_colour_literal_and_only_phone_routes():
    assert not COLOUR.search(JS)
    assert "'/phone/api/estate'" in JS or '"/phone/api/estate"' in JS
    assert "phVerdict(" in JS and "phCallStart(" in JS
    assert "requestAnimationFrame" not in JS and "document.addEventListener" not in JS
    for path in re.findall(r"""["'`](/api/[^"'`]*)""", JS):
        raise AssertionError(f"posts outside /phone/api/: {path}")
