"""DETERMINISTIC EVAL: the phone door (decision 0009).

Every /phone/api/ route refuses without a key, accepts with one and refuses
after revoke; a phone key reaches no other route of the dashboard; only the
key's hash is stored; the app's manifest parses and the app asks nothing of
any other server. A real ThreadingHTTPServer on 127.0.0.1, no model.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from estate.ops import dashboard, phone
from evals.helpers import css_rules as _rules
from evals.helpers import serve

APP = Path(phone.__file__).parent / "static" / "phone"
# Decision 0028: the call's wrappers. Each calls the dashboard's own code.
CALL_ROUTES = [("POST", "/phone/api/voice"), ("POST", "/phone/api/voice/stream"), ("POST", "/phone/api/voice/speak"),
               ("POST", "/phone/api/call/narrate"), ("POST", "/phone/api/call/greeting"),
               ("POST", "/phone/api/call/verdict")]
PHONE_ROUTES = [("GET", "/phone/api/approvals"), ("GET", "/phone/api/history"),
                ("GET", "/phone/api/home"),   # decision 0083: the home screen's data
                ("GET", "/phone/api/estate"),   # decision 0161: the Estate page's data

                ("POST", "/phone/api/chat"), ("POST", "/phone/api/approvals/1/approve"),
                ("POST", "/phone/api/approvals/1/decline"), *CALL_ROUTES]
FONTS = ["barlow-condensed-600.woff2", "barlow-condensed-700.woff2", "ibm-plex-mono-400.woff2",
         "ibm-plex-mono-500.woff2", "ibm-plex-sans.woff2"]


@pytest.fixture
def door(tmp_path, monkeypatch):
    """A running dashboard server on a fresh home, with the turn and the
    verdict faked so no agent is built."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ESTATE_HOME", str(home))
    calls: list = []

    def fake_stream(message, emit, source="dashboard", key="", handle="", spoken=False):
        calls.append(("chat", message, source))
        if spoken:
            calls.append(("spoken", message))
        emit("text", {"delta": "Very good."})
        emit("done", {"reply": "Very good.", "tools": [], "iterations": 1})

    def fake_verdict(request_id, verb, payload):
        calls.append(("verdict", request_id, verb, payload))
        return {"ok": True, "request": {"id": request_id}}

    def fake_transcribe(raw):
        calls.append(("voice", raw))
        return {"text": "yes please"}

    def fake_speak(text):
        calls.append(("speak", text))
        return 200, b"RIFF-fake", "audio/wav"

    def fake_stream_piece(payload, door="dashboard"):
        calls.append(("stream", door))
        return {"text": "yes please", "decision": "end", "score": 0.9}

    monkeypatch.setattr(dashboard, "chat_stream", fake_stream)
    monkeypatch.setattr(dashboard, "approval_verdict", fake_verdict)
    monkeypatch.setattr(dashboard, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(dashboard, "speak_reply", fake_speak)
    monkeypatch.setattr(dashboard, "voice_stream", fake_stream_piece)
    httpd = serve(dashboard.Handler)
    try:
        yield {"home": home, "base": f"http://127.0.0.1:{httpd.server_address[1]}", "calls": calls}
    finally:
        httpd.shutdown()
        httpd.server_close()


def call(base: str, method: str, path: str, key: str | None = None, body: dict | None = None,
         ctype: str = "application/json") -> tuple[int, bytes, str]:
    headers = {"Content-Type": ctype} if method == "POST" else {}
    if key is not None:
        headers[phone.HEADER] = key
    data = json.dumps(body or {}).encode() if method == "POST" else None
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as reply:
            return reply.status, reply.read(), reply.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "")


# ---- keys -------------------------------------------------------------------

def test_only_the_hash_is_stored(tmp_path):
    key = phone.add(tmp_path, "pixel")
    stored = (tmp_path / "phones.json").read_text(encoding="utf-8")
    assert key not in stored
    assert hashlib.sha256(key.encode()).hexdigest() in stored
    assert len(key) >= 40
    assert phone.check(tmp_path, key) == "pixel"
    assert phone.check(tmp_path, key + "x") is None and phone.check(tmp_path, "") is None


def test_a_name_in_use_is_refused_until_revoked(tmp_path):
    first = phone.add(tmp_path, "pixel")
    with pytest.raises(ValueError):
        phone.add(tmp_path, "pixel")
    with pytest.raises(ValueError):
        phone.add(tmp_path, "../evil")
    assert phone.revoke(tmp_path, "pixel") is True
    assert phone.check(tmp_path, first) is None
    assert phone.revoke(tmp_path, "pixel") is False
    second = phone.add(tmp_path, "pixel")
    assert phone.check(tmp_path, second) == "pixel" and phone.check(tmp_path, first) is None


def test_every_stored_hash_is_compared_in_constant_time(tmp_path, monkeypatch):
    keys = [phone.add(tmp_path, f"p{i}") for i in range(3)]
    seen = []
    real = phone.hmac.compare_digest
    monkeypatch.setattr(phone.hmac, "compare_digest", lambda a, b: seen.append(1) or real(a, b))
    assert phone.check(tmp_path, keys[0]) == "p0"
    assert len(seen) == 3   # no early exit on the first match


def test_the_cli_adds_lists_and_revokes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    assert phone.cli_main(["add", "pixel"]) == 0
    printed = capsys.readouterr().out
    key = re.search(r"^\s{2}(\S{40,})$", printed, re.MULTILINE).group(1)
    assert phone.check(tmp_path / "home", key) == "pixel"
    assert phone.cli_main(["list"]) == 0
    assert "pixel" in capsys.readouterr().out
    assert phone.cli_main(["revoke", "pixel"]) == 0
    assert phone.check(tmp_path / "home", key) is None
    assert phone.cli_main(["nonsense"]) == 1


# ---- routes -----------------------------------------------------------------

@pytest.mark.parametrize(("method", "path"), PHONE_ROUTES)
def test_every_phone_route_needs_a_live_key(door, method, path):
    base, home = door["base"], door["home"]
    assert call(base, method, path)[0] == 401
    assert call(base, method, path, key="not-a-key")[0] == 401
    key = phone.add(home, "pixel")
    status, body, _ = call(base, method, path, key=key, body={"message": "hello"})
    assert status == 200, body
    phone.revoke(home, "pixel")
    assert call(base, method, path, key=key, body={"message": "hello"})[0] == 401


def test_an_unknown_phone_api_path_still_needs_the_key(door):
    assert call(door["base"], "GET", "/phone/api/data")[0] == 401
    key = phone.add(door["home"], "pixel")
    assert call(door["base"], "GET", "/phone/api/data", key=key)[0] == 404


def _dashboard_paths() -> list[str]:
    source = Path(dashboard.__file__).read_text(encoding="utf-8")
    found = sorted(set(re.findall(r'"(/(?:api|v1|embed)/[A-Za-z0-9/_.-]*)', source)))
    return [*found, "/", "/static/index.html", "/static/js/main.js"]


def test_a_phone_key_reaches_no_dashboard_route(door):
    key = phone.add(door["home"], "pixel")
    paths = _dashboard_paths()
    assert "/api/data" in paths and "/api/chat/stream" in paths and "/api/approvals" in paths
    for path in paths:
        for method in ("GET", "POST"):
            status, body, _ = call(door["base"], method, path, key=key, body={"message": "hi"})
            assert status == 403, (method, path, body[:200])
    # a wrong key is refused just the same: the header alone closes the door
    assert call(door["base"], "GET", "/api/data", key="wrong")[0] == 403
    assert not [c for c in door["calls"] if c[0] == "chat"]


def test_chat_streams_and_is_tagged_phone(door):
    key = phone.add(door["home"], "pixel")
    status, body, ctype = call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "tea"})
    events = [json.loads(line[6:]) for line in body.decode().split("\n\n") if line.startswith("data: ")]
    assert status == 200 and ctype == "text/event-stream"
    assert events[-1] == {"event": "turn.end", "kind": "done", "reply": "Very good.", "tools": [],
                          "iterations": 1}
    assert door["calls"] == [("chat", "tea", "phone")]   # no channel: not spoken


def test_a_call_turn_is_spoken_and_still_phone(door):
    """Decision 0032: channel "voice" asks for a spoken reply; the source stays
    "phone", never the Mac's voice trust (decision 0028)."""
    key = phone.add(door["home"], "pixel")
    call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "tea", "channel": "voice"})
    assert door["calls"] == [("chat", "tea", "phone"), ("spoken", "tea")]


def test_typed_slash_commands_run_from_the_phone_as_on_the_mac(door):
    """Decision 0156: the app's typed chat passes a command on to the Mac's
    own command path, the same function the dashboard calls."""
    key = phone.add(door["home"], "pixel")
    call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "/nudges"})
    assert door["calls"] == [("chat", "/nudges", "phone")]


def test_a_spoken_slash_never_runs_a_command(door):
    key = phone.add(door["home"], "pixel")
    _, body, _ = call(door["base"], "POST", "/phone/api/chat", key=key,
                      body={"message": "/route api", "channel": "voice"})
    assert phone.NOT_HERE in body.decode() and door["calls"] == []


def test_connect_from_the_phone_points_at_the_studio_and_runs_nothing(door):
    key = phone.add(door["home"], "pixel")
    _, body, _ = call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "/connect gmail"})
    assert "/connect gmail" in body.decode() and "Studio" in body.decode()
    assert door["calls"] == []


def test_the_phone_gives_approve_or_decline_only(door):
    key = phone.add(door["home"], "pixel")
    status, _, _ = call(door["base"], "POST", "/phone/api/approvals/3/edit", key=key,
                        body={"args": {"x": 1}})
    assert status == 404
    call(door["base"], "POST", "/phone/api/approvals/3/decline", key=key,
         body={"reason": "not now", "args": {"x": 1}})
    assert door["calls"] == [("verdict", 3, "decline", {"reason": "not now"})]


def test_a_phone_post_must_be_a_json_object(door):
    key = phone.add(door["home"], "pixel")
    status, _, _ = call(door["base"], "POST", "/phone/api/chat", key=key, ctype="text/plain")
    assert status == 415
    req = urllib.request.Request(door["base"] + "/phone/api/chat", data=b"[1, 2]", method="POST",
                                 headers={"Content-Type": "application/json", phone.HEADER: key})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=10)
    assert err.value.code == 400
    assert call(door["base"], "POST", "/phone/api/approvals/x/approve", key=key)[0] == 404
    assert door["calls"] == []


def test_other_methods_never_reach_a_route(door):
    key = phone.add(door["home"], "pixel")
    for method in ("PUT", "DELETE", "OPTIONS"):
        for path in ("/phone/api/approvals", "/api/data"):
            req = urllib.request.Request(door["base"] + path, method=method, headers={phone.HEADER: key})
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(req, timeout=10)
            assert err.value.code == 501, (method, path)


# ---- the call (decision 0028) --------------------------------------------------

def test_a_call_turn_keeps_the_phones_trust(door):
    """The call sends channel "voice", but "voice" carries the Mac's trust in
    door.TRUST; a phone key must stay owner-phone whatever it asks for."""
    from estate.gateway import door as gateway_door

    key = phone.add(door["home"], "pixel")
    call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "tea", "channel": "voice"})
    call(door["base"], "POST", "/phone/api/chat", key=key, body={"message": "milk", "channel": "dashboard"})
    # decision 0032: the call turn alone is spoken, and its source is still "phone"
    assert door["calls"] == [("chat", "tea", "phone"), ("spoken", "tea"), ("chat", "milk", "phone")]
    assert gateway_door.TRUST["phone"] == "owner-phone"


def test_voice_hands_the_decoded_audio_to_the_same_speech_model(door):
    import base64

    key = phone.add(door["home"], "pixel")
    status, body, _ = call(door["base"], "POST", "/phone/api/voice", key=key,
                           body={"audio": base64.b64encode(b"RIFFwav").decode()})
    assert status == 200 and json.loads(body) == {"text": "yes please"}
    call(door["base"], "POST", "/phone/api/voice", key=key, body={"audio": "!!not base64!!"})
    assert door["calls"] == [("voice", b"RIFFwav"), ("voice", b"")]


def test_speak_returns_the_wav_or_the_dashboards_refusal(door, monkeypatch):
    key = phone.add(door["home"], "pixel")
    status, body, ctype = call(door["base"], "POST", "/phone/api/voice/speak", key=key, body={"text": "Done."})
    assert (status, body, ctype) == (200, b"RIFF-fake", "audio/wav")
    assert door["calls"] == [("speak", "Done.")]
    monkeypatch.setattr(dashboard, "speak_reply", lambda text: (409, {"ok": False, "error": "off"}, ""))
    status, body, _ = call(door["base"], "POST", "/phone/api/voice/speak", key=key, body={"text": "Done."})
    assert status == 409 and json.loads(body)["error"] == "off"


def test_narrate_says_the_calls_own_lines(door):
    from estate.gateway import call as call_mode

    key = phone.add(door["home"], "pixel")
    _, body, _ = call(door["base"], "POST", "/phone/api/call/narrate", key=key, body={"tool": "list_events"})
    assert json.loads(body) == {"line": call_mode.narrate("list_events")}
    ask = {"id": 4, "summary": "Send Priya a note", "tool": "send_message"}
    _, body, _ = call(door["base"], "POST", "/phone/api/call/narrate", key=key, body={"approval": ask})
    assert json.loads(body) == {"line": call_mode.ask_line(ask)}


def test_a_spoken_yes_approves_through_the_same_verdict(door):
    key = phone.add(door["home"], "pixel")
    _, body, _ = call(door["base"], "POST", "/phone/api/call/verdict", key=key, body={"id": 7, "text": "Yes, go ahead"})
    assert json.loads(body)["verb"] == "approve"
    _, body, _ = call(door["base"], "POST", "/phone/api/call/verdict", key=key, body={"id": 7, "text": "what time?"})
    assert json.loads(body)["verb"] is None
    assert door["calls"] == [("verdict", 7, "approve", {"reason": ""})]


@pytest.mark.parametrize(("method", "path"), CALL_ROUTES)
def test_a_call_route_runs_nothing_without_a_key(door, method, path):
    assert call(door["base"], method, path, body={"text": "yes", "id": 1})[0] == 401
    assert call(door["base"], method, path, key="wrong", body={"text": "yes", "id": 1})[0] == 401
    assert door["calls"] == []


def test_history_with_no_owner_message_is_empty(tmp_path):
    from estate.db import connect

    conn = connect(tmp_path)
    conn.execute("INSERT INTO chat_log (role, content) VALUES ('assistant', 'a nudge')")
    conn.commit()
    assert phone.history(tmp_path) == {"turns": []}


def test_history_is_the_last_fifty_turns_text_only(door):
    from estate.db import connect

    conn = connect(door["home"])
    for i in range(60):
        conn.execute("INSERT INTO chat_log (role, content, meta) VALUES ('user', ?, ?)",
                     (f"q{i}", json.dumps({"secret": 1})))
        conn.execute("INSERT INTO chat_log (role, content, meta) VALUES ('assistant', ?, ?)",
                     (f"a{i}", json.dumps({"secret": 1})))
    conn.commit()
    key = phone.add(door["home"], "pixel")
    _, body, _ = call(door["base"], "GET", "/phone/api/history", key=key)
    turns = json.loads(body)["turns"]
    assert sum(t["role"] == "user" for t in turns) == 50
    assert turns[0]["text"] == "q10" and turns[-1]["text"] == "a59"
    assert all(set(t) == {"role", "text", "at"} for t in turns)


# ---- the app ----------------------------------------------------------------

def test_the_app_files_are_served_without_a_key(door):
    base = door["base"]
    status, body, ctype = call(base, "GET", "/phone/")
    assert status == 200 and ctype.startswith("text/html") and b"/phone/phone.js" in body
    for name, kind in [("phone.js", "text/javascript"), ("core.js", "text/javascript"), ("phone.css", "text/css"),
                       ("manifest.webmanifest", "application/manifest+json"),
                       ("icon.svg", "image/svg+xml"), ("tokens.css", "text/css"), ("type.css", "text/css"),
                       ("icon-32.png", "image/png"), ("icon-180.png", "image/png"),
                       ("icon-192.png", "image/png"), ("icon-512.png", "image/png")]:
        status, _, ctype = call(base, "GET", f"/phone/{name}")
        assert status == 200 and ctype == kind, name
    for name in FONTS:   # decision 0028: a tunnel that forwards /phone/ only carries them
        status, body, ctype = call(base, "GET", f"/phone/fonts/{name}")
        assert status == 200 and ctype == "font/woff2", name
        assert body == (APP.parent / "design" / "fonts" / name).read_bytes()
    assert call(base, "GET", "/phone/../index.html")[0] == 404
    assert call(base, "GET", "/phone/nope.js")[0] == 404
    assert call(base, "GET", "/phone/fonts/../phone.js")[0] == 404


def test_the_manifest_parses_and_installs_to_the_phone_door():
    manifest = json.loads((APP / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/phone/" and manifest["scope"] == "/phone/"
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        assert icon["src"].startswith("/phone/") and (APP / icon["src"][len("/phone/"):]).is_file()


def test_the_app_asks_nothing_of_any_other_server():
    html = (APP / "index.html").read_text(encoding="utf-8")
    for ref in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert ref.startswith("/phone/"), ref
    for name in ("index.html", "phone.js", "core.js", "phone.css", "manifest.webmanifest"):
        text = (APP / name).read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text, name
        assert chr(0x2014) not in text, name   # no em-dash, written without one


# ---- the look: the HUD of 0028, redrawn as one skeleton by 0083 ------------------

STATES = ("idle", "listening", "thinking", "speaking")


def _phone(name: str) -> str:
    return (APP / name).read_text(encoding="utf-8")


def test_the_page_ships_the_four_core_states():
    """Decision 0083: the core is drawn on a canvas by core.js. Its state is
    still kept on #ph-core and written on the measured line."""
    js, core = _phone("phone.js"), _phone("core.js")
    assert re.search(r"^function phDrawAlfred\(", core, re.MULTILINE)
    assert re.search(r"^function phDrawFox\(", core, re.MULTILINE)
    assert 'data-state="idle"' in _phone("index.html")
    labels = js[js.index("const PH_LABELS = {"):]
    labels = labels[:labels.index("}")]
    for state in STATES:
        assert f"{state}:" in labels, f"phone.js names no {state} state"
        assert f'"{state}"' in _body(js, "phCoreState")
    assert "core.dataset.state = s;" in _body(js, "phCoreState")
    assert "${PH.label}" in _body(js, "phDimLine")


def test_the_core_stops_moving_under_reduced_motion():
    css = re.sub(r"/\*.*?\*/", "", _phone("phone.css"), flags=re.DOTALL)
    reduced = css[css.index("prefers-reduced-motion"):]
    assert "animation:none" in reduced.replace(" ", "") and "transition:none" in reduced.replace(" ", "")
    js = _phone("phone.js")
    assert 'matchMedia("(prefers-reduced-motion: reduce)").matches' in js
    assert "if (PH_REDUCE) return phRepaint();" in _body(js, "phLoop")   # no loop: one still frame
    assert "still: PH_REDUCE" in _body(js, "phPaint")                    # and no sweep


def test_swipe_has_a_button_fallback():
    js = _phone("phone.js")
    card = js[js.index("function phFileCard("):]
    card = card[:card.index("\n}\n")]
    assert 'data-act="approve"' in card and 'data-act="decline"' in card
    assert "pointerdown" in js and "pointerup" in js
    swipe = js[js.index("function phSwipeEnd("):]
    assert "phVerdict(" in swipe[:swipe.index("\n}\n")]
    # the optional reason stays, in the app's own sheet (Mr Nair, 2026-12-10), not prompt()
    assert "await phWhy()" in js and "prompt(" not in js
    assert 'id="ph-why"' in _phone("index.html") and "Why decline?" in _phone("index.html")


def test_the_nav_is_the_switch_and_the_links_for_type_files_and_log():
    """Decision 0083: Alfred and Fox are the switch at the top right. Files
    and Log, once bottom tabs, are links above the call bar."""
    html = _phone("index.html")
    assert re.findall(r'data-face="(\w+)"[^>]*>([A-Za-z]+)<', html) == [
        ("estate", "Estate"), ("alfred", "Alfred"), ("fox", "Fox"), ("donna", "Donna"), ("gordon", "Gordon")]   # decision 0161
    menu = html[html.index('<nav class="ph-menu"'):html.index("</nav>")]
    assert [t.upper() for t in re.findall(r'data-tab="\w+">([A-Za-z]+)', menu)] == ["TYPE", "APPROVALS", "FILES", "LOG"]
    for act in ("call", "mute", "end", "keys", "forget"):
        assert f'data-act="{act}"' in html, act
    assert 'data-theme="dark"' in html   # a phone set to light still gets the black ground


def _body(js: str, name: str) -> str:
    body = js[js.index(f"function {name}("):]
    return body[:body.index("\n}\n")]


def test_the_call_opens_the_mic_before_the_audio_context():
    """iOS suspends a context made before the mic opens (decision 0029)."""
    open_ = _body(_phone("phone.js"), "phCallOpen")
    assert open_.index("getUserMedia(") < open_.index("new Ctx(")
    first_await = re.search(r"\bawait\b", open_).start()
    assert open_.index(".play()") < first_await   # the player starts inside the tap
    assert "await ctx.resume()" in open_


# ---- one voice: the clone, or text (decision 0053) ------------------------------


def test_no_page_has_a_second_voice():
    """The browser's own speechSynthesis voice is gone from every page."""
    static = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
    for f in sorted(static.rglob("*.js")) + sorted(static.rglob("*.html")):
        src = f.read_text(encoding="utf-8")
        assert "speechSynthesis" not in src and "SpeechSynthesis" not in src, f.name
    assert "function phLocalSay(" not in _phone("phone.js")


def test_with_the_voice_off_the_reply_is_shown_as_text_and_the_hint_says_so():
    js = _phone("phone.js")
    say, shown = _body(js, "phSay"), _body(js, "phShowAsText")
    assert 'PHC.voiceOff = res.status === 409 ? "off" : "down"' in say   # 409 sticks, a down server is retried
    assert 'PHC.voiceOff !== "off"' in say
    assert "if (!wav) return phShowAsText(text);" in say
    assert say.index("phShowAsText(") < say.index("phPlay(")             # no other voice is tried
    assert "phCaption(PHC.shown)" in shown and "phHintNow()" in shown   # the whole reply stays readable
    assert 'PH_VOICE_OFF = "Voice is off. The reply is shown as text."' in js
    assert 'PHC.voiceOff === "off" ? PH_VOICE_OFF' in _body(js, "phHintNow")   # only a 409 (decision 0276)
    assert 'PHC.shown = ""' in _body(js, "phDrain")                     # each reply starts afresh
    assert 'voiceOff: ""' in _body(js, "phCallOpen")                    # each call asks the Mac again


def test_a_reply_shown_as_text_keeps_the_mic_and_waits_out_no_echo():
    """The reviewer's case: with nothing played, releasing the mic and waiting
    the echo tail only made him reopen it outside a tap, which iOS may refuse."""
    drain = _body(_phone("phone.js"), "phDrain")
    assert 'if (PHC.voiceOff !== "off") phRelease();' in drain
    assert "const tail = cut === PHC.cut && !PHC.voiceOff && wait > 0;" in drain
    assert "PHC.tailUntil = tail ?" in drain and "phFloorBack(tail);" in drain


def test_a_stopped_mic_asks_for_a_tap():
    js = _phone("phone.js")
    assert "onstatechange = phCtxState" in js
    assert "Tap the circle to wake the microphone." in js
    # decision 0083: the core's tap is phCoreTap, which on a call is phResume
    assert re.search(r'phEl\("ph-core"\)\.addEventListener\("click", phCoreTap\)', js)
    assert "if (PHC.on) return phResume();" in _body(js, "phCoreTap").split("\n")[1]
    assert "PH_WATCH_MS" in _body(js, "phWatch") and "phWatch()" in _body(js, "phCallOpen")
    assert "PH_RESUME_MS" in _body(js, "phCtxState")   # never waits on a pending resume()
    assert "phWatch()" in _body(js, "phMute")           # unmuting re-arms the watchdog
    assert '"Hearing you"' in _body(js, "phCoreState")


def test_the_call_is_half_duplex():
    """Decision 0032: the loudspeaker's echo of his own voice cut him off. While
    he holds the floor (a line playing or fetched, lines queued, or the tail
    after the last one) the mic is not heard, and talking over him is gone."""
    js = _phone("phone.js")
    floor = _body(js, "phHoldsFloor")
    assert "PHC.saying" in floor and "PHC.say.length" in floor and "PHC.tailUntil" in floor
    assert re.search(r"const PH_TAIL_MS = 700;", js)
    drain = _body(js, "phDrain")
    assert "PHC.tailUntil" in drain and "PH_TAIL_MS" in drain
    assert drain.index("PHC.tailUntil") < drain.index("PHC.saying = false")
    # the cut is read per line, so a line queued after a tap keeps its tail
    assert drain.index("cut = PHC.cut;") < drain.index("await phSay(")
    assert "tailUntil: 0" in _body(js, "phCallEnd")
    chunk = _body(js, "phChunk")
    assert chunk.startswith("function phChunk(chunk){\n  if (!PHC.on || PHC.muted) return;")
    # Speaker is still half-duplex; only Handset goes to barge-in (decision 0047)
    held = chunk.index("if (phHoldsFloor() && !(PHC.handset && PHC.barged)){")
    after = chunk[held:]
    after = after[after.index("if (PHC.handset) return phBargeChunk(chunk, rms, ms);\n") + 1:]
    assert after.index("return;") < after.index("\n  }")              # returns inside the branch
    assert "PHC.heard = 0; PHC.quiet = 0; PHC.speech = []" in after[:after.index("return;")]
    for vad in ("PHC.floor =", "PHC.pre.push(", "PHC.speech.push(", "PHC.heard = ms", "phUtterance("):
        assert held < chunk.index(vad), vad
    assert "phStopVoice" not in chunk and "PHC.cut" not in chunk and "2.5" not in chunk


def test_a_tap_on_the_core_interrupts_him():
    js = _phone("phone.js")
    resume = _body(js, "phResume")
    assert "return phInterrupt()" in resume.split("\n")[2]
    stop = _body(js, "phInterrupt")
    assert "PHC.say = []" in stop and "PHC.cut++" in stop and "phStopVoice()" in stop


def test_mute_silences_only_the_owner():
    """Decision 0032: toggling the track can upset iOS's play-and-record
    session; muting drops chunks in phChunk and leaves his voice alone."""
    js, html = _phone("phone.js"), _phone("index.html")
    mute = _body(js, "phMute")
    assert "enabled" not in mute and "getAudioTracks" not in mute
    assert "phStopVoice" not in mute and "PHC.ctx" not in mute and "PHC.say" not in mute
    assert not re.search(r"\b\w+\.enabled\s*=[^=]", js)   # no track is ever disabled
    assert re.search(r'data-act="mute"[^>]*aria-label="[^"]*mic', html)


def test_say_plays_through_the_calls_audio_context():
    """An HTMLAudioElement after many awaits is refused or sent to the
    earpiece on iOS with the mic open (decision 0030)."""
    js = _phone("phone.js")
    say, play, stop = _body(js, "phSay"), _body(js, "phPlay"), _body(js, "phStopVoice")
    assert "arrayBuffer()" in say and "phPlay(" in say
    assert "decodeAudioData(" in play and "createBufferSource()" in play
    assert "connect(ctx.destination)" in play and ".start()" in play and "onended" in play
    assert re.search(r"if \(!ctx\) return phPlayElement\(", play)   # the element only without a context
    assert "new Audio(" not in say and "new Audio(" not in play
    assert ".stop()" in stop
    assert "phSpeak(await phGreeting())" in _body(js, "phCallOpen")   # the opening line goes the same way


def test_the_audio_session_keeps_the_speaker_before_the_mic_opens():
    open_ = _body(_phone("phone.js"), "phCallOpen")
    at = open_.index('navigator.audioSession.type = "play-and-record"')
    assert "if (navigator.audioSession)" in open_
    assert at < open_.index("getUserMedia(")
    assert at < re.search(r"\bawait\b", open_).start()   # still inside the tap


# ---- he is played as media, with the mic released (decision 0033) -------------


def test_the_mic_release_has_one_switch():
    js = _phone("phone.js")
    assert re.search(r"^const PH_RELEASE_MIC = true;", js, re.MULTILINE)
    assert "PH_RELEASE_MIC" in _body(js, "phRelease")


def test_the_mic_is_released_and_he_plays_as_media_when_he_speaks():
    """iOS keeps the voice-processing path while the mic is captured, so the
    type alone does not help: the mic itself is closed while he holds the floor."""
    js = _phone("phone.js")
    release = _body(js, "phRelease")
    assert "PHC.stream.getAudioTracks().forEach(t => t.stop())" in release
    assert "PHC.src.disconnect()" in release
    assert release.index("getAudioTracks") < release.index('navigator.audioSession.type = "playback"')
    assert "try {" in release and "if (navigator.audioSession)" in release
    assert "PHC.ctx.close" not in release and "PHC.node.disconnect" not in release   # context and node stay
    drain = _body(js, "phDrain")
    assert "phRelease()" in drain and drain.index("phRelease()") < drain.index("while (")   # once per reply
    assert "PHC.greeting" not in drain   # the greeting is released too (decision 0040)
    assert "phFloorBack(" in drain and drain.index("PHC.saying = false") < drain.index("phFloorBack(")
    back = _body(js, "phFloorBack")
    assert "PH_TAIL_MS" in back and "phReopen()" in back
    assert "phReopen()" in _body(js, "phInterrupt")   # a tap hands the floor back at once
    assert "PHC.released" in _body(js, "phWatch")      # a released mic is not a stuck one


def test_the_reopen_restores_play_and_record_before_the_mic():
    js = _phone("phone.js")
    reopen = _body(js, "phReopen")
    at = reopen.index('navigator.audioSession.type = "play-and-record"')
    assert at < reopen.index("getUserMedia(PH_MIC)")
    assert "getUserMedia(PH_MIC)" in _body(js, "phCallOpen")   # the same constraints both times
    assert "createMediaStreamSource(" in reopen and ".connect(PHC.node)" in reopen
    assert "new Ctx(" not in reopen and "createScriptProcessor" not in reopen   # same context, same node
    assert "PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = []" in reopen
    assert "phWatch()" in reopen
    assert "PHC.muted" not in reopen   # a muted call stays muted


def test_a_failed_reopen_asks_for_a_tap_instead_of_ending_the_call():
    js = _phone("phone.js")
    reopen = _body(js, "phReopen")
    failed = reopen[reopen.index("catch (e){"):]
    assert "phWake()" in failed[:failed.index("}")]
    assert "phCallEnd" not in reopen
    resume = _body(js, "phResume")
    assert "PHC.released" in resume and "phReopen()" in resume   # the tap retries inside the gesture


def test_ending_the_call_tolerates_a_released_mic():
    end = _body(_phone("phone.js"), "phCallEnd")
    stop = end.index("PHC.stream.getTracks().forEach(t => t.stop())")
    assert "try {" in end[end.rindex("\n", 0, stop):stop]
    assert 'navigator.audioSession.type = "auto"' in end
    assert "released: false" in end and "reopening: false" in end


def test_a_failed_play_asks_for_a_tap_instead_of_going_quiet():
    js, html = _phone("phone.js"), _phone("index.html")
    assert "catch(() => ok())" not in js            # a rejected play() is no longer swallowed
    assert "Tap the circle to hear Alfred." in js
    assert re.search(r'<p id="ph-tap"[^>]*\bhidden\b', html)
    say, unheard = _body(js, "phSay"), _body(js, "phUnheard")
    assert "phUnheard(" in say
    assert "phCaption(text)" in unheard and "phHintNow()" in unheard   # the reply stays, the hint shows
    element = _body(js, "phPlayElement")
    assert "done(false)" in element[element.index(".play()"):]
    resume = _body(js, "phResume")
    assert resume.index(".resume()") < resume.index("phSpeak(")     # resumed inside the tap, then replayed
    assert "line.wav" in resume                                     # the kept WAV, no second fetch
    assert "PH_WAKE" in _body(js, "phHintNow")                      # the mic's wake hint shares the line


# ---- speak on end_turn, not after consolidation (decision 0031) ----------------


def test_the_call_speaks_on_the_loops_end_turn():
    """Turn t_d42c8d8292dbd348: the reply was ready 57 seconds before "done"."""
    js = _phone("phone.js")
    send = _body(js, "phCallSend")
    branch = send[send.index('ev.kind === "llm"'):send.index('ev.kind === "step"')]
    assert 'ev.stop_reason === "end_turn"' in branch
    assert "ev.iteration != null" in branch          # the main loop, not the gate or consolidation
    assert "PHC.replied = true" in branch and "tell(rest)" in branch   # the rest; decision 0046
    assert "PHC.finished = true" in branch and "phCoreState()" in branch
    # Out of Thinking once replied; a new utterance still queues while the stream is open.
    assert "(PH.busy && !PHC.replied)" in _body(js, "phCoreState")
    # added while busy: queued silently and sent as one message (Mr Nair, 2026-12-10)
    assert "if (PH.busy){ PHC.queue.push(text); phHeard(" in js and "I'll come to that next" not in js
    assert "phCallSend(PHC.queue.splice(0).join(\" \"))" in js


def test_done_does_not_speak_the_reply_twice():
    send = _body(_phone("phone.js"), "phCallSend")
    done = send[send.index('ev.kind === "done"'):]
    # decision 0069: nor after the approval note has begun
    assert re.search(r'ev\.error \? `That went wrong: \$\{ev\.error\}` : PHC\.replied \|\| hushed \? "" :', done)
    after = send[send.index("PH.busy = false"):]
    # decision 0046: lines already streamed to speech are not dropped
    assert re.search(r"if \(reply\)\{\s*if \(!told\) PHC\.say = \[\];[^\n]*\n\s*phSpeakReply\(reply\)", after)


def _run_replaces(body: str, text: str) -> str:
    """Apply a JavaScript function's .replace(/re/flags, "repl") chain in Python."""
    found = re.findall(r'\.replace\(/(.+?)/([gm]*), "(.*?)"\)', body)
    assert found, "no replace chain"
    for pattern, flags, repl in found:
        text = re.sub(pattern, repl.replace("$", "\\"), text,
                      count=0 if "g" in flags else 1, flags=re.MULTILINE if "m" in flags else 0)
    return text


def test_markdown_is_stripped_before_speaking():
    js = _phone("phone.js")
    assert "phSentences(phPlain(text))" in _body(js, "phSpeakReply")
    reply = ("Damp in Singapore.\n\n**Now (15:15):** 29.6°C, light drizzle.\n\n"
             "## Tomorrow\n- Take an umbrella\n- More rain at [Open-Meteo](x)\n1. `Done`")
    plain = _run_replaces(_body(js, "phPlain"), reply)
    for mark in ("**", "#", "`", "- ", "1. ", "]("):
        assert mark not in plain, mark
    assert "Now (15:15): 29.6°C" in plain
    assert "Take an umbrella." in plain and "Tomorrow." in plain and "Open-Meteo." in plain
    split = _run_replaces(_body(js, "phSentences").split("\n")[1], plain).split("\n")
    assert "29.6°C, light drizzle." in next(s.strip() for s in split if "29.6" in s)   # no cut at 29.


def test_standby_has_a_way_to_the_typed_line():
    """Decision 0083: home has a Type link; the typed line is the one bar,
    and what is sent goes to whoever's face the page wears."""
    html = _phone("index.html")
    ready = html[html.index('id="ph-ready"'):html.index('id="ph-oncall"')]
    assert re.search(r'<button[^>]*data-tab="chat"[^>]*>Type</button>', ready)
    form = html[html.index('<form id="ph-form"'):]
    form = form[:form.index("</form>")]
    assert 'type="text"' in form and 'placeholder="Type to Alfred"' in form
    assert re.search(r'<button type="submit"[^>]*>Send</button>', form)
    submit = _phone("phone.js")
    submit = submit[submit.index('phEl("ph-form").addEventListener'):]
    submit = submit[:submit.index("\n  });\n")]
    assert "if (PH.busy) return;" in submit and "phSend(message, PH.face)" in submit


def test_the_call_screen_has_a_labelled_type_button():
    html = _phone("index.html")
    oncall = html[html.index('id="ph-oncall"'):html.index('id="ph-chat"')]
    button = oncall[oncall.index('data-act="keys"'):]
    button = button[:button.index("</button>")]
    assert re.search(r">\s*Type\s*<", button)


COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")
SIZE = re.compile(r"var\(--(?:text-(?:2xs|xs|sm|base|lg|xl|2xl|3xl)|ph-fs-[a-z]+)\)")


def test_the_phone_draws_every_value_from_tokens():
    """No colour literal and no raw size outside the :root block, which since
    decision 0083 is the phone's token block: the approved palette for each
    agent, the type sizes (--ph-fs-*) and the few lengths the app needs."""
    for name in ("index.html", "phone.js", "core.js"):
        assert not COLOUR.search(_phone(name)), f"{name} has a colour literal"
    for sel, body in _rules(_phone("phone.css")):
        assert sel == ":root" or not COLOUR.search(body), f"{sel} has a colour literal"
        decls = [(p.strip().lower(), v.strip()) for p, v in
                 (part.split(":", 1) for part in body.split(";") if ":" in part)]
        for prop, value in decls:
            if prop == "font-size":
                assert SIZE.fullmatch(value), (sel, value)
            if prop == "font-family":
                assert value.startswith("var(--face-") or sel == "@font-face" or prop == "src", (sel, value)
            if sel != ":root" and not sel.startswith("@font-face"):
                assert not re.search(r"(?<![\w-])\d*\.?\d+(px|rem|em|s|ms)\b", value), (sel, prop, value)


def test_the_phone_carries_its_own_fonts():
    css = _phone("phone.css")
    urls = re.findall(r'url\("([^"]+)"\)', css)
    # decision 0083: the round-3 faces are in FONTS with the older ones
    assert sorted(u.rsplit("/", 1)[1] for u in urls) == sorted(phone.FONTS)
    assert all(u.startswith("/phone/fonts/") for u in urls)


def test_the_server_still_binds_to_loopback(monkeypatch):
    monkeypatch.delenv("ESTATE_DASHBOARD_HOST", raising=False)
    assert dashboard.bind_host() == "127.0.0.1"


# ---- the greeting: varied, by the phone's hour, played as media (decision 0040)


def test_the_call_opens_with_a_greeting_not_im_listening():
    js = _phone("phone.js")
    assert "I'm listening" not in js
    open_ = _body(js, "phCallOpen")
    assert "phSpeak(await phGreeting())" in open_
    greet = _body(js, "phGreeting")
    assert '"/phone/api/call/greeting"' in greet and "new Date().getHours()" in greet
    assert "PH_GREETING_MS" in greet                       # a slow Mac cannot hold the call silent
    assert "line || PH_HELLO[PHC.agent] || PH_HELLO.alfred" in greet   # a fallback line, never silence
    assert 'alfred: "At your service, sir."' in js
    assert "localStorage.setItem(" in greet and "last" in greet


def test_the_greeting_is_played_as_media_like_every_reply():
    """With the mic open iOS plays him through its loud call path, which
    ignores the volume buttons. The greeting releases the mic like a reply."""
    js = _phone("phone.js")
    assert "greeting" not in js.split("function phCallOpen(")[1].split("\n}\n")[0].replace("phGreeting", "")
    drain = _body(js, "phDrain")
    assert drain.count("phRelease()") == 1 and "else phRelease()" not in drain


def test_the_greeting_route_answers_behind_the_phone_key(door):
    from estate.gateway.call import GREETINGS

    key = phone.add(door["home"], "pixel")
    status, body, _ = call(door["base"], "POST", "/phone/api/call/greeting", key=key,
                           body={"hour": 8, "last": ""})
    assert status == 200
    assert json.loads(body)["line"] in GREETINGS["morning"] + GREETINGS["any"]
    assert call(door["base"], "POST", "/phone/api/call/greeting", body={"hour": 8})[0] in (401, 403)


def test_a_tap_drops_the_turn_and_frees_the_floor():
    """Mr Nair, 2026-12-10: a tap stopped Fox's voice but the reply kept
    streaming and his next line was queued. Now the turn is given up."""
    js = _phone("phone.js")
    stop = js[js.index("function phInterrupt("):]
    stop = stop[:stop.index("\n}\n")]
    assert "PH.busy = false" in stop and "PHC.turn = 0" in stop and "PHC.queue = []" in stop
    send = js[js.index("async function phCallSend("):]
    send = send[:send.index("\n}\n")]
    assert "if (dropped()) return;" in send and "}, dropped);" in send
    assert "reader.cancel()" in js[js.index("async function phStream("):]
    assert 'data-act="stop"' in _phone("index.html")


def test_a_tool_line_is_said_once_a_turn():
    send = _phone("phone.js")
    assert "PHC.told.has(ev.tool)" in send and "PHC.told = new Set()" in send


def test_the_app_fits_the_visible_viewport_when_the_keyboard_opens():
    js, css = _phone("phone.js"), _phone("phone.css")
    assert "visualViewport" in js and "--ph-vvh" in js and "var(--ph-vvh, 100dvh)" in css
