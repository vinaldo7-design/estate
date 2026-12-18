"""DETERMINISTIC EVAL: one talk-model picker in every chat composer (decision 0229).

Static checks on views/talkpick.js and the two composers that use it (the room
pages in views/centre.js and Command in views/command.js), and checks on the
data each page draws it from: the saved pick, the default and the route note."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from estate.ops import centre
from estate.runtime import talk_models

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
VIEWS = STATIC / "views"


def _src(name: str) -> str:
    return (VIEWS / name).read_text(encoding="utf-8")


def _body(source: str, name: str) -> str:
    body = source[source.index(f"function {name}("):]
    return body[:body.index("\n}\n")]


def _css(name: str) -> str:
    return re.sub(r"/\*.*?\*/", "", _src(name), flags=re.DOTALL)


# ---- every composer renders the picker, next to Send ---------------------------

def test_the_room_composer_renders_the_picker_before_send():
    html = _body(_src("centre.js"), "ctrChatHtml")
    assert "${tpkHtml()}" in html
    # right next to Send: nothing sits between the chip and the Send button
    between = html[html.index("${tpkHtml()}") + len("${tpkHtml()}"):html.index('class="ctr-bt ctr-send"')]
    assert between.strip() == "<button type=\"submit\"", between
    assert 'class="tpk-note" role="status" hidden' in html
    assert 'data-part="model"' not in html, "the old last-reply chip is gone"
    assert "tpkWire(root, {" in _body(_src("centre.js"), "ctrBuild")


def test_the_command_composer_renders_the_picker_before_send():
    build = _body(_src("command.js"), "cmdBuild")
    form = build[build.index('<form class="cm-ask"'):build.index("</form>")]
    assert "${tpkHtml()}" in form
    assert form.index("${tpkHtml()}") < form.index('class="cm-bt cm-send"')
    assert 'class="tpk-note" role="status" hidden' in build
    assert "tpkWire(root, {" in build
    assert "cm-model" not in _src("command.js"), "the old select is gone"


def test_the_picker_loads_before_both_composers():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    pick = index.index('<script src="/static/views/talkpick.js"></script>')
    assert pick < index.index('<script src="/static/views/command.js"></script>')
    assert pick < index.index('<script src="/static/views/centre.js"></script>')
    assert '<link rel="stylesheet" href="/static/views/talkpick.css">' in index


def test_the_picker_html_is_a_chip_and_a_listbox():
    html = _body(_src("talkpick.js"), "tpkHtml")
    assert 'class="tpk-chip"' in html and 'aria-haspopup="listbox"' in html
    assert 'class="tpk-menu" role="listbox" hidden' in html
    menu = _body(_src("talkpick.js"), "tpkMenu")
    assert 'role="option"' in menu and 'data-model=""' in menu and "mine.choices" in menu


# ---- the chip shows the saved talk model, not the last reply's ------------------

def test_the_chip_reads_the_saved_pick_or_the_default():
    label = _body(_src("talkpick.js"), "tpkLabel")
    assert "mine.model" in label and "mine.default" in label
    assert "default (" in label
    assert "chat.model" not in _src("talkpick.js")


def test_the_room_paints_the_picker_from_talk_not_the_last_reply():
    paint = _body(_src("centre.js"), "ctrPaint")
    assert "tpkPaint(page.root, d.talk, d.agent)" in paint
    assert 'ctrSet(page, "model"' not in paint


def test_command_paints_the_picker_for_the_agent_the_message_goes_to():
    chip = _body(_src("command.js"), "cmdChip")
    assert "tpkPaint(CMD.root, CMD.data && CMD.data.talk, t.agent)" in chip


# ---- saving: "Saving...", a note, a revert that says why -----------------------

def test_a_pick_says_saving_at_once_then_names_the_next_model():
    js = _src("talkpick.js")
    assert '"Saving..."' in _body(js, "tpkLabel")
    save = _body(js, "tpkSave")
    assert save.index("TPK.saving = {agent, model}") < save.index("hooks.paint()") < save.index("await postJSON")
    assert 'postJSON("/api/talk-model", {agent, model})' in save
    assert "Next message goes to" in _body(js, "tpkNext")


def test_a_failed_save_reverts_and_says_why():
    save = _body(_src("talkpick.js"), "tpkSave")
    # the talk data is replaced only on a good answer, so the chip falls back
    assert "if (out && out.ok && out.talk)" in save
    assert "hooks.keep(out.talk)" in save
    assert "TPK.error = {agent, text:" in save and "out.error" in save
    assert "Not saved" in save
    note = _body(_src("talkpick.js"), "tpkNote")
    assert "TPK.error" in note


def test_send_is_disabled_while_a_save_is_in_flight():
    assert "const tpkSaving = () => !!TPK.saving;" in _src("talkpick.js")
    assert "tpkSaving()" in _body(_src("centre.js"), "ctrReady")
    assert "tpkSaving()" in _body(_src("command.js"), "cmdReady")
    # the room's Send is only aria-disabled (decision 0223), so its send refuses too
    assert "tpkSaving()" in _body(_src("centre.js"), "ctrSend")


def test_a_saved_pick_redraws_every_page_that_shows_it():
    centre_build = _body(_src("centre.js"), "ctrBuild")
    assert 'lgStale("command")' in centre_build
    assert 'lgStale("command")' in _body(_src("command.js"), "cmdBuild")


# ---- styles --------------------------------------------------------------------

def test_every_picker_class_is_styled():
    css, js = _css("talkpick.css"), _src("talkpick.js")
    for name in ("tpk", "tpk-chip", "tpk-menu", "tpk-opt", "tpk-note"):
        assert re.search(rf'class="{name}[" ]', js) or name == "tpk-note", f"{name} is not used"
        assert re.search(rf"\.{name}(?![\w-])", css), f"{name} has no style"
    assert re.search(r"\.tpk-bad(?![\w-])", css)


# ---- the data: the saved pick, the default and the route, per agent ------------

def test_talk_payload_carries_default_name_and_route(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_WORKSHOP_MODEL", "claude-opus-5-5")
    out = talk_models.payload(tmp_path)
    assert out["note"] == talk_models.NOTE
    for agent in talk_models.AGENTS:
        mine = out["agents"][agent]
        assert mine["model"] is None
        # every chip can read "default (<name>)", Alfred's too
        assert mine["default"] == "claude-opus-5-5"
        assert mine["name"]
        assert mine["route"]
    assert "builds choose their own model" in out["agents"]["fox"]["route"]
    # Alfred's note says his router can override the pick, not only the no-pick case
    alfred = out["agents"]["alfred"]["route"]
    assert "router may still pick" in alfred and "this sets" in alfred


def test_a_saved_pick_is_the_model_the_payload_names(tmp_path):
    talk_models.save(tmp_path, "fox", talk_models.CHOICES["fox"][0])
    assert talk_models.payload(tmp_path)["agents"]["fox"]["model"] == talk_models.CHOICES["fox"][0]


@pytest.mark.parametrize("room", list(centre.ROOMS))
def test_every_room_carries_the_talk_models(tmp_path, room):
    out = centre.payload(tmp_path, room)
    assert out["talk"] == talk_models.payload(tmp_path)
    assert out["agent"] in out["talk"]["agents"]


# ---- the dock's chip is the house default -------------------------------------

def test_the_dock_chip_says_it_is_the_house_default():
    dock = (STATIC / "js" / "dock.js").read_text(encoding="utf-8")
    assert '<span class="mc-cap">House default</span>' in _body(dock, "syncModelChip")
    for page in ("index.html", "embed.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert 'title="House default: the model a chat with no talk pick runs on"' in html, page
