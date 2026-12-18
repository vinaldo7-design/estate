"""Fox's voice and his page (decision 0074). Offline and 0/1.

The speech server, afconvert and Parakeet are replaced by fakes, so these pin
the rules: the owner's marker or nothing, two variants with transcripts, a
blind A/B on the steady path with its key kept apart, the pick, and one voice
named per request.
"""
from __future__ import annotations

import array
import io
import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.runtime import fox_voice

REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "estate" / "ops" / "static"


def _wav(samples, rate=fox_voice.RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", samples).tobytes())
    return buf.getvalue()


def _clip(rate=fox_voice.RATE) -> list[int]:
    """Speech, a pause at 50 to 56 percent, speech."""
    n = rate * 2
    return [0 if int(n * 0.50) <= i < int(n * 0.56) else (8000 if i % 2 else -8000) for i in range(n)]


def _home(tmp_path, marker=True) -> Path:
    home = tmp_path / "home"
    vf = fox_voice.folder(home)
    vf.mkdir(parents=True)
    (vf / fox_voice.CLIP).write_bytes(b"ID3 not really an mp3")
    if marker:
        (vf / fox_voice.MARKER).write_text("Recorded by the owner, his own impression.\n")
    return home


def _afconvert(argv, **kw):
    assert argv[0] == "afconvert" and f"LEI16@{fox_voice.RATE}" in argv
    Path(argv[-1]).write_bytes(_wav(_clip()))


def _transcribe(wav: bytes) -> str:
    with wave.open(io.BytesIO(wav), "rb") as w:
        return "the first half" if w.getnframes() < fox_voice.RATE * 1.5 else "the first half and the rest"


# ---- 1. the marker ------------------------------------------------------------------

def test_a_clip_without_the_owners_marker_is_refused_everywhere(tmp_path):
    home = _home(tmp_path, marker=False)
    vf = fox_voice.folder(home)
    with pytest.raises(fox_voice.Refused, match="RECORDED_BY_OWNER.txt"):
        fox_voice.make_variants(home, _transcribe, run=_afconvert)
    (vf / "ref.wav").write_bytes(_wav([0] * 10))
    (vf / "ref.txt").write_text("words")
    with pytest.raises(fox_voice.Refused, match="recorded himself"):
        fox_voice.env_for("fox", home, {})
    with pytest.raises(fox_voice.Refused):
        fox_voice.say("Hello.", vf / "ref.wav", {}, speak=lambda line, env: _wav([0]))
    # an actor's clip in another folder, the marker beside the owner's only
    other = tmp_path / "actor"
    other.mkdir()
    (other / "fox.wav").write_bytes(_wav([0]))
    (other / "fox.txt").write_text("a line from a film")
    with pytest.raises(fox_voice.Refused):
        fox_voice.reference_env(other / "fox.wav", {})


def test_no_code_writes_the_marker():
    for path in (REPO / "estate").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"MARKER\)?\s*\.\s*(write_text|write_bytes|touch)", text), path


# ---- 2. the two variants --------------------------------------------------------------

def test_the_half_is_cut_at_the_pause_so_no_word_is_split():
    samples = _clip()
    cut = fox_voice.quiet_cut(samples, fox_voice.RATE)
    assert int(len(samples) * 0.50) <= cut < int(len(samples) * 0.56)


def test_two_variants_each_with_its_own_transcript(tmp_path):
    home = _home(tmp_path)
    words = fox_voice.make_variants(home, _transcribe, run=_afconvert)
    vf = fox_voice.folder(home)
    assert words == {"half": "the first half", "whole": "the first half and the rest"}
    assert (vf / "ref-half.txt").read_text() == "the first half\n"
    assert (vf / "ref-whole.txt").read_text() == "the first half and the rest\n"
    with wave.open(str(vf / "ref-half.wav")) as h, wave.open(str(vf / "ref-whole.wav")) as w:
        assert 0.45 < h.getnframes() / w.getnframes() < 0.6


def test_a_variant_parakeet_cannot_hear_is_refused(tmp_path):
    with pytest.raises(fox_voice.Refused, match="no words"):
        fox_voice.make_variants(_home(tmp_path), lambda wav: "", run=_afconvert)


# ---- 3. the blind A/B -------------------------------------------------------------------

def test_the_steady_path_is_the_first_sentence_alone_then_pairs():
    assert fox_voice.steady_lines("One. Two? Three! Four. Five") == ["One.", "Two? Three!", "Four. Five"]
    assert fox_voice.steady_lines(fox_voice.AB_LINE)[0] == "Mr Nair, the build is green."


class _Rng:
    def shuffle(self, items):
        items.reverse()


def test_the_ab_is_blind_steady_and_its_key_is_kept_apart(tmp_path):
    home = _home(tmp_path)
    fox_voice.make_variants(home, _transcribe, run=_afconvert)
    asked = []

    def speak(line, env):
        asked.append((line, Path(env["ESTATE_VOICE_REF"]).name, env["ESTATE_VOICE_REF_TEXT"],
                      env["ESTATE_TTS_TEMPERATURE"]))
        return _wav([100] * 50)

    made = fox_voice.make_ab(home, {"ESTATE_TTS": "mlx"}, speak=speak, rng=_Rng())
    ab = fox_voice.ab_folder(home)
    assert sorted(Path(p).name for p in made) == ["A.wav", "B.wav"]
    assert sorted(p.name for p in ab.iterdir()) == ["A.wav", "B.wav", "line.txt"]   # no key in it
    key = json.loads(fox_voice.key_file(home).read_text())
    assert key["A"] == "whole" and key["B"] == "half" and key["line"] == fox_voice.AB_LINE
    assert fox_voice.key_file(home).parent != ab
    lines = fox_voice.steady_lines(fox_voice.AB_LINE)
    assert [a[0] for a in asked] == lines + lines              # the same reply, twice
    assert {a[1] for a in asked[:len(lines)]} == {"ref-whole.wav"}
    assert {a[1] for a in asked[len(lines):]} == {"ref-half.wav"}
    assert {a[2] for a in asked[len(lines):]} == {"the first half"}
    assert {a[3] for a in asked} == {"0.15"}
    with wave.open(str(ab / "A.wav")) as w:
        assert w.getnframes() == 50 * len(lines)               # every chunk, joined
    # the page sees whether the A/B exists, never which letter is which
    status = fox_voice.status(home)
    assert status["ab"] is True and status["chosen"] is None
    assert "whole" not in json.dumps({k: v for k, v in status.items() if k != "variants"})


def test_the_pick_becomes_his_voice(tmp_path):
    home = _home(tmp_path)
    fox_voice.make_variants(home, _transcribe, run=_afconvert)
    fox_voice.make_ab(home, {}, speak=lambda line, env: _wav([1]), rng=_Rng())
    with pytest.raises(fox_voice.Refused):
        fox_voice.pick(home, "C")
    assert fox_voice.pick(home, "B") == "half"
    vf = fox_voice.folder(home)
    assert (vf / "ref.wav").read_bytes() == (vf / "ref-half.wav").read_bytes()
    env = fox_voice.env_for("fox", home, {"ESTATE_VOICE_REF": "/alfred.wav", "X": "1"})
    assert env["ESTATE_VOICE_REF"] == str(vf / "ref.wav") and env["ESTATE_VOICE_REF_TEXT"] == "the first half"
    assert env["X"] == "1"
    assert fox_voice.status(home)["chosen"]["variant"] == "half" and fox_voice.status(home)["ready"]


# ---- 4. each request names its voice --------------------------------------------------------

def test_voice_per_profile(tmp_path, monkeypatch):
    from estate.gateway import voice
    from estate.ops import dashboard, phone

    home = _home(tmp_path)
    monkeypatch.setenv("ESTATE_TTS", "mlx")
    monkeypatch.setenv("ESTATE_VOICE_REF", "/alfreds/own.wav")
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    used = []
    monkeypatch.setattr(voice, "cloned_speech", lambda line, env: used.append(env["ESTATE_VOICE_REF"]) or b"RIFF")

    assert dashboard.speak_reply("Very good, sir.")[0] == 200
    assert dashboard.speak_reply("Very good, sir.", "alfred")[0] == 200
    status, body, _ = dashboard.speak_reply("Right.", "fox")
    assert status == 409 and "no voice yet" in body["error"]          # nothing picked: text only
    assert dashboard.speak_reply("Right.", "stranger")[0] == 409

    fox_voice.make_variants(home, _transcribe, run=_afconvert)
    fox_voice.make_ab(home, {}, speak=lambda line, env: _wav([1]), rng=_Rng())
    fox_voice.pick(home, "A")
    assert dashboard.speak_reply("Right.", "fox")[0] == 200
    assert phone.speak({"text": "Right.", "voice": "fox"})[0] == 200
    assert phone.speak({"text": "Very good."})[0] == 200
    fox_ref = str(fox_voice.folder(home) / "ref.wav")
    assert used == ["/alfreds/own.wav", "/alfreds/own.wav", fox_ref, fox_ref, "/alfreds/own.wav"]

    (fox_voice.folder(home) / fox_voice.MARKER).unlink()                # the marker removed
    assert dashboard.speak_reply("Right.", "fox")[0] == 409


def test_the_voice_buttons_answer_refusals_as_text(tmp_path, monkeypatch):
    from estate.ops import dashboard

    home = _home(tmp_path, marker=False)
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    out = dashboard.fox_voice_action({"do": "variants"})
    assert out["ok"] is False and "RECORDED_BY_OWNER" in out["error"]
    assert dashboard.fox_voice_action({"do": "pick", "pick": "A"})["ok"] is False
    assert dashboard.fox_voice_action({"do": "dance"})["ok"] is False
    assert dashboard.fox_ab_audio("A") is None and dashboard.fox_ab_audio("../x") is None


# ---- 5. his page --------------------------------------------------------------------------------

def test_his_page_data_is_his_chats_only(tmp_path, monkeypatch):
    from estate.ops import dashboard
    from evals.helpers import make_alfred

    home = tmp_path / "home"
    home.mkdir()
    app = make_alfred(home, client=SimpleNamespace())
    app.memory.log_chat("ALFRED-ONLY", "ALFRED-ONLY reply", source="dashboard")
    app.memory.log_chat("Is the lint clean?", "It is.", source="fox")
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    d = dashboard.fox_data()
    assert [(r["role"], r["text"]) for r in d["history"]] == [("user", "Is the lint clean?"),
                                                              ("assistant", "It is.")]
    assert "ALFRED-ONLY" not in json.dumps(d)
    assert d["voice"]["marker"] is False and d["agent"] == "fox"


def test_the_page_renders_on_the_dashboard_and_the_phone():
    page = (STATIC / "views" / "fox.js").read_text()
    index = (STATIC / "index.html").read_text()
    assert "VIEWS.fox = lgView(" in page
    assert '<a href="#fox" data-v="fox"' in index
    assert index.index("/static/views/fox.js") > index.index("/static/js/ui.js")
    assert "/static/views/fox.css" in index
    for part in ('lgFetch("fox", "/api/fox"', 'startCall("fox")', 'chatAgentNext = "fox"',
                 "/api/fox/voice/a", "/api/fox/voice/b", "Keep A", "Keep B"):
        assert part in page, part
    css = (STATIC / "views" / "fox.css").read_text()
    assert "var(--fox-plate)" in css and not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", css)
    tokens = (STATIC / "design" / "tokens.css").read_text()
    plate = re.search(r"--fox-plate:([^;]*);", tokens).group(1)
    # blueprint blue, white and black (decision 0077), from the palette's tokens
    assert "var(--accent)" in plate and "var(--surface-bg)" in plate and "var(--bad)" not in plate
    phone_html = (STATIC / "phone" / "index.html").read_text()
    # decision 0083: on the phone he is a face of the one page, not a tab
    assert 'data-face="fox"' in phone_html and 'id="ph-fox-log"' in phone_html
    assert "--ph-acc:var(--ph-f-acc)" in (STATIC / "phone" / "phone.css").read_text()


def _body(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    return src[start:src.index("\n}\n", start)]


def test_the_call_picker_and_the_transfer_on_both_screens():
    phone_html = (STATIC / "phone" / "index.html").read_text()
    js = (STATIC / "phone" / "phone.js").read_text()
    # decision 0083: one call bar on the home page, and one on Donna's and
    # Gordon's page; the call is with whoever's face the page wears
    assert phone_html.count('data-act="call"') == 2 and 'data-face="alfred"' in phone_html
    assert 'else if (act === "call") phCallStart(PH.face);' in js
    assert 'PHC.agent = PH_FACES[agent] ? agent : "alfred";' in _body(js, "phCallStart")
    send = _body(js, "phCallSend")
    assert '{message: text, channel: "voice", agent: phCallVoice()}' in send
    assert "ev.transfer){ phTransfer(ev);" in send
    transfer = _body(js, "phTransfer")
    assert "PHC.agent = ev.transfer" in transfer and "phSpeak(ev.greeting" in transfer
    assert "agent: phCallVoice()" in _body(js, "phGreeting")
    assert 'phApi("/phone/api/voice/speak", {text: line.text, voice: phCallVoice(), ...phTiming()})' in js

    call = (STATIC / "js" / "call.js").read_text()
    render = (STATIC / "js" / "render.js").read_text()
    main = (STATIC / "js" / "main.js").read_text()
    assert 'callAgent = CALL_AGENTS.includes(agent) ? agent : "alfred";' in _body(call, "startCall")
    assert 'CALL_AGENTS = ["alfred", "fox", "oracle", "gordon"]' in call   # decision 0206: Donna and Gordon too
    assert "if (ev.kind === \"done\" && ev.transfer){ callTransfer(ev); return; }" in call
    assert "callAgent = ev.transfer" in _body(call, "callTransfer")
    assert "const agent = onCall ? callAgent : chatAgentNext;" in render
    assert "JSON.stringify({text, voice})" in _body(main, "voiceAudio")
