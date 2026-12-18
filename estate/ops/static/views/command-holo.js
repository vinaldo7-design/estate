// The Estate, live, drawn with the phone's hologram (decision 0161; the owner,
// 12 Dec: the website shows the same Estate as the phone). A classic script
// loaded after command-estate.js; command.js calls its cmdHoloMount and
// cmdHoloSet in place of the old wireframe's when it is loaded. It draws with /phone/holo.js and /phone/estate.js.
// Colours are the phone's --ph-est-* tokens, read from /phone/phone.css and
// set on the panel, so this file holds no colour of its own.

const CMD_HOLO = {canvas: null, frame: 0, yaw: 0.5, last: 0, sim: null, drag: null, agents: {}, grounds: {}, pal: null};
const CMD_HOLO_SPIN = 0.14;        // radians a second, the phone's slow turn
const CMD_HOLO_DRAG = 0.012;       // radians for each pixel dragged
const CMD_HOLO_TALL = 0.92;        // the canvas height for its width
const CMD_HOLO_KEYS = {alfred: "alfred", fox: "fox", donna: "oracle", gordon: "gordon"};

function cmdHoloReady(){ return typeof phHoloDraw === "function" && typeof phEstSim === "function"; }

// The phone's tokens on the panel, once, so getComputedStyle resolves them.
async function cmdHoloTokens(el){
  try {
    const css = await (await fetch("/phone/phone.css")).text();
    const seen = new Set();
    for (const m of css.matchAll(/(--(?:ph|face)-[a-z0-9-]+)\s*:\s*([^;}]+)/g)){
      if (seen.has(m[1])) continue;
      seen.add(m[1]);
      if (m[1].startsWith("--face-") && getComputedStyle(document.body).getPropertyValue(m[1]).trim()) continue;
      el.style.setProperty(m[1], m[2].trim());
    }
  } catch (e){ /* no tokens: nothing is drawn, the panel stays dark */ return; }
  CMD_HOLO.pal = null;
  CMD_HOLO.tokens = true;
}

function cmdHoloPalette(el){
  const cs = getComputedStyle(el), v = n => cs.getPropertyValue(n).trim();
  const keys = ["alfred", "fox", "donna", "gordon", "line", "dim", "glow", "warn", "holo", "lawn", "water", "bm", "bl", "gh",
                "ink0", "plate", "text", "g0", "g1", "g2"];
  const pal = Object.fromEntries(keys.map(k => [k, v("--ph-est-" + k)]));
  return Object.assign(pal, {white: v("--ph-white"), mono: v("--face-mono"), sans: v("--face-sans"), display: v("--face-display")});
}

function cmdHoloSet(estate){
  const found = (estate && estate.agents) || {};
  const out = {};
  for (const [name, key] of Object.entries(CMD_HOLO_KEYS)){
    const a = found[key] || {};
    out[name] = a.active ? {room: a.room, active: true, doing: a.doing} : {room: null, active: false, doing: null};
  }
  CMD_HOLO.agents = out;
  const waiting = typeof CMD !== "undefined" && CMD.waiting != null ? CMD.waiting : null;
  CMD_HOLO.grounds = {approvals: waiting};
}

function cmdHoloFrame(now){
  const c = CMD_HOLO.canvas, still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const dt = Math.min(0.1, Math.max(0, (now - CMD_HOLO.last) / 1000));
  CMD_HOLO.last = now;
  if (!still && !CMD_HOLO.drag) CMD_HOLO.yaw += CMD_HOLO_SPIN * dt;
  const w = c.clientWidth || 432, h = Math.round(w * CMD_HOLO_TALL), r = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * r)){ c.width = Math.round(w * r); c.height = Math.round(h * r); c.style.height = h + "px"; }
  const g = c.getContext("2d");
  g.setTransform(r, 0, 0, r, 0, 0);
  g.clearRect(0, 0, w, h);
  if (!CMD_HOLO.tokens) return;             // the phone's colours are still on their way
  if (!CMD_HOLO.pal) CMD_HOLO.pal = cmdHoloPalette(c.parentElement || c);
  phEstTick(CMD_HOLO.sim, still ? 0 : dt, CMD_HOLO.agents, now, Math.random);
  phDrawEstate(g, {w, h, t: now / 1000, yaw: CMD_HOLO.yaw, pal: CMD_HOLO.pal, grounds: CMD_HOLO.grounds,
                   sim: CMD_HOLO.sim, still});
}

function cmdHoloDragging(c){
  c.style.cursor = "grab";
  c.style.touchAction = "none";
  c.addEventListener("pointerdown", e => { CMD_HOLO.drag = {x: e.clientX}; c.setPointerCapture(e.pointerId); });
  c.addEventListener("pointermove", e => {
    if (!CMD_HOLO.drag) return;
    CMD_HOLO.yaw += (e.clientX - CMD_HOLO.drag.x) * CMD_HOLO_DRAG;
    CMD_HOLO.drag.x = e.clientX;
  });
  const end = () => { CMD_HOLO.drag = null; };
  c.addEventListener("pointerup", end);
  c.addEventListener("pointercancel", end);
}

function cmdHoloMount(canvas){
  if (!canvas || !cmdHoloReady()) return;
  cancelAnimationFrame(CMD_HOLO.frame);
  if (CMD_HOLO.canvas !== canvas){
    cmdHoloDragging(canvas);
    cmdHoloTokens(canvas.parentElement || canvas);
  }
  CMD_HOLO.canvas = canvas;
  CMD_HOLO.sim = CMD_HOLO.sim || phEstSim(Math.random);
  CMD_HOLO.last = performance.now();
  canvas.style.width = "100%";
  canvas.style.maxWidth = "100%";
  canvas.style.maxHeight = "none";
  canvas.setAttribute("role", "img");
  const tick = now => {
    if (!canvas.isConnected) return;
    try { cmdHoloFrame(now); } catch (e){ console.error(e); }
    CMD_HOLO.frame = requestAnimationFrame(tick);
  };
  CMD_HOLO.frame = requestAnimationFrame(tick);
}
