"""DETERMINISTIC EVAL: the phone app, round 3 (decision 0083).

One skeleton for Alfred and Fox, and every mark a fact:

1. the dial places a fixture event at the right angle
2. the quiet band sits at 23:00 to 07:00
3. no token arc and no share without a limit
4. the radar puts fixture jobs in the right quarters, with the right counts
5. the sweep runs only while a job is building
6. the header rows come from fixture data, in the app and from the Mac
7. both speakers' messages are 17 px
8. no colour literal outside the phone's token block
9. the orb is driven by the real audio: two analysers, and what they map to
10. the card writes only through the approvals route the phone already had
11. what the round-3 notes say went has gone

The drawing rules live in core.js as plain functions. Node runs them against
a canvas that records what was drawn; those tests skip where node is not
installed. The rest are file and Python checks. No network, no model.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from datetime import datetime

import pytest

from estate.db import connect
from estate.ops import phone
from estate.runtime import jobs
from evals.helpers import css_rules as _rules

CORE = phone.APP / "core.js"
JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CORE_JS = CORE.read_text(encoding="utf-8")
CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
HTML = (phone.APP / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
TAU = 2 * math.pi

# A canvas that records every call with the pen's width and alpha at that moment.
RECORDER = """
const calls = [];
const ctx = new Proxy({}, {
  get(t, k){
    if (k in t) return t[k];
    if (k === "measureText") return s => ({width: String(s).length * 6});
    if (k === "createRadialGradient" || k === "createConicGradient")
      return (...a) => { calls.push([k, ...a]); return {addColorStop(){}}; };
    return (...a) => { calls.push([String(k), t.lineWidth, t.globalAlpha, ...a]); };
  },
  set(t, k, v){ t[k] = v; return true; },
});
const PAL = {acc: "ACC", ink: "INK", white: "WHITE", mono: "monospace"};
const G = [180, 300, 68];
const NOW = new Date(2026, 11, 10, 21, 0, 0);
const arcs = width => calls.filter(c => c[0] === "arc" && c[1] === width).map(c => c.slice(3));
const texts = () => calls.filter(c => c[0] === "fillText").map(c => c[3]);
"""


def _core(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    src = f"const core = require({json.dumps(str(CORE))});\n{RECORDER}\n{script}"
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True, timeout=30,
                         env={**os.environ, "TZ": "Asia/Singapore"})
    return json.loads(out.stdout.strip().splitlines()[-1])


def _body(js: str, name: str) -> str:
    body = js[js.index(f"function {name}("):]
    return body[:body.index("\n}\n")]


EVENTS = '[{title: "Dentist", start: "2026-12-11T03:00", end: "2026-12-11T04:00"},' \
         ' {title: "Priya", start: "2026-12-11T09:00", end: "2026-12-11T09:30"},' \
         ' {title: "Past", start: "2026-12-10T10:00", end: "2026-12-10T11:00"},' \
         ' {title: "Far", start: "2026-12-12T09:00", end: "2026-12-12T10:00"}]'
JOBS = '[{id: 1, brief: "Shipped thing", status: "live"},' \
       ' {id: 2, brief: "Faster call pickup", status: "awaiting_mr", card: 7},' \
       ' {id: 3, brief: "Needs a word", status: "needs_you"},' \
       ' {id: 4, brief: "Gmail sorter rules", status: "building", steps: 3, model: "claude-fable-5-2"},' \
       ' {id: 5, brief: "Queued one", status: "queued"}, {id: 6, brief: "Queued two", status: "queued"},' \
       ' {id: 7, brief: "Gave up", status: "failed"}]'


# ---- 1. the dial ------------------------------------------------------------------

def test_the_dial_runs_clockwise_from_now_at_the_top():
    out = _core("console.log(JSON.stringify([0, 6, 12, 18].map(core.phDialAngle)))")
    assert out == pytest.approx([-math.pi / 2, 0, math.pi / 2, math.pi])


def test_the_dial_places_a_fixture_event_at_the_right_angle():
    """Six hours ahead is a quarter turn clockwise from the top: three o'clock."""
    out = _core(f"""
      const ev = core.phDialEvents({EVENTS}, NOW.getTime());
      core.phDrawAlfred(ctx, {{g: G, w: 360, t: 1, pal: PAL, now: NOW, events: ev, quiet: null, share: null}});
      console.log(JSON.stringify({{ev, arcs: arcs(6), texts: texts()}}));""")
    assert [e["title"] for e in out["ev"]] == ["Dentist", "Priya"]   # past and beyond 24 h are left out
    dentist, priya = out["ev"]
    assert dentist["a0"] == pytest.approx(0) and dentist["a1"] == pytest.approx(TAU / 24)
    assert priya["a0"] == pytest.approx(math.pi / 2)                  # twelve hours ahead: the bottom
    assert dentist["label"] == "Dentist 03:00"
    # drawn as a bright 6 px arc on the dial's ring, at those angles, with its label
    x, y, r, a0, a1 = out["arcs"][0][:5]
    assert (x, y) == (180, 300) and r == pytest.approx(68 * 1.62)
    assert a0 == pytest.approx(0) and a1 == pytest.approx(TAU / 24)
    # three o'clock has no room beside a 360-wide dial, so Dentist goes on two
    # lines; Priya at the bottom has room for one
    assert {"Dentist", "03:00"} <= set(out["texts"]) and "Priya 09:00" in out["texts"]
    assert {"00", "06", "12", "18"} <= set(out["texts"]) and "now" in out["texts"]


def test_an_event_under_way_starts_at_now_and_one_with_no_end_is_a_short_mark():
    out = _core("""
      const ev = core.phDialEvents([{title: "On now", start: "2026-12-10T20:30", end: "2026-12-10T21:30"},
                                    {title: "No end", start: "2026-12-11T03:00", end: ""}], NOW.getTime());
      console.log(JSON.stringify(ev));""")
    assert out[0]["h"] == 0 and out[0]["a0"] == pytest.approx(-math.pi / 2)
    assert out[1]["a1"] - out[1]["a0"] == pytest.approx(0.06)


# ---- 2. the quiet band ---------------------------------------------------------------

def test_the_quiet_band_is_23_to_07():
    out = _core("""
      const q = core.phQuietBand(NOW);
      core.phDrawAlfred(ctx, {g: G, w: 360, t: 1, pal: PAL, now: NOW, events: [], quiet: q, share: null});
      console.log(JSON.stringify({q, quiet: core.PH_QUIET, band: arcs(9), alpha: calls.find(c => c[0] === "arc" && c[1] === 9)[2],
                                  inside: core.phQuietBand(new Date(2026, 11, 10, 1, 0))}));""")
    assert out["quiet"] == {"from": 23, "to": 7}
    start = -math.pi / 2 + 2 / 24 * TAU             # at 21:00 it starts two hours ahead
    assert out["q"]["h"] == 2 and out["q"]["len"] == 8
    assert out["band"][0][3] == pytest.approx(start) and out["band"][0][4] == pytest.approx(start + 8 / 24 * TAU)
    assert out["alpha"] == pytest.approx(0.1)       # dim
    assert out["inside"]["h"] == 22                  # at 01:00 the next one starts in 22 h; the arc wraps past now


# ---- 3. the token arc ------------------------------------------------------------------

def test_no_token_arc_and_no_share_without_a_limit():
    out = _core("""
      const draw = share => { calls.length = 0;
        core.phDrawAlfred(ctx, {g: G, w: 360, t: 1, pal: PAL, now: NOW, events: [], quiet: null, share});
        return arcs(3); };
      const strip = tokens => core.phHeader("alfred", {tokens}, NOW).strip.map(x => x[0]);
      console.log(JSON.stringify({none: core.phTokenShare(null), unset: core.phTokenShare({used: 9, limit: null}),
        half: core.phTokenShare({used: 150, limit: 300}), without: draw(null), withIt: draw(0.5),
        stripWithout: strip(null), stripWith: strip({used: 150, limit: 300})}));""")
    assert out["none"] is None and out["unset"] is None and out["half"] == 0.5
    assert out["without"] == []                                   # no track, no arc
    track, arc = out["withIt"]
    assert track[2] == pytest.approx(68 * 1.28) and arc[3] == pytest.approx(-math.pi / 2)
    assert arc[4] == pytest.approx(math.pi / 2)                   # half the limit is half the circle
    assert "tokens" not in out["stripWithout"] and "tokens" in out["stripWith"]


def test_the_mac_sends_tokens_only_when_a_limit_is_set(tmp_path, monkeypatch):
    monkeypatch.delenv("ESTATE_DAILY_TOKENS", raising=False)
    assert phone.home(tmp_path)["alfred"]["tokens"] is None      # the spec's 300M is never assumed
    monkeypatch.setenv("ESTATE_DAILY_TOKENS", "300_000_000")
    assert phone.home(tmp_path)["alfred"]["tokens"] == {"used": 0, "limit": 300_000_000}


# ---- 4. the radar -----------------------------------------------------------------------

def test_the_radar_puts_jobs_in_the_right_quarters_with_the_right_counts():
    out = _core(f"""
      const place = core.phRadarPlace({JOBS});
      const bpos = core.phDrawFox(ctx, {{g: [180, 300, 108], t: 1, pal: PAL, place, sweep: false, sel: 2}});
      console.log(JSON.stringify({{counts: place.counts, dots: place.dots.map(d => [d.id, d.sec, d.ring, d.fyi]),
                                  bpos, texts: texts(), sectors: core.PH_SECTORS, rings: core.PH_RINGS}}));""")
    assert out["sectors"] == ["BUILDING", "NEEDS YOU", "QUEUED", "SHIPPED"]
    assert out["counts"] == [1, 2, 2, 1]                           # the failed job is not on the radar
    dots = {d[0]: d[1:] for d in out["dots"]}
    assert set(dots) == {1, 2, 3, 4, 5, 6}                         # one dot per job
    assert dots[4][0] == 0 and dots[2][0] == 1 and dots[3][0] == 1 and dots[5][0] == 2 and dots[1][0] == 3
    # distance is urgency: needs you is now, a build is today, the queue today then this week, shipped later
    assert out["rings"][:3] == ["now", "today", "this week"]
    assert dots[2][1] == 0 and dots[3][1] == 0 and dots[4][1] == 1 and dots[5][1] == 1 and dots[6][1] == 2 and dots[1][1] == 3
    assert dots[4][2] is True and dots[1][2] is True and dots[2][2] is False   # building and shipped are FYI squares
    at = {b["id"]: (b["x"] - 180, b["y"] - 300) for b in out["bpos"]}
    assert at[4][0] > 0 and at[4][1] < 0       # building: top right
    assert at[2][0] > 0 and at[2][1] > 0       # needs you: bottom right
    assert at[5][0] < 0 and at[5][1] > 0       # queued: bottom left
    assert at[1][0] < 0 and at[1][1] < 0       # shipped: top left
    for label in ("BUILDING 1", "NEEDS YOU 2", "QUEUED 2", "SHIPPED 1"):
        assert label in out["texts"], label
    # the ring labels name the Shipped quarter's rings (Mr Nair, 2026-12-10)
    assert {"now", "today", "this week"} <= set(out["texts"])


def test_a_tap_on_a_dot_selects_that_job_in_the_card():
    tap = _body(JS, "phCoreTap")
    assert "PHV.bpos" in tap and "PH.sel = best.id" in tap and "phCard()" in tap
    assert "PHV.bpos = phDrawFox(" in JS
    card = _body(JS, "phCard")
    assert "pool.find(y => y.id === PH.sel)" in card


# ---- 5. the sweep -------------------------------------------------------------------------

def test_the_sweep_runs_only_while_a_job_is_building():
    out = _core(f"""
      const jobs = {JOBS}, idle = jobs.filter(j => j.status !== "building");
      const sweeps = (list, still) => {{ calls.length = 0;
        core.phDrawFox(ctx, {{g: [180, 300, 108], t: 1, pal: PAL, place: core.phRadarPlace(list),
                             sweep: core.phSweepOn(list), still}});
        return calls.filter(c => c[0] === "createConicGradient").length; }};
      console.log(JSON.stringify({{on: core.phSweepOn(jobs), off: core.phSweepOn(idle), none: core.phSweepOn([]),
        building: sweeps(jobs, false), idle: sweeps(idle, false), still: sweeps(jobs, true)}}));""")
    assert out["on"] is True and out["off"] is False and out["none"] is False
    assert out["building"] == 1 and out["idle"] == 0
    assert out["still"] == 0            # reduced motion: no sweep


# ---- 6. the header box ----------------------------------------------------------------------

def test_the_header_rows_come_from_fixture_data():
    out = _core(f"""
      const a = core.phHeader("alfred", {{events: {EVENTS}, approvals: 2, link: true, firstWordMs: 1800,
                                         tokens: {{used: 150, limit: 300}}}}, NOW);
      const bare = core.phHeader("alfred", {{events: [], approvals: 0, link: false}}, NOW);
      const f = core.phHeader("fox", {{jobs: {JOBS}, builders: {{busy: 1, max: 3}}, suite: {{passed: 3381, failed: 5}}}}, NOW);
      const idle = core.phHeader("fox", {{jobs: [{{id: 1, brief: "x", status: "live"}}]}}, NOW);
      console.log(JSON.stringify({{a, bare, f, idle}}));""")
    a, bare, f, idle = out["a"], out["bare"], out["f"], out["idle"]
    assert a["rows"] == [["NEXT", "Dentist 03:00, in 6 h 00 m"], ["NEEDS YOU", "2 approvals"]]
    # the event after the next where "1st word" was (2026-12-11)
    assert a["strip"] == [["time", "21:00"], ["link", "on"], ["then", "Priya 09:00"], ["tokens", "50%"]]
    assert a["dim"] == "NEXT 24 HOURS · 2 WAITING"
    # with no source a reading is left out, never invented
    assert bare["rows"] == [["NEXT", "nothing in 24 h"], ["NEEDS YOU", "nothing"]]
    assert bare["strip"] == [["time", "21:00"], ["link", "off"]]
    assert f["rows"] == [["BUILDING", "Gmail sorter rules, step 3"], ["NEEDS YOU", "2 decisions"]]
    assert f["strip"] == [["model", "Fable 5.2"], ["builders", "1/3"], ["tests", "3,381 ok, 5 fail"]]
    assert f["dim"] == "2 NEED YOU · SWEEP = BUILDING"
    assert idle["rows"][0] == ["BUILDING", "nothing, idle"] and idle["strip"] == []
    assert idle["dim"] == "0 NEED YOU · IDLE"


def test_the_app_draws_the_header_from_what_the_mac_sent():
    data, draw = _body(JS, "phHeaderData"), _body(JS, "phHeaderDraw")
    assert "phHeader(PH.face, phHeaderData(), new Date())" in draw
    assert "events: a.events" in data and "tokens: a.tokens" in data and "approvals: phCountFor(PH.face)" in data
    assert "jobs: f.jobs" in data and "builders: f.builders" in data and "suite: f.suite" in data
    assert "link: PH.link" in data and "PH_FIRST_STORE" in data
    home = _body(JS, "phHome")
    assert 'phApi("/phone/api/home")' in home and "PH.link = false" in home and "PH.link = true" in home
    # the first-word time is measured on the phone, at the first text and the first sound
    assert "if (!text) phFirstWord(sent);" in _body(JS, "phSend")
    assert "PHC.t0 = performance.now();" in _body(JS, "phCallSend")
    play = _body(JS, "phPlay")
    assert play.index("src.start();") < play.index("phFirstWord();")


def test_the_mac_sends_the_diary_the_board_and_the_counts(tmp_path, monkeypatch):
    monkeypatch.delenv("ESTATE_DAILY_TOKENS", raising=False)
    monkeypatch.delenv("ESTATE_WORKSHOP_DIR", raising=False)
    conn = connect(tmp_path)
    conn.executemany('INSERT INTO calendar_events (title, start, "end") VALUES (?, ?, ?)', [
        ("Dentist", "2026-12-11T10:00", "2026-12-11T11:00"),
        ("Last week", "2026-12-03T10:00", "2026-12-03T11:00"),
        ("Next week", "2026-12-17T10:00", "2026-12-17T11:00")])
    conn.commit()
    jobs.create(conn, "Gmail  sorter   rules")
    jobs.move(conn, 1, jobs.BUILDING)
    jobs.create(conn, "Queued one")
    conn.close()
    out = phone.home(tmp_path, now=datetime(2026, 12, 10, 21, 0))
    assert out["alfred"]["events"] == [{"title": "Dentist", "start": "2026-12-11T10:00", "end": "2026-12-11T11:00"}]
    assert out["alfred"]["quiet"] == {"from": 23, "to": 7}
    assert [(j["id"], j["brief"], j["status"]) for j in out["fox"]["jobs"]] == [
        (2, "Queued one", "queued"), (1, "Gmail sorter rules", "building")]
    assert {"steps", "model", "pr", "card"} <= set(out["fox"]["jobs"][0])
    assert out["fox"]["builders"] is None and out["fox"]["suite"] is None   # no source: hidden

    (tmp_path / "self").mkdir()
    (tmp_path / "self" / "scoreboard.json").write_text(json.dumps({"run": {"passed": 3381, "failed": 5}}))
    shop = tmp_path / "shop"
    (tmp_path / "shop-pool" / "writer-a").mkdir(parents=True)
    monkeypatch.setenv("ESTATE_WORKSHOP_DIR", str(shop))
    out = phone.home(tmp_path, now=datetime(2026, 12, 10, 21, 0))
    assert out["fox"]["suite"] == {"passed": 3381, "failed": 5}
    assert out["fox"]["builders"] == {"busy": 1, "max": 3}


def test_a_source_that_fails_is_left_out_and_the_rest_still_draws(tmp_path, monkeypatch):
    """A broken scoreboard, pool or database never turns the home screen into a 500."""
    def broken(*args, **kwargs):
        raise OSError("unreadable")

    monkeypatch.setattr(phone, "_builders", broken)
    monkeypatch.setattr(phone, "_suite", broken)
    monkeypatch.setattr(phone, "_google_events", broken)
    (tmp_path / "state.db").write_text("not a database")
    out = phone.home(tmp_path, now=datetime(2026, 12, 10, 21, 0))
    assert out["alfred"]["events"] == [] and out["fox"]["jobs"] == []
    assert out["fox"]["builders"] is None and out["fox"]["suite"] is None
    assert out["alfred"]["quiet"] == {"from": 23, "to": 7}


def test_google_events_are_read_from_the_tools_lines_and_a_failure_is_not_kept(tmp_path, monkeypatch):
    from estate.tools import google_calendar

    calls = []
    answers = ["Google Calendar unavailable: offline",
               "Stand-up | notes | 2026-12-11T09:30:00+00:00\nHoliday | 2026-12-11\n"]

    def lines(home, start, end, limit=40):
        calls.append((start, end))
        return answers[min(len(calls), 2) - 1]

    monkeypatch.setattr(google_calendar, "is_connected", lambda home: True)
    monkeypatch.setattr(google_calendar, "list_google_events", lines)
    monkeypatch.setattr(phone, "_google", {"at": 0.0, "home": "", "events": []})
    monkeypatch.setattr(phone, "GOOGLE_RETRY", 0)   # so a failure is asked again at once
    now = datetime(2026, 12, 10, 21, 0)
    assert phone._google_events(tmp_path, now) == []
    got = phone._google_events(tmp_path, now)      # the failure was not kept
    assert got == [{"title": "Stand-up | notes", "start": "2026-12-11T09:30:00+00:00", "end": ""}]
    assert phone._google_events(tmp_path, now) == got and len(calls) == 2   # a good read is kept
    assert calls[0] == ("2026-12-10", "2026-12-11")
    monkeypatch.setattr(google_calendar, "is_connected", lambda home: False)
    assert phone._google_events(tmp_path, now) == []   # signed out: Google is never asked


def test_home_reads_and_writes_nothing(tmp_path):
    """A fresh home has no state.db, and asking for the home screen makes none."""
    out = phone.home(tmp_path)
    assert out["alfred"]["events"] == [] and out["fox"]["jobs"] == []
    assert list(tmp_path.iterdir()) == []
    assert "mode=ro" in _py_body("home")


def _py_body(name: str) -> str:
    src = (phone.APP.parent.parent / "phone.py").read_text(encoding="utf-8")
    body = src[src.index(f"\ndef {name}("):]
    return body[:body.index("\n\n\n")]


# ---- 7. the log: both speakers 17 px ---------------------------------------------------------

def test_both_message_sizes_are_17_px():
    root = dict(_rules(CSS))[":root"]
    assert re.search(r"--ph-fs-msg:\s*17px", root)
    sized = [(sel, body) for sel, body in _rules(CSS) if ".ph-text" in sel and "font-size" in body]
    assert [sel for sel, _ in sized] == [".ph-text"]              # one rule, whoever wrote the line
    assert "font-size:var(--ph-fs-msg)" in sized[0][1] and "font-weight:400" in sized[0][1]
    # no rule sizes a message by its speaker; only the label's colour differs
    for sel, body in _rules(CSS):
        if "ph-from-" in sel:
            assert sel == ".ph-from-agent .ph-who" and body.strip() == "color:var(--ph-acct)", sel
    entry = _body(JS, "phEntry")
    assert entry.count('<p class="ph-text">') == 1 and "ph-from-${mine" in entry
    assert '<time class="ph-time"' in entry and '<b class="ph-who">' in entry   # time, label, text
    assert 'placeholder = `Type to ${name}`' in _body(JS, "phFace")
    form = HTML[HTML.index('<form id="ph-form"'):]
    form = form[:form.index("</form>")]
    assert "&gt;" in form and 'placeholder="Type to Alfred"' in form and ">Send</button>" in form


# ---- 8. colours: the token block only ---------------------------------------------------------

COLOUR = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def test_no_colour_literals_outside_the_phones_token_block():
    for name, text in (("index.html", HTML), ("phone.js", JS), ("core.js", CORE_JS)):
        assert not COLOUR.search(text), f"{name} has a colour literal"
    blocks = [(sel, body) for sel, body in _rules(CSS) if COLOUR.search(body)]
    assert [sel for sel, _ in blocks] == [":root"], [sel for sel, _ in blocks]
    root = blocks[0][1]
    # Alfred is green, never red; Fox is drafting blue; both from the approved tokens
    for token in ("--ph-a-acc:#0f8545", "--ph-a-ground:#020d08", "--ph-a-on:#e9fff3", "--ph-a-ink:#e9fff3",
                  "--ph-a-dim:#8fbfa3", "--ph-f-acc:#2b74c0", "--ph-f-ground:#091a2b", "--ph-f-on:#eef6fc",
                  "--ph-f-ink:#eef6fc", "--ph-f-dim:#a7c3d8", "--ph-grid-major:60px", "--ph-grid-minor:12px"):
        assert token in root, token
    assert "var(--bad)" not in CSS and "--ph-red" not in CSS
    # the canvas reads its colours from the tokens
    assert 'v("--ph-acct")' in _body(JS, "phPalette")   # the cores glow in the lighter shade and "getComputedStyle(document.body)" in _body(JS, "phPalette")


def test_one_skeleton_with_two_palettes_and_three_states():
    rules = dict(_rules(CSS))
    assert "--ph-acc:var(--ph-a-acc)" in rules['body[data-agent="alfred"]']
    assert "--ph-acc:var(--ph-f-acc)" in rules['body[data-agent="fox"]']
    assert "repeating-linear-gradient" in rules['body[data-agent="alfred"] .ph-app']       # scanlines
    assert "var(--ph-dotgrid)" in rules['body[data-agent="alfred"] .ph-app']               # dot grid
    fox = rules['body[data-agent="fox"] .ph-app']
    assert fox.count("var(--ph-grid-major)") == 4 and fox.count("var(--ph-grid-minor)") == 4
    for state in ("home", "call", "chat"):
        assert f'body[data-s="{state}"] .ph-l-{state}' in CSS and f"ph-l-{state}" in HTML
    assert HTML.count('id="ph-card"') == 1 and HTML.count("<canvas") == 1    # one card, one canvas, both agents
    top = HTML[HTML.index('<header class="ph-top">'):HTML.index("</header>")]
    assert top.index('id="ph-wm"') < top.index('class="ph-seg"')              # wordmark left, switch right
    assert re.findall(r'data-face="(\w+)"', top) == ["estate", "alfred", "fox", "donna", "gordon"]   # decisions 0132, 0124, 0161
    face = _body(JS, "phFace")
    assert "document.body.dataset.agent = PH.face" in face and "if (wipe) phWipe();" in face
    assert "location.reload" not in JS
    assert "ph-wipe var(--ph-wipe)" in CSS and re.search(r"--ph-wipe:\s*\.55s", rules[":root"])
    for face_name, token in (("display", "Michroma"), ("sans", "Chakra Petch"), ("mono", "Share Tech Mono")):
        assert re.search(rf'--face-{face_name}:"{token}",\s*"[^"]+",', rules[":root"]), face_name   # with a fallback


# ---- 9. the orb and the real audio --------------------------------------------------------------

def test_the_call_feeds_two_analysers():
    taps = _body(JS, "phTaps")
    assert "ctx.createAnalyser()" in taps and "an.fftSize = 512" in taps
    assert 'for (const name of ["voice", "mic"])' in taps
    assert "sink.gain.value = 0" in taps and "an.connect(sink)" in taps     # pulled, and silent
    assert "catch (e){ PHA.voice = PHA.mic = null; }" in taps               # a failure never ends the call
    assert "phTaps(ctx);" in _body(JS, "phCallOpen")
    play = _body(JS, "phPlay")
    assert "src.connect(ctx.destination);" in play and "if (PHA.voice) src.connect(PHA.voice);" in play
    assert "phLightWords(buf.duration);" in play
    assert "PHC.src.connect(PHA.mic)" in _body(JS, "phTapMic")
    assert "phTapMic();" in _body(JS, "phReopen")                           # the mic's source is made again
    listen = _body(JS, "phListen")
    assert "phLevelsOf(PHA.time, PHA.freq, PHC.ctx.sampleRate)" in listen and "phOnset(PHA.onset" in listen
    assert "PHC.heard > 0 && !PHC.muted && !PHC.released" in listen         # the ring only while he speaks


def test_levels_onsets_and_word_timing_as_numbers():
    out = _core("""
      const rate = 48000, n = 512, tone = hz => Uint8Array.from({length: n}, (_, i) => 128 + 100 * Math.sin(2 * Math.PI * hz * i / rate));
      const bins = hz => { const f = new Uint8Array(256); f[Math.round(hz / (rate / n))] = 255; return f; };
      const quiet = core.phLevelsOf(new Uint8Array(n).fill(128), new Uint8Array(256), rate);
      const low = core.phLevelsOf(tone(200), bins(200), rate), hiss = core.phLevelsOf(tone(5000), bins(5000), rate);
      const st = {hist: [], last: -1000};
      const steady = [0, 10, 20, 30].map(ms => core.phOnset(st, 0.5, ms));
      const st2 = {hist: [], last: -1000};
      const jump = [[0, 0.05], [16, 0.06], [32, 0.5], [48, 0.52], [64, 0.9]].map(([ms, l]) => core.phOnset(st2, l, ms));
      console.log(JSON.stringify({quiet, low, hiss, steady, jump, up: core.phSmooth(0, 1), down: core.phSmooth(1, 0),
        stress: ["Master", "it", "tomorrow"].map(core.phWordStress),
        times: core.phWordTimes(["Done.", "It", "is", "waiting."], 2)}));""")
    assert out["quiet"] == {"loud": 0, "low": 0, "high": 0}                  # a pause stays still
    assert out["low"]["loud"] > 0.5 and out["low"]["low"] > 0 and out["low"]["high"] == 0
    assert out["hiss"]["high"] > 0 and out["hiss"]["low"] == 0               # hissy sounds are the high band
    assert out["steady"] == [0, 0, 0, 0]                                     # steady sound sends no ripple
    assert out["jump"][2] > 0 and out["jump"][0] == 0 and out["jump"][3] == 0   # a rise does, once
    assert out["up"] == pytest.approx(0.35) and out["down"] == pytest.approx(0.85)
    assert out["stress"] == [1, 0.6, 1]
    times = out["times"]
    assert times[0] == 0 and times == sorted(times) and times[-1] < 2
    assert times[1] - times[0] > times[2] - times[1]                         # the full stop leaves a pause


def test_the_orb_keeps_the_mockups_mapping():
    orb = CORE_JS[CORE_JS.index("function phDrawAlfred("):CORE_JS.index("function phDrawFox(")]
    assert "(a * 0.38 * wL + H * 0.4 * wH)" in orb       # loud and low swell the middle, hiss the poles
    assert "H * wH * 0.5" in orb                           # and brightens them
    assert "on * 0.22 * Math.exp(" in orb and "Math.exp(-age * 4)" in orb   # the ripple, decaying
    assert "0.03 * Math.sin(t * 1.5)" in orb               # silence: the slow breath
    assert "o.mic * 0.12" in orb                           # the owner's voice: the white edge ring
    words = _body(JS, "phLightWords")
    assert "phWordTimes(words, seconds)" in words and "PHV.ripple = {t0: performance.now(), st: phWordStress(words[i])}" in words
    assert 'classList.add("ph-on")' in words


def test_one_loop_capped_and_still_under_reduced_motion():
    assert JS.count("requestAnimationFrame(phFrame)") == 2      # the loop and its start: one loop
    assert "if (now - PHV.last < (PHC.on ? 14 : 28)) return;" in _body(JS, "phFrame")   # 60 on a call, 30 otherwise
    loop = _body(JS, "phLoop")
    assert "if (document.hidden) return;" in loop and "if (PH_REDUCE) return phRepaint();" in loop
    assert "phLoop();" in JS[JS.index('addEventListener("visibilitychange"'):]
    assert "Math.min(2, window.devicePixelRatio || 1)" in _body(JS, "phPaint")
    assert "if (PH_REDUCE || !(seconds > 0)){ spans.forEach(s => s.classList.add(\"ph-on\")); return; }" in JS
    assert "if (PH_REDUCE) return;" in _body(JS, "phWipe")
    reduced = CSS[CSS.index("prefers-reduced-motion"):]
    assert "animation:none !important" in reduced and "transition:none !important" in reduced


# ---- 10. the card writes through the old routes only ----------------------------------------------

def test_the_card_adds_no_new_write_path():
    paths = set(re.findall(r'"(/phone/api/[a-z/]+)"', JS)) | set(re.findall(r"`(/phone/api/[a-z/]+)", JS))
    assert paths == {"/phone/api/chat", "/phone/api/approvals", "/phone/api/approvals/", "/phone/api/history",
                     "/phone/api/fox", "/phone/api/home", "/phone/api/voice", "/phone/api/voice/stream",
                     "/phone/api/voice/speak", "/phone/api/call/narrate", "/phone/api/call/greeting",
                     "/phone/api/call/verdict", "/phone/api/estate"}
    assert 'phApi("/phone/api/home")' in JS                       # no body: a GET
    assert "phApi(`/phone/api/approvals/${id}/${verb}`, blocked ? {reason, override: true} : {reason})" in _body(JS, "phVerdict")
    card = _body(JS, "phCard")
    assert 'data-act="decline" data-id="${id}"' in card and 'data-act="approve" data-id="${id}"' in card
    assert 'data-act="next"' in card
    assert 'box.classList.add("ph-swipe")' in card                # swipe to approve stays
    assert "phVerdict(Number(card.dataset.id), verb)" in _body(JS, "phSwipeEnd")
    # a merge card is an approval row: its Approve is the owner's ship, and only while it is pending
    merge = _body(JS, "phMergeId")
    assert 'job.status !== "awaiting_mr"' in merge and 'phPendingFor("fox").some(r => r.id === job.card)' in merge
    assert "Approve is your ship." in _body(JS, "phJobCard")


# ---- 11. what went --------------------------------------------------------------------------------

def test_what_the_round_three_notes_say_went_has_gone():
    for name, text in (("index.html", HTML), ("phone.js", JS), ("core.js", CORE_JS), ("phone.css", CSS)):
        for gone in ("R112", "R118", "ph-titleblock", "ph-dimline", "ph-tb-bench", "ph-bench", "phCoreSvg",
                     "ph-spin", "ph-tabs", 'data-tab="fox"', "ph-picker", "crosshair", "viewfinder"):
            assert gone not in text, f"{gone} is still in {name}"
        assert not re.search(r"\bbench\b", text, re.IGNORECASE), f"bench is still in {name}"
        assert not re.search(r"\bDIA\b", text), f"DIA is still in {name}"
    # what stays: files, log, the typed line, forget key, and both call routes
    menu = HTML[HTML.index('<nav class="ph-menu"'):HTML.index("</nav>")]
    assert re.findall(r'data-tab="(\w+)"', menu) == ["chat", "builds", "files", "log"] and 'data-act="forget"' in menu
    assert 'id="ph-files"' in HTML and 'id="ph-log"' in HTML
    assert 'data-route="speaker"' in HTML and 'data-route="handset"' in HTML


def test_a_dial_label_too_wide_for_its_side_goes_on_two_lines():
    """Found in the first browser run (2026-12-10): "Priya 16:00" on the left
    of a 375-wide phone was pushed back across the ring. Now the name sits
    over the time; a label with room stays on one line."""
    out = _core("""
      const ev = core.phDialEvents([{title: "Priya", start: "2026-12-11T15:00", end: "2026-12-11T15:30"},
                                    {title: "Gym", start: "2026-12-11T09:00", end: "2026-12-11T10:00"}], NOW.getTime());
      core.phDrawAlfred(ctx, {g: G, w: 360, t: 1, pal: PAL, now: NOW, events: ev, quiet: null, share: null});
      console.log(JSON.stringify(texts()));""")
    assert "Priya" in out and "15:00" in out and "Priya 15:00" not in out
    assert "Gym 09:00" in out   # the bottom of the dial: room for one line


def test_shipped_jobs_sit_by_how_long_ago_they_shipped():
    """Mr Nair, 2026-12-10: he ships a lot, so now / today / this week belong to Shipped."""
    now = "Date.parse('2026-12-10T12:00:00Z')"
    out = _core(f"""
      const at = h => new Date(Date.parse('2026-12-10T12:00:00Z') - h * 3600e3).toISOString();
      const jobs = [{{id: 1, status: "live", updated_at: at(0.5)}}, {{id: 2, status: "live", updated_at: at(5)}},
                    {{id: 3, status: "live", updated_at: at(50)}}, {{id: 4, status: "live", updated_at: at(400)}}];
      const place = core.phRadarPlace(jobs, {now});
      console.log(JSON.stringify({{counts: place.counts, rings: place.dots.map(d => [d.id, d.ring])}}));""")
    assert out["counts"][3] == 4                       # every shipped job is counted
    assert out["rings"] == [[1, 1], [2, 2], [3, 3]]    # now, today, this week; older is not drawn


def test_alfreds_orb_always_glows():
    """Mr Nair, 2026-12-10: "make it glow remember that". At rest the orb glows
    as it does on a call; no change may dim it below that."""
    import re as _re
    m = _re.search(r"const rest = ([0-9.]+) \+", _body(CORE_JS, "phDrawAlfred"))
    assert m and float(m.group(1)) >= 0.5


def test_round4_sizes_bigger_cores_spaced_dots_small_stop():
    """Mr Nair, 2026-12-11: a bigger orb and sonar, the orb's dots spaced out,
    a smaller Stop talking button."""
    import re as _re
    phone_js = (phone.APP / "phone.js").read_text(encoding="utf-8")
    fox, alfred = map(float, _re.search(r"size \* \(fox \? ([0-9.]+) : ([0-9.]+)\)", phone_js).groups())
    assert fox >= 0.43 and alfred >= 0.29
    assert int(_re.search(r"const PH_ORB_DOTS = (\d+);", CORE_JS).group(1)) <= 200
    css = (phone.APP / "phone.css").read_text(encoding="utf-8")
    assert "--ph-stop-h:34px" in css and ".ph-stop{flex:0 0 auto" in css
    assert 'class="ph-b ph-fill ph-cut ph-stop"' in (phone.APP / "index.html").read_text(encoding="utf-8")


def test_a_file_card_shortens_links_and_drops_the_page_marker():
    out = _core(_body(JS, "phTidy") + "\n}" + """
console.log(JSON.stringify(phTidy('approved: Page https://www.manchestereveningnews.co.uk/sport/football/football-news/man-united-live-glazer-takeover-35034845 (read via direct fetch), characters 1 to 5000 of 16894. <<<BEGIN DATA from web page. secret')));""")
    assert out == "approved: Page manchestereveningnews.co.uk/sport/football/footba... (read via direct fetch), characters 1 to 5000 of 16894."
    css = (phone.APP / "phone.css").read_text(encoding="utf-8")
    assert ".ph-file,.ph-file *,.ph-card,.ph-card *{min-width:0;overflow-wrap:anywhere}" in css
    # job 98: a build card's line moved into phFileLead, which phFileCard calls
    assert "phEsc(phTidy(r.summary || r.tool))" in _body(JS, "phFileLead")
    assert "phFileLead(r)" in _body(JS, "phFileCard")


def test_job_cards_carry_a_title_not_the_raw_brief():
    out = _core("""console.log(JSON.stringify([
      core.phJobTitle({brief: "The Estate web dashboard, step 2 of 7: Command, the landing page. Mr Nair approved it."}),
      core.phJobTitle({brief: "Build the phone app redesign, round 3. Mr Nair approved it on 2026-12-10."}),
      core.phJobTitle({brief: "Memory: check, then build three things. Mr Nair asked."})]));""")
    assert out == ["Estate step 2: Command", "Phone app redesign, round 3", "Memory: check, then build three t..."]


def test_a_fox_job_card_opens_to_the_whole_job():
    card, full = _body(JS, "phJobCard"), _body(JS, "phJobFull")
    assert "phEsc(phJobTitle(j))" in card and 'data-act="expand"' in card and "(open ? phJobFull(j) : \"\")" in card
    for label in ("Stage", "Model", "Steps", "Pull request", "Last change"):
        assert f'"{label}"' in full
    assert '<p class="ph-job-brief">${phEsc(j.brief)}</p>' in full
    assert 'act === "expand") phExpand();' in JS and "PH.openJob === dot.job.id ? null : dot.job.id" in _body(JS, "phExpand")
    css = (phone.APP / "phone.css").read_text(encoding="utf-8")
    assert ".ph-job-brief{max-height:var(--ph-job-max);overflow-y:auto" in css
