"""DETERMINISTIC EVAL: Donna's and Gordon's call faces (decision 0210).

On a call each draws a core on the shared canvas, and every motion is driven
by the call's real audio: the spectrum (phBands), loudness, onsets, a pause
(phBlink), the call state and the owner's mic.

Node runs the drawing against a canvas that records what was drawn; those
tests skip where node is not installed. The static checks need no node.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

from estate.ops import phone

CORE = phone.APP / "core.js"
CORE_JS = CORE.read_text(encoding="utf-8")
JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
DONNA_CSS = (phone.APP / "donna.css").read_text(encoding="utf-8")
NODE = shutil.which("node")

# A canvas that records every call with the pen's colour, width and alpha at that moment.
RECORDER = """
const calls = [];
const ctx = new Proxy({}, {
  get(t, k){
    if (k in t) return t[k];
    if (k === "measureText") return s => ({width: String(s).length * 6});
    if (k === "createRadialGradient") return () => ({addColorStop(){}});
    return (...a) => { calls.push({k: String(k), lw: t.lineWidth, al: t.globalAlpha, ss: t.strokeStyle, fs: t.fillStyle, a}); };
  },
  set(t, k, v){ t[k] = v; return true; },
});
const PAL = {acc: "ACC", ink: "INK", white: "WHITE", ground: "GROUND", mono: "monospace"};
const G = [180, 300, 100];
const zeros = Array(12).fill(0), full = Array(12).fill(1);
const run = (fn, o) => { calls.length = 0; core[fn](ctx, Object.assign({g: G, t: 1, pal: PAL, bands: zeros, loud: 0, mic: 0}, o)); return calls.slice(); };
const strokes = cs => cs.filter(c => c.k === "stroke");
"""


def _core(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    src = f"const core = require({json.dumps(str(CORE))});\n{RECORDER}\n{script}"
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True, timeout=30,
                         env={**os.environ, "TZ": "Asia/Singapore"})
    return json.loads(out.stdout.strip().splitlines()[-1])


# ---- no node: the files ------------------------------------------------------------

def test_the_canvas_shows_on_their_call_screen_and_stays_hidden_on_their_pages():
    rule = re.search(r'([^{}\n]*\.ph-canvas[^{}]*)\{display:none\}', DONNA_CSS).group(1)
    for agent in ("donna", "gordon"):
        assert f'body[data-agent="{agent}"]:not([data-s="call"]) .ph-canvas' in rule
    assert not re.search(r'body\[data-agent="(donna|gordon)"\] \.ph-canvas\{display:none', DONNA_CSS)


def test_phpaint_draws_the_peer_faces_and_keeps_their_pages_blank():
    paint = JS[JS.index("function phPaint("):]
    paint = paint[:paint.index("\n}\n")]
    assert "phDrawDonna" in paint and "phDrawGordon" in paint and "phDrawFox" in paint and "phDrawAlfred" in paint
    assert 's !== "call"' in paint            # nothing is drawn on their own pages
    assert 'phEl("ph-core").dataset.state' in paint   # the call state reaches the draw


def test_the_listener_keeps_a_smoothed_spectrum_and_a_pause_blink():
    listen = JS[JS.index("function phListen("):]
    listen = listen[:listen.index("\n}\n")]
    assert "phBands(PHA.freq" in listen and "PHV.bands" in listen and "phBlink(PHV.blinkSt" in listen


def test_core_js_has_no_colour_literal_and_stays_inside_the_size_rules():
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", CORE_JS)
    assert len(CORE_JS.splitlines()) < 800
    mine = ("phBands", "phBlink", "phMicRing", "phAlmond", "phDrawDonna", "phShield", "phDrawGordon")
    for m in re.finditer(r"^function (\w+)\(", CORE_JS, re.MULTILINE):
        if m.group(1) not in mine:
            continue
        body = CORE_JS[m.start():]
        assert body[:body.index("\n}\n")].count("\n") < 80, m.group(1)


# ---- node: the audio maps ----------------------------------------------------------

def test_phbands_maps_a_known_spectrum_to_the_right_bands():
    out = _core("""
      const rate = 16000, freq = new Uint8Array(512);      // 15.625 Hz a bin
      const at = hz => Math.round(hz / 15.625);
      for (let i = at(100); i <= at(110); i++) freq[i] = 255;     // low
      for (let i = at(5000); i <= at(5400); i++) freq[i] = 255;   // high
      console.log(JSON.stringify({b: core.phBands(freq, rate, 12), z: core.phBands(new Uint8Array(512), rate, 12)}));""")
    b = out["b"]
    assert len(b) == 12 and all(0 <= v <= 1 for v in b) and set(out["z"]) == {0}
    assert b[0] > 0.2 and b.index(max(b[4:])) >= 9          # 100 Hz in the first band, 5 kHz near the top
    assert max(b[2:8]) == 0                                  # nothing between


def test_a_blink_follows_speech_into_a_pause_and_never_a_timer():
    out = _core("""
      const st = {was: false, t0: -1e9}, shut = [];
      for (let ms = 0; ms < 3000; ms += 50) shut.push(core.phBlink(st, 0.0, ms));           // silence from the start
      const idle = Math.max(...shut), st2 = {was: false, t0: -1e9};
      core.phBlink(st2, 0.5, 0);                                                              // speaking
      const during = core.phBlink(st2, 0.4, 100);
      core.phBlink(st2, 0.0, 200);                                                            // the pause begins
      const mid = core.phBlink(st2, 0.0, 320), after = core.phBlink(st2, 0.0, 600);
      console.log(JSON.stringify({idle, during, mid, after}));""")
    assert out["idle"] == 0 and out["during"] == 0
    assert out["mid"] > 0.9 and out["after"] == 0


# ---- node: Donna's eye -------------------------------------------------------------

def test_donnas_fibres_brighten_and_the_pupil_widens_with_her_voice():
    out = _core("""
      const alpha = cs => cs.filter(c => c.k === "stroke" && c.ss === "INK" && c.lw === 1).reduce((s, c) => s + c.al, 0);
      const slit = cs => { const q = cs.filter(c => c.k === "quadraticCurveTo")[0].a; return q[0] - G[0]; };
      const quiet = run("phDrawDonna", {}), loud = run("phDrawDonna", {loud: 0.9, bands: full});
      console.log(JSON.stringify({qa: alpha(quiet), la: alpha(loud), qw: slit(quiet), lw: slit(loud)}));""")
    assert out["la"] > out["qa"] * 2
    assert out["lw"] > out["qw"] * 2


def test_each_fibre_follows_its_own_band():
    out = _core("""
      const alpha = cs => cs.filter(c => c.k === "stroke" && c.lw === 1).map(c => c.al);
      const low = run("phDrawDonna", {bands: full.map((_, i) => i < 3 ? 1 : 0)});
      const high = run("phDrawDonna", {bands: full.map((_, i) => i > 8 ? 1 : 0)});
      console.log(JSON.stringify({low: alpha(low), high: alpha(high)}));""")
    assert out["low"] != out["high"] and sum(out["low"]) > 0


def test_donnas_lid_shuts_on_a_blink_and_the_ring_is_the_owners_voice_only():
    out = _core("""
      const top = cs => Math.min(...cs.filter(c => c.k === "bezierCurveTo").map(c => c.a[1]));
      const open = run("phDrawDonna", {blink: 0}), shut = run("phDrawDonna", {blink: 1});
      const white = cs => strokes(cs).filter(c => c.ss === "WHITE").length;
      const hear = run("phDrawDonna", {mic: 0.5}), mute = run("phDrawDonna", {mic: 0});
      console.log(JSON.stringify({open: top(open), shut: top(shut), cy: G[1], hear: white(hear), mute: white(mute)}));""")
    assert out["cy"] - out["open"] > 4 * (out["cy"] - out["shut"])      # the lid closes to a line
    assert out["hear"] == 1 and out["mute"] == 0


# ---- node: Gordon's sight ----------------------------------------------------------

def test_gordons_segments_light_with_his_speech_one_band_each():
    out = _core("""
      const segs = cs => cs.filter(c => c.k === "arc" && Math.abs(c.lw - G[2] * 0.16) < 1e-6).map(c => c.al);
      const quiet = segs(run("phDrawGordon", {})), loud = segs(run("phDrawGordon", {bands: full}));
      const one = segs(run("phDrawGordon", {bands: full.map((_, i) => i === 4 ? 1 : 0)}));
      console.log(JSON.stringify({quiet, loud, one}));""")
    assert len(out["quiet"]) == 12
    assert sum(out["loud"]) > sum(out["quiet"]) * 3
    assert out["one"].index(max(out["one"])) == 4 and sorted(out["one"])[-2] < 0.2


def test_the_scan_turns_only_while_he_is_thinking():
    out = _core("""
      const sweep = cs => cs.filter(c => c.k === "arc" && c.lw === 3).length;
      const r = s => sweep(run("phDrawGordon", {state: s}));
      const moved = (a, b) => JSON.stringify(run("phDrawGordon", {state: "thinking", t: a})) !== JSON.stringify(run("phDrawGordon", {state: "thinking", t: b}));
      console.log(JSON.stringify({thinking: r("thinking"), listening: r("listening"), speaking: r("speaking"), idle: r("idle"),
        still: sweep(run("phDrawGordon", {state: "thinking", still: true})), moved: moved(1, 1.5)}));""")
    assert out["thinking"] > 0 and out["moved"]
    assert out["listening"] == out["speaking"] == out["idle"] == out["still"] == 0


def test_the_crosshair_opens_with_loudness_and_settles_on_a_pause():
    out = _core("""
      const gap = cs => Math.min(...cs.filter(c => c.k === "moveTo" && c.lw === 1.5 && c.a[1] === G[1]).map(c => Math.abs(c.a[0] - G[0])));
      console.log(JSON.stringify({quiet: gap(run("phDrawGordon", {loud: 0})), loud: gap(run("phDrawGordon", {loud: 1})), r: G[2]}));""")
    assert out["loud"] > out["quiet"] * 4 and out["quiet"] < out["r"] * 0.1


def test_gordons_white_ring_is_the_owners_voice_only():
    out = _core("""
      const white = cs => strokes(cs).filter(c => c.ss === "WHITE").length;
      console.log(JSON.stringify({hear: white(run("phDrawGordon", {mic: 0.5})), mute: white(run("phDrawGordon", {mic: 0.01})),
        none: white(run("phDrawGordon", {bands: full, loud: 1, state: "thinking"}))}));""")
    assert out["hear"] == 1 and out["mute"] == 0 and out["none"] == 0


def test_both_draws_are_exported_and_phpaint_picks_by_face():
    out = _core("""console.log(JSON.stringify({ok: typeof core.phDrawDonna === "function" && typeof core.phDrawGordon === "function"}));""")
    assert out["ok"]
    paint = JS[JS.index("function phPaint("):]
    paint = paint[:paint.index("\n}\n")]
    assert 'PH.face === "donna" ? phDrawDonna : phDrawGordon' in paint
