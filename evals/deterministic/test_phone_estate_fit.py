"""The Estate hologram fits the part of the page you can see (decision 0231).

The holo box stops at the top of the closed chat sheet, and the ring is centred
in it and fills its tighter side. The geometry runs in node (skipped where node
is not installed); the CSS check always runs."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from estate.ops import phone

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
SOURCES = [phone.APP / "estate.js", phone.APP / "holo.js"]
TABS = 0.16          # where the tabs end, as a share of the screen (the owner's screenshot)
SAFE = 34            # the iPhone's home-indicator strip, in CSS pixels
VIEWPORTS = [(390, 844), (430, 932)]


def _token(name: str) -> float:
    return float(re.search(rf"--{name}:(\d+(?:\.\d+)?)px", CSS).group(1))


def _box(vw: int, vh: int) -> tuple[float, float]:
    """The visible box: under the tabs and status line, above the closed chat sheet."""
    top = vh * TABS + _token("ph-est-head")
    bottom = vh - SAFE - _token("ph-est-peek") - _token("ph-est-sheet")
    return float(vw), bottom - top


def _run(w: float, h: float):
    src = "\n".join(p.read_text(encoding="utf-8") for p in SOURCES)
    body = """
      const rec = [];
      const g = new Proxy({}, {
        get(t, k) {
          if (k in t) return t[k];
          if (k === 'measureText') return s => ({width: String(s).length * 7});
          if (k === 'createRadialGradient') return () => ({addColorStop() {}});
          if (k === 'fillRect') return (x, y, w, h) => rec.push([x, y, w, h]);
          return () => {};
        },
        set(t, k, v) { t[k] = v; return true; },
      });
      const sim = m.phEstSim(() => 0.5);
      const K = m.phHoloKit(g, {w: W, h: H, yaw: 0.4, pal: {}, sim});
      const ring = [];
      for (let i = 0; i < 72; i++) { const a = i / 72 * Math.PI * 2;
        ring.push(K.P(7.75 * Math.cos(a), 0, m.PH_EST_ZC + 7.75 * Math.sin(a))); }
      const xs = ring.map(p => p[0]), ys = ring.map(p => p[1]);
      m.phDrawEstate(g, {w: W, h: H, t: 0, yaw: 0.4, pal: {}, grounds: {}, sim, still: true});
      return {x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys), rects: rec};
    """
    script = (f"globalThis.Path2D = class {{}};"
              f"const W = {w}, H = {h};"
              f"const m = new Function({json.dumps(src)} + '; return {{phHoloKit, phDrawEstate, phEstSim, PH_EST_ZC}};')();"
              f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_holo_box_stops_at_the_closed_chat_sheet():
    rule = re.search(r"\.ph-est-holo\{[^}]*\}", CSS).group(0)
    assert "inset:0" not in rule
    assert "top:var(--ph-est-head)" in rule
    assert "bottom:calc(var(--ph-est-peek) + var(--ph-est-sheet))" in rule
    assert re.search(r"--ph-est-head:\d+px", CSS)
    # opening the sheet moves the sheet, never the box
    assert not re.search(r"\.ph-est-open[^{]*\.ph-est-holo", CSS)


@needs_node
@pytest.mark.parametrize("vw,vh", VIEWPORTS)
def test_the_ring_is_centred_in_the_visible_box_and_fills_it(vw, vh):
    w, h = _box(vw, vh)
    got = _run(w, h)
    cx, cy = (got["x0"] + got["x1"]) / 2, (got["y0"] + got["y1"]) / 2
    assert abs(cx - w / 2) <= 0.05 * w
    assert abs(cy - h / 2) <= 0.05 * h
    fill = max((got["x1"] - got["x0"]) / w, (got["y1"] - got["y0"]) / h)
    assert fill >= 0.85
    assert got["x0"] >= 0 and got["x1"] <= w and got["y0"] >= 0 and got["y1"] <= h


@needs_node
@pytest.mark.parametrize("vw,vh", VIEWPORTS)
def test_every_label_stays_inside_the_canvas(vw, vh):
    w, h = _box(vw, vh)
    rects = _run(w, h)["rects"]
    assert rects
    for x, y, rw, rh in rects:
        assert x >= 0 and y >= 0 and x + rw <= w and y + rh <= h
