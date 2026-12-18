"""DETERMINISTIC EVAL: the Command page's group chat and composer (decision 0158).

Static checks on views/command.js and views/command.css: a switcher for the four
agents whose pick is the agent sent, the shared talk-model picker by Send
(views/talkpick.js, decision 0229), side lines folded to one line, and the
"only to me" filter."""

from __future__ import annotations

import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"


def _js() -> str:
    return (VIEWS / "command.js").read_text(encoding="utf-8")


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", (VIEWS / "command.css").read_text(encoding="utf-8"), flags=re.DOTALL)


def _body(name: str) -> str:
    js = _js()
    body = js[js.index(f"function {name}("):]
    return body[:body.index("\n}\n")]


def test_the_four_agents_have_names():
    js = _js()
    names = re.search(r"const CMD_NAMES = \{([^}]*)\};", js).group(1)
    for pair in ('alfred: "Alfred"', 'fox: "Fox"', 'oracle: "Donna"', 'gordon: "Gordon"'):
        assert pair in names, pair
    assert 'const CMD_AGENTS = ["alfred", "fox", "oracle", "gordon"];' in js


def test_the_switchers_pick_is_the_agent_sent():
    build = _body("cmdBuild")
    assert "CMD_AGENTS.map(" in build
    assert 'class="cm-pick" data-agent="${a}" aria-pressed="false" onclick="cmdChoose(\'${a}\')"' in build
    assert "CMD.pick = agent;" in _body("cmdChoose")
    assert "return {agent: CMD.pick" in _body("cmdTarget")
    send = _body("cmdSend")
    assert "const to = cmdTarget(text, ch.routing).agent;" in send and "chatAgentNext = to;" in send
    chip = _body("cmdChip")
    assert 'setAttribute("aria-pressed", String(b.dataset.agent === t.agent))' in chip
    assert "tpkPaint(CMD.root, CMD.data && CMD.data.talk, t.agent)" in chip


def test_a_typed_name_still_wins():
    assert "if (CMD.pick && !guess.named)" in _body("cmdTarget")


def test_the_flip_cycles_all_four():
    assert "cmdChoose(CMD_AGENTS[(CMD_AGENTS.indexOf(now) + 1) % CMD_AGENTS.length]);" in _body("cmdFlip")


def test_the_model_picker_is_the_shared_one():
    build = _body("cmdBuild")
    assert "${tpkHtml()}" in build and "tpkWire(root," in build
    js = _js()
    assert "CMD_MODEL_NAMES" not in js and "function cmdModels(" not in js
    assert "tpkSaving()" in _body("cmdReady"), "Send waits while a pick saves"


def test_side_lines_fold_to_one_line():
    assert "if (l.side) return cmdSide(l, waiting);" in _body("cmdLine")
    side = _body("cmdSide")
    assert '<details class="cm-side"' in side and '<summary class="cm-side-line">${cmdRoute(l)}' in side
    assert "<details open" not in side
    route = _body("cmdRoute")
    assert "cmdName(l.from)" in route and "cmdName(l.to)" in route
    assert re.search(r"\.cm-side-line\{[^}]*white-space:nowrap", _css())
    assert re.search(r"\.cm-side-text\{[^}]*text-overflow:ellipsis", _css())
    # a poll that redraws the log keeps what he opened
    assert "el.open = CMD.open.has(el.dataset.key)" in _body("cmdPaint")


def test_only_to_me_keeps_lines_from_or_to_him():
    assert 'cmdOnlyMe ? all.filter(l => l.from === "you" || l.to === "you") : all' in _body("cmdLog")
    assert 'onchange="cmdOnly(this.checked)"' in _body("cmdBuild")
    assert "only to me" in _body("cmdBuild")
    body = _body("cmdOnly")
    assert "cmdOnlyMe = !!on;" in body and "cmdPaint(CMD.data)" in body


def test_the_new_classes_are_styled_and_wrap():
    css, js = _css(), _js()
    for name in ("cm-talk", "cm-switch", "cm-pick",
                 "cm-side", "cm-side-line", "cm-side-text", "cm-only", "cm-only-box"):
        assert re.search(rf'class="{name}[" ]', js), f"{name} is not used"
        assert re.search(rf"\.{name}(?![\w-])", css), f"{name} has no style"
    for name in ("cm-talk", "cm-switch"):
        assert re.search(rf"\.{name}\{{[^}}]*flex-wrap:wrap", css), f"{name} must wrap"
