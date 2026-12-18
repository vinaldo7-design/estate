"""The Estate page rebuilt on the mockup's own renderer (decision 0161, 12 Dec): holo.js is
the approved design B's drawing, the labels are plain English, the collapsed chat shows
only what was said, and the chat sheet's fixes from the owner's screenshot. Static checks
always run; the ones that run the JS need node (skipped locally, run in CI)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from estate.ops import dashboard, phone

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
APP = phone.APP
HOLO = (APP / "holo.js").read_text(encoding="utf-8")
ESTATE = (APP / "estate.js").read_text(encoding="utf-8")
CHAT = (APP / "estate_chat.js").read_text(encoding="utf-8")
CSS = (APP / "phone.css").read_text(encoding="utf-8")
HTML = (APP / "index.html").read_text(encoding="utf-8")
COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def _node(path, names: str, body: str):
    script = (f"const src = require('fs').readFileSync({json.dumps(str(path))}, 'utf8');"
              f"const m = new Function(src + '; return {{{names}}};')();"
              f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_holo_is_served_and_loads_before_estate():
    assert HTML.index("/phone/holo.js") < HTML.index("/phone/estate.js") < HTML.index("/phone/phone.js")
    assert "holo.js" in phone.FILES and dashboard.PHONE_FILES["/phone/holo.js"] == "holo.js"


def test_the_drawing_is_holo_js_not_boxes():
    assert "phHoloDraw(" in ESTATE and "function phDrawEstate(" in ESTATE
    for name in ("phHoloBase", "phHoloGrounds", "phHoloManor", "phHoloWing", "phHoloLibrary",
                 "phHoloPrecinct", "phHoloFountain", "phHoloAgents", "phHoloLabels"):
        assert f"function {name}(" in HOLO
    for piece in ("roofX(", "roofZ(", "spire(", "wallFace(", "'THE MANOR'", "'THE PRECINCT'", "perimeter wall",
                  "calendar garden", "orchard", "Greenhouse", "Watchtower", "GLYPH", "evenodd"):
        assert piece in HOLO, piece
    assert "phEstBlock" not in ESTATE and "phEstAgent(" not in ESTATE      # the boxes are gone


def test_no_colour_literal_in_holo_or_estate():
    assert not COLOUR.search(HOLO) and not COLOUR.search(ESTATE)
    assert "requestAnimationFrame" not in HOLO and "fetch(" not in HOLO


def test_the_whole_disc_fits_the_canvas():
    m = re.search(r"SC = Math\.min\(W / \(dense \? ([\d.]+) : ([\d.]+)\), H / ([\d.]+)\)", HOLO)
    assert m, "the scale is fitted to the canvas"
    ring = 7.75   # the outermost thing on the base, in world units: it must fit across the width
    assert float(m.group(2)) >= 2 * ring and float(m.group(1)) >= 2 * ring
    assert "* V.zoom" not in HOLO     # the mockup's 1.5 zoom is what cropped the disc


@needs_node
def test_a_label_is_plain_english_never_a_raw_key():
    got = _node(APP / "estate.js", "phEstGrounds", """
      const g = m.phEstGrounds({schedule: "events_soon 19:18", approvals: 1, facts: 2, failing: 1, calendar: 1,
        recipes: 1, brief: 1, tokens: 5, worktrees: {busy: 1, max: 2}});
      return Object.values(g).map(x => x.value).filter(Boolean);""")
    assert "Next event at 19:18" in got
    assert all("_" not in v for v in got), got


def test_no_underscore_label_path_in_the_source():
    assert 'g.schedule ? "next " + g.schedule' not in ESTATE and "phEstNext(g.schedule)" in ESTATE
    assert "phEstPlain(" in HOLO and "phEstPlain(" in ESTATE


@needs_node
def test_the_collapsed_preview_drops_reports_paths_and_markup():
    got = _node(APP / "estate_chat.js", "phEstChatLines", """
      const lines = [
        {id: 1, from: "you", text: "hello team"},
        {id: 2, from: "alfred", text: "Good **morning** <b>all</b>"},
        {id: 3, from: "gordon", side: true, text: "PR 159 merged"},
        {id: 4, from: "fox", text: "Changed estate/ops/static/phone/estate.js and docs/status.md"},
        {id: 5, from: "fox", text: "Done, see ~/code/estate/x"}];
      return m.phEstChatLines({lines}, false);""")
    assert [x["id"] for x in got] == [1, 2]
    assert got[1]["text"] == "Good morning all"


def test_the_preview_filter_exists_in_the_source():
    assert "l.side" in CHAT and "PH_EST_PATH.test(text)" in CHAT


def test_the_chat_sheet_is_solid_and_the_hologram_fills_the_page():
    chat = re.search(r"#ph-est-chat\{[^}]*\}", CSS).group(0)
    assert "background:var(--ph-est-ground)" in chat and "color-mix" not in chat
    assert re.search(r"\.ph-est-holo\{position:absolute;left:0;right:0;top:var\(--ph-est-head\)", CSS)
    assert re.search(r"#ph-est-status\{position:absolute", CSS)       # no dead gap under the status


def test_a_line_has_its_name_and_time_above_the_text_and_the_model_is_a_muted_chip():
    line = CHAT[CHAT.index("function phEstLine("):CHAT.index("function phEstChatDraw")]
    assert 'class="ph-est-head"' in line and line.index("ph-est-head") < line.index("ph-est-text")
    assert "</div><p" in line                                         # the text is its own block
    assert re.search(r"\.ph-est-tag\{[^}]*border", CSS) and "ph-est-head{" in CSS


def test_all_four_has_no_broken_call_button():
    assert 'id="ph-est-call" type="button" hidden' in HTML
    assert "call.hidden = !one" in CHAT and "Pick one agent to call them." in CHAT
    assert ".ph-est-open #ph-est-call:not([hidden])" in CSS


def test_the_tab_badge_is_inline_and_says_what_it_counts():
    donna = (APP / "donna.css").read_text(encoding="utf-8")
    rule = re.search(r"\.ph-seg-n\{[^}]*\}", donna).group(0)
    assert "position:absolute" not in rule
    peers = (APP / "peers.js").read_text(encoding="utf-8")
    assert "aria-label" in peers and "badgeSays" in peers and "mark.title" in peers


def test_no_phone_text_sends_him_to_the_dashboard_for_approvals():
    for path in APP.glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert "Approvals page" not in text, path.name
    assert "phEstCard" in CHAT and 'data-est-verb="approve"' in CHAT


def test_all_four_sends_to_all_and_each_agent_gets_its_own_reply_line():
    assert 'return {message: text, to: "all", model}' in CHAT
    assert "const asAgent = ev =>" in CHAT and "data.lines.push(reply)" in CHAT
    assert "more = ev.more === true" in CHAT       # a done with more: true does not end the send


def test_the_model_chip_never_offers_fable_and_the_field_is_sent():
    ids = re.findall(r'\["(claude-[a-z0-9-]+)"', CHAT[CHAT.index("PH_EST_MODELS"):])
    assert ids and not any("fable" in i for i in ids) and "fable" not in CHAT.lower()
    assert [i for i in ids] == ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
    assert "const model = phEstModelFor(to);" in CHAT and CHAT.count(", model}") == 3
    assert "localStorage.setItem(PH_EST_MODEL_STORE" in CHAT and 'id="ph-est-model"' in HTML


def test_the_server_keeps_the_pick_like_the_desktop_switcher_and_refuses_fable(monkeypatch, tmp_path):
    from estate.ops import dashboard as dash
    from estate.runtime import jobs, talk_models

    saved = []
    monkeypatch.setattr(talk_models, "save", lambda home, agent, model: saved.append((agent, model)))
    monkeypatch.setattr(dash, "chat_stream", lambda *a, **k: None)
    monkeypatch.setattr(phone, "load_settings", lambda: type("S", (), {"home": tmp_path})())
    for model in ("claude-sonnet-5-5", "", jobs.FABLE, 7):
        phone.chat({"message": "hi", "agent": "fox", "model": model}, lambda *a: None)
    assert saved == [("fox", "claude-sonnet-5-5"), ("fox", "")]
