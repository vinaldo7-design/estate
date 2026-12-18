"""END-TO-END EVAL: the dashboard in a headless browser (decision 0023).

`make e2e`. Deterministic and keyless: the model is conftest's FakeModel and
the network is refused. Skips with a sentence when Playwright or its Chromium
is missing. Each page is loaded fresh, and any console error, uncaught script
error or failed request on it fails the test that loaded it.
"""

from __future__ import annotations

import json
import re
import urllib.request

import pytest

from evals.helpers import approval_rows, calendar_rows

try:   # the [e2e] extra; without it every browser test skips with a sentence
    from playwright import sync_api
except ImportError:
    sync_api = None

INSTALL = "uv run --extra e2e playwright install chromium --only-shell"
WAIT = 15_000


@pytest.fixture(scope="module")
def browser():
    if sync_api is None:
        pytest.skip("Playwright is not installed. Install the dev-only extra with "
                    f"`uv sync --inexact --extra e2e` (--inexact keeps the other "
                    f"extras, ruff among them), then `{INSTALL}`.")
    with sync_api.sync_playwright() as pw:
        try:
            chromium = pw.chromium.launch(headless=True)
        except sync_api.Error:
            pytest.skip(f"Playwright's headless Chromium is not installed. Run `{INSTALL}`.")
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser, dashboard):
    """A fresh page that records every console error, script error and failed request."""
    context = browser.new_context()
    tab = context.new_page()
    tab.set_default_timeout(WAIT)
    tab.errors = []
    tab.on("console", lambda m: tab.errors.append(f"console: {m.text}") if m.type == "error" else None)
    tab.on("pageerror", lambda e: tab.errors.append(f"script: {e}"))
    tab.on("requestfailed", lambda r: tab.errors.append(f"request: {r.url} {r.failure}")
           if "/api/chat/stream" not in r.url else None)
    yield tab
    context.close()


def _open(page, base: str, hash_: str = "harness"):
    # Decision 0091: the page these checks were written for moved from
    # #overview to #harness when the Estate's Overview took the address.
    # Not "networkidle": the dashboard polls and holds event streams open, so
    # the network is never idle. "load", then text in #view, proves it rendered.
    page.goto(f"{base}/#{hash_}", wait_until="load")
    page.wait_for_function("document.querySelector('#view') && "
                           "document.querySelector('#view').innerText.trim().length > 0")


def _send(page, text: str, until: str):
    page.fill("#dmsg", text)
    page.click("#dsend")
    page.locator("#docklog").get_by_text(until).wait_for()


def _get(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status, r.read()


def test_the_server_serves_the_page_and_every_script_it_names(dashboard):
    """No browser needed: the harness itself, and every file index.html loads."""
    base, _ = dashboard
    status, html = _get(f"{base}/")
    assert status == 200
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', html.decode())
    assert len(files) > 10
    assert [f for f in files if _get(base + f)[0] != 200] == []
    status, data = _get(f"{base}/api/data")
    assert status == 200 and isinstance(json.loads(data), dict)


def test_the_fake_model_streams_through_the_real_chat_route(dashboard):
    base, _ = dashboard
    req = urllib.request.Request(f"{base}/api/chat/stream", method="POST",
                                 data=json.dumps({"message": "Tell me something"}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
    assert body.count("data:") > 3 and "comes from the fake model" in body


def test_the_overview_sits_still_with_no_turn_running(page, dashboard):
    """Decision 0027: the live pill's dot and its sweep loop only while a turn runs."""
    base, _ = dashboard
    _open(page, base)
    page.wait_for_selector("#sub .live .dot", state="attached")
    assert not page.evaluate("document.body.classList.contains('working')")
    still = page.evaluate("""[...document.querySelectorAll('#sub .live, #sub .live .dot, .badge-live')]
        .map(el => getComputedStyle(el).animationName)""")
    assert still and set(still) == {"none"}, still
    assert page.errors == []


def _post(url: str, payload: dict) -> str:
    req = urllib.request.Request(url, method="POST", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode()


def test_a_queued_write_runs_once_through_the_real_routes(dashboard):
    base, home = dashboard
    body = _post(f"{base}/api/chat/stream", {"message": "Book breakfast with Sam on Thursday"})
    done = json.loads(body.rsplit("data:", 1)[-1])
    assert not done.get("error"), done
    (row,) = [r for r in approval_rows(home) if "Breakfast with Sam" in json.dumps(r)]
    assert row["status"] == "pending" and _titled(home, "Breakfast with Sam") == []
    assert json.loads(_post(f"{base}/api/approvals/{row['id']}/approve", {}))["ok"] is True
    assert json.loads(_post(f"{base}/api/approvals/{row['id']}/approve", {}))["ok"] is False
    assert len(_titled(home, "Breakfast with Sam")) == 1


def test_overview_renders_with_no_console_errors(page, dashboard):
    base, _ = dashboard
    _open(page, base)
    # text_content, not inner_text: CSS uppercases the title on screen
    assert page.text_content("#title").strip().startswith("Harness")
    assert page.errors == []


OVERFLOW = """() => {
  const out = [];
  let labels = 0;
  for (const el of document.querySelectorAll('#view *')) {
    if (el instanceof SVGElement || !el.clientWidth) continue;
    const st = getComputedStyle(el);
    if (st.textOverflow === 'ellipsis' || /auto|scroll/.test(st.overflowX)) continue;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (own && el.scrollWidth > el.clientWidth + 1)
      out.push(`${el.tagName}.${el.className}: ${el.textContent.trim().slice(0, 40)}`);
  }
  for (const t of document.querySelectorAll('#view svg text')) {
    const box = t.parentNode.querySelector(':scope > rect');
    if (!box || !t.textContent.trim()) continue;
    labels++;
    const a = t.getBBox(), b = box.getBBox();
    if (a.x < b.x - 1 || a.x + a.width > b.x + b.width + 1)
      out.push(`svg text: ${t.textContent.trim().slice(0, 40)}`);
  }
  return {labels, out};
}"""


def test_the_bundled_faces_load_and_no_overview_text_overflows(page, dashboard):
    base, _ = dashboard
    _open(page, base)
    page.wait_for_function("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(300)
    loaded = page.evaluate("[...document.fonts].filter(f => f.status === 'loaded').map(f => f.family)")
    for family in ("Barlow Condensed", "IBM Plex Sans", "IBM Plex Mono"):
        assert any(family in f for f in loaded), f"{family} did not load: {loaded}"
    found = page.evaluate(OVERFLOW)
    assert found["labels"] >= 10, f"only {found['labels']} diagram labels were measured"
    assert found["out"] == []
    assert page.errors == []


def test_every_sidebar_view_opens_with_no_console_errors(page, dashboard):
    base, _ = dashboard
    _open(page, base)
    hashes = page.eval_on_selector_all("#nav a[data-v]", "as => as.map(a => a.getAttribute('href'))")
    assert len(hashes) >= 25
    failed = {}
    for href in hashes:
        page.errors.clear()
        _open(page, base, href.lstrip("#"))
        if page.errors:
            failed[href] = list(page.errors)
    assert failed == {}


@pytest.mark.parametrize(("hash_", "title"), [("inbox", "Inbox"), ("nudges", "Nudges"),
                                              ("alfred", "Alfred")])   # TITLES.alfred in main.js
def test_inbox_nudges_and_self_pages_render(page, dashboard, hash_, title):
    base, _ = dashboard
    _open(page, base, hash_)
    assert title.lower() in page.inner_text("#title").lower()
    assert page.errors == []


def test_a_chat_message_streams_a_reply(page, dashboard):
    base, _ = dashboard
    _open(page, base)
    with page.expect_response(lambda r: "/api/chat/stream" in r.url) as answer:
        _send(page, "Tell me something, please", until="word by word")
    body = answer.value.text()
    # streamed: the reply arrived as several text events, not one
    assert body.count("fake") >= 1 and body.count("data:") > 3
    assert "comes from the fake model" in page.inner_text("#docklog")
    assert page.errors == []


def _queue(page, base: str, home, meal: str) -> dict:
    _open(page, base)
    # the dock keeps earlier turns, so wait for this request's own line
    _send(page, f"Book {meal} with Sam on Thursday",
          until=re.compile(f"Waiting for your approval: .*'{meal.title()} with Sam'"))
    (row,) = [r for r in approval_rows(home) if f"{meal.title()} with Sam" in json.dumps(r)]
    assert row["status"] == "pending"
    _open(page, base, "approvals")
    return row


def _titled(home, title: str) -> list[dict]:
    return [r for r in calendar_rows(home) if r["title"] == title]


def test_approve_runs_the_queued_write_once(page, dashboard):
    base, home = dashboard
    row = _queue(page, base, home, "lunch")
    assert _titled(home, "Lunch with Sam") == []
    card = page.locator(".ap-req", has_text="Lunch with Sam")
    card.get_by_role("button", name="Approve").click()
    card.get_by_role("button", name="Approve").wait_for(state="detached")
    assert len(_titled(home, "Lunch with Sam")) == 1
    again = page.request.post(f"{base}/api/approvals/{row['id']}/approve", data="{}",
                              headers={"Content-Type": "application/json"})
    assert again.json()["ok"] is False
    assert len(_titled(home, "Lunch with Sam")) == 1
    assert page.errors == []


def test_decline_never_runs_the_queued_write(page, dashboard):
    base, home = dashboard
    row = _queue(page, base, home, "dinner")
    card = page.locator(".ap-req", has_text="Dinner with Sam")
    card.get_by_role("button", name="Decline").click()
    card.get_by_role("button", name="Decline it").click()
    card.get_by_role("button", name="Decline it").wait_for(state="detached")
    (after,) = [r for r in approval_rows(home) if r["id"] == row["id"]]
    assert after["status"] == "declined"
    assert _titled(home, "Dinner with Sam") == []
    assert page.errors == []


def test_the_phone_app_refuses_without_a_key(page, dashboard):
    base, _ = dashboard
    page.goto(f"{base}/phone/")
    page.locator("#ph-key").wait_for()
    for headers in ({}, {"X-Alfred-Phone-Key": "not-a-real-key"}):
        refused = page.request.get(f"{base}/phone/api/history", headers=headers)
        assert refused.status == 401
    refused = page.request.post(f"{base}/phone/api/chat", data='{"message": "hi"}',
                                headers={"Content-Type": "application/json"})
    assert refused.status == 401


# Decision 0047: a fake iOS audio session that records every type it is set
# to, and a fake mic (an oscillator) that records what it was asked for.
FAKE_IOS_AUDIO = """
window.__session = [];
window.__mic = [];
const session = {_type: "auto"};
Object.defineProperty(session, "type", {get(){ return this._type; },
                                        set(v){ this._type = v; window.__session.push(v); }});
Object.defineProperty(navigator, "audioSession", {value: session, configurable: true});
navigator.mediaDevices.getUserMedia = async c => {
  window.__mic.push(c);
  const ctx = new AudioContext(), osc = ctx.createOscillator(), out = ctx.createMediaStreamDestination();
  osc.connect(out); osc.start();
  return out.stream;
};
"""


def _phone_call(page, base: str, home, name: str):
    from estate.ops import phone

    key = phone.add(home, name)
    page.add_init_script(f"localStorage.setItem('alfred-phone-key', {json.dumps(key)});" + FAKE_IOS_AUDIO)
    page.goto(f"{base}/phone/")
    page.click("#ph-call")
    page.locator("#ph-oncall").wait_for()


def test_the_phone_call_defaults_to_speaker_and_releases_the_mic(page, dashboard):
    base, home = dashboard
    _phone_call(page, base, home, "e2e-speaker")
    assert page.get_attribute('[data-route="speaker"]', "aria-pressed") == "true"
    assert page.get_attribute('[data-route="handset"]', "aria-pressed") == "false"
    page.wait_for_function("window.__session.includes('playback')")   # the greeting released the mic
    mic = page.evaluate("window.__mic[0]")
    assert mic["audio"] == {"echoCancellation": True, "noiseSuppression": True, "autoGainControl": True}
    page.click('[data-act="end"]')
    assert page.evaluate("window.__session")[-1] == "auto"


def test_barge_in_runs_in_the_browser_as_a_pure_function_of_levels(page, dashboard):
    """The page's own phBargeStep, so the decision is checked where node is missing."""
    base, _ = dashboard
    page.goto(f"{base}/phone/")
    page.locator("#ph-key").wait_for()
    got = page.evaluate("""() => {
      const run = levels => { let st = phBargeFresh(0.004); return levels.map(r => (st = phBargeStep(st, r, 90)).barge); };
      const echo = [0.01, 0.01, 0.01, 0.01];
      return {loudStart: run([0.3, 0.3, 0.3]), steady: run(echo.concat(Array(20).fill(0.011))),
              voice: run(echo.concat([0.05, 0.05, 0.05])), burst: run(echo.concat([0.05, 0.05, 0.01, 0.05, 0.05])),
              pause: run([0.02, 0.02, 0.02, 0.02].concat(Array(20).fill(0.001), [0.05, 0.05, 0.05, 0.05]))};
    }""")
    assert not any(got["loudStart"]) and not any(got["steady"])
    assert got["voice"][-3:] == [False, False, True]
    assert not any(got["burst"]) and not any(got["pause"])
    # The real phBargeChunk: quiet while the WAV is on its way learns nothing,
    # his echo once the line plays is learned, and your voice then cuts in.
    got = page.evaluate("""() => {
      PHC.barge = null; PHC.pre = []; PHC.floor = 0.004;
      const feed = levels => levels.map((r, i) => (phBargeChunk("c" + i, r, 90), PHC.heard));
      const waiting = feed(Array(8).fill(0.002));
      phBargeLine();
      const echo = feed(Array(6).fill(0.05));
      const voice = feed([0.2, 0.2, 0.2]);
      return {waiting, echo, voice};
    }""")
    assert not any(got["waiting"]) and not any(got["echo"])
    assert got["voice"] == [0, 0, 270]


# Decision 0049: the phone call streams pieces to Parakeet. The page's own
# phChunk, phPiece and barge-in run here against a stubbed server: phApi
# answers each piece, phWav and phB64 hand over each chunk's level (every
# sample of a test chunk is its level), so the test sees which chunks went.
PHONE_STREAM_STUBS = """
window.__sent = []; window.__heard = [];
window.phApi = async (path, body) => {
  window.__sent.push({path, call: body.call, silence_ms: body.silence_ms, audio: body.audio});
  const end = body.silence_ms >= 200;
  return {json: async () => end ? {decision: "end", text: "what time is it", score: 0.9}
                                : {decision: "listen", text: "what"}};
};
window.phWav = chunks => chunks.map(c => Math.round(c[0] * 1000) / 1000);
window.phB64 = async levels => levels;
window.phHeardText = async text => { window.__heard.push(text); };
Object.assign(PHC, {on: true, muted: false, ctx: {sampleRate: 16000}, handset: false, saying: false,
                    say: [], tailUntil: 0, heard: 0, quiet: 0, speech: [], pre: [], floor: 0.004,
                    gather: [], gathered: 0, utt: 0, turn: "ph-t", line: Promise.resolve(), barge: null});
window.__feed = levels => levels.forEach(v => phChunk(new Float32Array(1440).fill(v)));   // 90 ms each
"""


def _phone_page(page, base: str):
    page.goto(f"{base}/phone/")
    page.locator("#ph-key").wait_for()


def test_the_phone_sends_a_piece_by_the_same_rule_as_hearing(page, dashboard):
    from estate.gateway import hearing

    _phone_page(page, dashboard[0])
    grid = [(g, b, n) for g in (0, 90, 319, 320, 400)
            for b, n in ((0, 0), (90, 180), (180, 270), (270, 360), (1980, 2070), (2070, 2160))]
    got = page.evaluate("grid => grid.map(([g, b, n]) => phSendNow(g, b, n))", grid)
    assert got == [hearing.send_now(g, b, n) for g, b, n in grid]


def test_the_phone_streams_pieces_and_ends_on_the_servers_word(page, dashboard):
    _phone_page(page, dashboard[0])
    got = page.evaluate("async () => {" + PHONE_STREAM_STUBS + """
      __feed([0.001, 0.001, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.001, 0.001, 0.001]);
      await PHC.line;
      return {sent: __sent, heard: __heard, utt: PHC.utt, listening: PHC.heard};
    }""")
    assert [s["path"] for s in got["sent"]] == ["/phone/api/voice/stream"] * 3   # never the whole-clip route
    assert {s["call"] for s in got["sent"]} == {"ph-t-0"}
    assert [s["silence_ms"] for s in got["sent"]] == [0, 0, 270]      # the third crosses 200 ms of quiet
    # the first piece carries the chunks from before the level check fired
    assert got["sent"][0]["audio"] == [0.001, 0.001, 0.05, 0.05]
    assert got["heard"] == ["what time is it"]
    assert got["utt"] == 1 and got["listening"] == 0                  # a fresh utterance next


def test_a_barge_in_starts_a_new_utterance_without_his_echo(page, dashboard):
    _phone_page(page, dashboard[0])
    got = page.evaluate("async () => {" + PHONE_STREAM_STUBS + """
      Object.assign(PHC, {handset: true, saying: true});
      phBargeLine();                                   // his line starts playing
      __feed([0.05, 0.05, 0.05, 0.05, 0.05, 0.05]);    // his echo: learned, never sent
      const duringEcho = __sent.length;
      __feed([0.2, 0.2, 0.2]);                         // you cut in
      const afterBarge = {utt: PHC.utt, gathered: PHC.gathered};
      __feed([0.2, 0.001, 0.001, 0.001]);
      await PHC.line;
      return {duringEcho, afterBarge, sent: __sent, heard: __heard};
    }""")
    assert got["duringEcho"] == 0
    assert got["afterBarge"] == {"utt": 1, "gathered": 270}
    assert {s["call"] for s in got["sent"]} == {"ph-t-1"}            # its own Hearing on the Mac
    assert got["sent"][0]["audio"] == [0.2, 0.2, 0.2, 0.2]
    assert all(level != 0.05 for s in got["sent"] for level in s["audio"])
    assert got["heard"] == ["what time is it"]


def test_half_a_sentence_is_dropped_when_he_takes_the_floor_in_handset(page, dashboard):
    """The reviewer's case: you were still talking when he began to speak.
    Without a barge-in, his echo must not continue your sentence."""
    _phone_page(page, dashboard[0])
    got = page.evaluate("async () => {" + PHONE_STREAM_STUBS + """
      PHC.handset = true;
      __feed([0.05, 0.05, 0.05]);                      // you, not yet a piece
      const before = {heard: PHC.heard, utt: PHC.utt};
      PHC.saying = true; phBargeLine();                // he takes the floor
      __feed([0.05, 0.05, 0.05, 0.05, 0.05, 0.05]);    // his echo
      await PHC.line;
      return {before, after: {heard: PHC.heard, gathered: PHC.gathered, utt: PHC.utt}, sent: __sent};
    }""")
    assert got["before"] == {"heard": 270, "utt": 0}
    assert got["after"] == {"heard": 0, "gathered": 0, "utt": 1}
    assert got["sent"] == []


def test_handset_is_remembered_and_keeps_play_and_record_for_the_call(page, dashboard):
    base, home = dashboard
    _phone_call(page, base, home, "e2e-handset")
    page.click('[data-route="handset"]')
    assert page.get_attribute('[data-route="handset"]', "aria-pressed") == "true"
    assert page.evaluate("localStorage.getItem('alfred-phone-route')") == "handset"
    page.click('[data-act="end"]')
    page.reload()
    page.click("#ph-call")
    page.locator("#ph-oncall").wait_for()
    assert page.get_attribute('[data-route="handset"]', "aria-pressed") == "true"
    page.wait_for_function("document.querySelector('#ph-caption') && "
                           "document.querySelector('#ph-caption').textContent.trim().length > 0")
    session = page.evaluate("window.__session")
    assert session[0] == "play-and-record" and "playback" not in session
    page.click('[data-act="end"]')
    assert page.evaluate("window.__session")[-1] == "auto"
