// estate phone, the two cores (decision 0083): Alfred's day dial, token arc
// and orb, and Fox's radar. Geometry and drawing only. Nothing here touches
// the DOM or the network, and no colour is written here: each draw is handed
// its palette, read from the tokens in phone.css. The evals run these
// functions in node against a canvas that records what was drawn.
// Top-level names start with ph or PH.

const PH_TAU = Math.PI * 2;
const PH_DIAL_R = 1.62;     // the day dial's radius, in orb radii
const PH_TOKEN_R = 1.28;    // the token arc's
const PH_QUIET = {from: 23, to: 7};   // quiet hours; the house has no setting for them yet
const PH_SECTORS = ["BUILDING", "NEEDS YOU", "QUEUED", "SHIPPED"];
// The quarters, centred on the diagonals: top right, bottom right, bottom left, top left.
const PH_SECTOR_AT = [-Math.PI / 4, Math.PI / 4, 3 * Math.PI / 4, -3 * Math.PI / 4];
const PH_SECTOR_OF = {building: 0, in_review: 0, merging: 0, restarting: 0,
                      needs_you: 1, awaiting_mr: 1,
                      drafted: 2, confirmed: 2, queued: 2,
                      live: 3};
const PH_RINGS = ["now", "today", "this week", "later"];
const PH_RING_R = [0.26, 0.44, 0.64, 0.86];   // where a dot sits in each ring, in radar radii
// The orb's dots: 180, spaced out from 300 (Mr Nair, 2026-12-11).
const PH_SIGHT_SEGS = 12;   // Gordon's ring: one segment per spectrum band
const PH_ORB_DOTS = 180;
const PH_FIB = Array.from({length: PH_ORB_DOTS}, (_, i) => {
  const y = 1 - 2 * (i + 0.5) / PH_ORB_DOTS, rr = Math.sqrt(1 - y * y), th = i * 2.39996;
  return [Math.cos(th) * rr, y, Math.sin(th) * rr, i];
});

// "Priya 16:00" -> ["Priya", "16:00"]: the dial's two-line event label.
function phSplitLabel(label){
  const at = String(label).lastIndexOf(" ");
  return at > 0 ? [label.slice(0, at), label.slice(at + 1)] : [String(label)];
}

function phPad2(n){ return String(n).padStart(2, "0"); }
function phClamp(v){ return Math.max(0, Math.min(1, v)); }
// A six-digit token colour with an alpha, for a gradient stop.
function phHexA(hex, a){ return String(hex).slice(0, 7) + phPad2(Math.round(phClamp(a) * 255).toString(16)); }
function phPen(c, colour, alpha, width){
  c.strokeStyle = colour; c.fillStyle = colour; c.globalAlpha = phClamp(alpha); c.lineWidth = width || 1;
}

// ---- Alfred's dial ---------------------------------------------------------------

// The next 24 hours run clockwise from now at the top.
function phDialAngle(hoursAhead){ return -Math.PI / 2 + hoursAhead / 24 * PH_TAU; }

// The events that touch the next 24 hours, soonest first, each with its arc.
// An event with no end (Google's reader gives none) is a short mark at its start.
function phDialEvents(events, nowMs){
  const out = [];
  for (const e of events || []){
    const start = Date.parse(e.start), given = Date.parse(e.end);
    if (isNaN(start)) continue;
    const end = isNaN(given) || given <= start ? start : given;
    if (Math.max(end, start + 60000) <= nowMs || start - nowMs >= 24 * 3.6e6) continue;
    const h = Math.max(0, (start - nowMs) / 3.6e6), h1 = Math.min(24, (end - nowMs) / 3.6e6);
    const a0 = phDialAngle(h), at = new Date(start), title = String(e.title || "");
    out.push({title, start, h, a0, a1: Math.max(phDialAngle(h1), a0 + 0.06),
              label: `${title} ${phPad2(at.getHours())}:${phPad2(at.getMinutes())}`});
  }
  return out.sort((x, y) => x.start - y.start);
}

// Quiet hours as a band: how far ahead it starts, how long it is, and its arc.
function phQuietBand(now, quiet){
  const q = quiet || PH_QUIET, at = now.getHours() + now.getMinutes() / 60;
  const len = ((q.to - q.from) % 24 + 24) % 24;
  if (!len) return null;
  const h = ((q.from - at) % 24 + 24) % 24;
  return {h, len, a0: phDialAngle(h), a1: phDialAngle(h + len)};
}

// Today's tokens over the daily limit, or null when the house records no limit:
// then no arc is drawn and no share is shown.
function phTokenShare(tokens){
  if (!tokens || !(tokens.limit > 0)) return null;
  return Math.max(0, Number(tokens.used) || 0) / tokens.limit;
}

function phCountdown(hours){
  const m = Math.round(hours * 60);
  return `${Math.floor(m / 60)} h ${phPad2(m % 60)} m`;
}

// ---- Fox's radar -----------------------------------------------------------------

// Each job on the board as a dot: its quarter is its state, its ring is how
// soon it needs the owner. Returns the dots and the count in each quarter.
// Shipped jobs sit by how long ago they shipped: now (the last hour), today
// (the last day), this week; older ones are counted but not drawn (Mr Nair,
// 2026-12-10: he ships a lot, so the time rings belong to Shipped).
const PH_SHIPPED_RING = [[3600e3, 1], [86400e3, 2], [7 * 86400e3, 3]];
function phShippedRing(job, now){
  const at = Date.parse(String((job && job.updated_at) || ""));
  if (!Number.isFinite(at)) return 3;
  const age = Math.max(0, now - at), hit = PH_SHIPPED_RING.find(([ms]) => age < ms);
  return hit ? hit[1] : -1;
}

function phRadarPlace(jobs, now){
  now = now === undefined ? Date.now() : now;
  const counts = [0, 0, 0, 0], groups = [[], [], [], []];
  for (const j of jobs || []){
    const sec = PH_SECTOR_OF[j.status];
    if (sec === undefined) continue;   // failed, cancelled, interrupted: not on the radar
    counts[sec]++;
    groups[sec].push(j);
  }
  const dots = [];
  groups.forEach((group, sec) => {
    const step = Math.min(0.6, 1.2 / Math.max(1, group.length));   // wider apart, so each dot can be tapped (2026-12-10)
    group.forEach((job, k) => {
      const ring = sec === 1 ? 0 : sec === 0 ? 1 : sec === 3 ? phShippedRing(job, now) : (k === 0 ? 1 : 2);
      if (ring < 0) return;   // shipped more than a week ago: counted, not drawn
      dots.push({id: job.id, sec, ring, r: PH_RING_R[ring], off: (k - (group.length - 1) / 2) * step,
                 fyi: sec === 0 || sec === 3, job});
    });
  });
  return {counts, dots};
}

// The sweep turns only while a job is building.
function phSweepOn(jobs){ return (jobs || []).some(j => j.status === "building"); }

// A card's title: the brief's first sentence, without "Build", and "Estate
// step 2: Command" for a stepped job, never the whole brief (2026-12-11).
function phJobTitle(job){
  const first = String((job && job.brief) || "").trim().split(/(?<=[.!?])\s|\n/)[0].replace(/[.!?]$/, "");
  const step = first.match(/step (\d+) of \d+:\s*([^,.]+)/i);
  let t = step ? `${/estate/i.test(first) ? "Estate step" : "Step"} ${step[1]}: ${step[2].trim()}`
    : first.replace(/^(?:please\s+)?build\s+(?:the\s+)?/i, "");
  t = t.charAt(0).toUpperCase() + t.slice(1);
  return t.length > 34 ? t.slice(0, 33).trimEnd() + "..." : t;
}

// "claude-fable-5-2" reads "Fable 5.2".
function phModelName(model){
  const m = String(model || "").replace(/^claude-/, "").match(/^([a-z]+)-(\d+)(?:-(\d+))?/);
  if (!m) return String(model || "");
  return m[1][0].toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] && m[3].length < 3 ? "." + m[3] : "");
}

// ---- the header box ---------------------------------------------------------------

// The two rows, the strip of live readings and the measured line, from the
// data the Mac sent and what the phone itself measured. A reading with no
// source is left out, never guessed.
function phHeader(agent, d, now){
  d = d || {};
  if (agent === "fox"){
    const jobs = d.jobs || [], b = jobs.find(j => j.status === "building");
    const need = jobs.filter(j => j.status === "needs_you" || j.status === "awaiting_mr").length;
    const strip = [];
    if (b && b.model) strip.push(["model", phModelName(b.model)]);
    if (d.builders) strip.push(["builders", `${d.builders.busy}/${d.builders.max}`]);
    if (d.suite && d.suite.passed != null){
      strip.push(["tests", `${Number(d.suite.passed).toLocaleString("en-GB")} ok`
        + (d.suite.failed ? `, ${d.suite.failed} fail` : "")]);
    }
    return {rows: [["BUILDING", b ? phJobTitle(b) + (b.steps ? `, step ${b.steps}` : "") : "nothing, idle"],
                   ["NEEDS YOU", need ? `${need} decision${need > 1 ? "s" : ""}` : "nothing"]],
            strip, dim: `${need} NEED YOU · ${b ? "SWEEP = BUILDING" : "IDLE"}`};
  }
  const next = phDialEvents(d.events, now.getTime())[0], n = d.approvals || 0;
  const strip = [["time", `${phPad2(now.getHours())}:${phPad2(now.getMinutes())}`],
                 ["link", d.link === false ? "off" : "on"]];
  // Where "1st word" was: what comes after the next event (Mr Nair, 2026-12-11).
  const then = phDialEvents(d.events, now.getTime())[1];
  if (then) strip.push(["then", then.label]);
  const share = phTokenShare(d.tokens);
  if (share !== null) strip.push(["tokens", `${Math.round(share * 100)}%`]);
  return {rows: [["NEXT", !next ? "nothing in 24 h" : next.h <= 0 ? `${next.label}, now`
                    : `${next.label}, in ${phCountdown(next.h)}`],
                 ["NEEDS YOU", n ? `${n} approval${n > 1 ? "s" : ""}` : "nothing"]],
          strip, dim: `NEXT 24 HOURS · ${n} WAITING`};
}

// ---- the sound, as numbers ----------------------------------------------------------

// One analyser frame: loudness (RMS), the low band (80 to 500 Hz) and the
// high band (3 to 8 kHz), each 0 to 1. `time` and `freq` are the analyser's
// byte arrays; `rate` is the context's sample rate.
function phLevelsOf(time, freq, rate){
  let sum = 0;
  for (let i = 0; i < time.length; i++){ const x = (time[i] - 128) / 128; sum += x * x; }
  const rms = Math.sqrt(sum / (time.length || 1)), hz = rate / (freq.length * 2);
  const band = (lo, hi) => {
    const a = Math.max(1, Math.floor(lo / hz)), b = Math.min(freq.length - 1, Math.ceil(hi / hz));
    if (b < a) return 0;
    let s = 0;
    for (let i = a; i <= b; i++) s += freq[i];
    return s / ((b - a + 1) * 255);
  };
  return {loud: Math.min(1, rms * 3.2), low: band(80, 500), high: Math.min(1, band(3000, 8000) * 2.2)};
}

// Attack 0.35, release 0.15: quick to rise, slower to fall.
function phSmooth(prev, next){ return prev + (next - prev) * (next > prev ? 0.35 : 0.15); }

// An onset: loudness up by more than 0.12 within 40 ms. `st` is {hist, last};
// returns the ripple's strength, or 0. Steady sound and silence give none.
function phOnset(st, loud, ms){
  st.hist.push([ms, loud]);
  while (st.hist.length > 1 && ms - st.hist[0][0] > 40) st.hist.shift();
  const rise = loud - st.hist[0][1];
  if (rise > 0.12 && ms - st.last > 90){ st.last = ms; return Math.min(1, 0.4 + rise * 2); }
  return 0;
}

// The spectrum in `n` log-spaced bands from 80 Hz to 8 kHz, each 0 to 1: the
// mean of the analyser's bytes under that band, lifted so speech fills it.
function phBands(freq, rate, n){
  const hz = rate / (freq.length * 2), out = [], ratio = Math.pow(8000 / 80, 1 / n);
  for (let k = 0; k < n; k++){
    const lo = 80 * Math.pow(ratio, k), hi = lo * ratio;
    const a = Math.max(1, Math.floor(lo / hz)), b = Math.min(freq.length - 1, Math.max(a, Math.ceil(hi / hz) - 1));
    let sum = 0;
    for (let i = a; i <= b; i++) sum += freq[i];
    out.push(Math.min(1, sum / ((b - a + 1) * 255) * 1.6));
  }
  return out;
}

// A blink on a pause: his voice was speaking and goes quiet. `st` is
// {was, t0}; returns how far the lid is shut, 0 to 1. A blink lasts 240 ms
// and no two start within 700 ms. Silence that never followed speech does
// not blink, and nor does a timer.
function phBlink(st, speech, ms){
  if (speech > 0.15) st.was = true;
  else if (speech < 0.05 && st.was){
    st.was = false;
    if (ms - st.t0 > 700) st.t0 = ms;
  }
  const age = ms - st.t0;
  return age >= 0 && age < 240 ? Math.sin(Math.PI * age / 240) : 0;
}

// A long or capitalised word is a stressed one.
function phWordStress(word){ return String(word).length > 6 || /^[A-Z]/.test(String(word)) ? 1 : 0.6; }

// When each word of a line starts, in seconds, spread over the line's length
// by the letters in each, with a pause after a comma and a longer one after a
// full stop. The voice gives no word timings, so this is an estimate.
function phWordTimes(words, seconds){
  const weights = words.map(w => w.length + 1 + (/[.?!]$/.test(w) ? 4 : /[,:;]$/.test(w) ? 2 : 0));
  const total = weights.reduce((s, w) => s + w, 0) || 1;
  let at = 0;
  return weights.map(w => { const t = at / total * seconds; at += w; return t; });
}

// ---- drawing ----------------------------------------------------------------------

// Alfred's core. `o`: g [cx, cy, r], w (canvas width), t (seconds), pal, now
// (Date), ck (0 to 1, on a call), events (phDialEvents), quiet (phQuietBand),
// share (phTokenShare), loud, high, ripple {age, st}, mic.
function phDrawAlfred(c, o){
  const [cx, cy, r] = o.g, P = o.pal, t = o.t, ck = o.ck || 0, a = o.loud || 0, H = o.high || 0;
  const k = phClamp((r - 16) / 24);   // the dial fades out as the orb shrinks into the chat header
  const glow = c.createRadialGradient(cx, cy, 0, cx, cy, r * 1.8);
  // At rest the orb glows as it does mid-call, breathing slowly; a voice makes
  // it brighter still (Mr Nair, 2026-12-10: "the call ball glows").
  const rest = 0.6 + 0.08 * Math.sin(t * 1.3);
  glow.addColorStop(0, phHexA(P.acc, Math.max(rest, 0.2 + a * 0.45)));
  glow.addColorStop(0.5, phHexA(P.acc, 0.18));
  glow.addColorStop(1, phHexA(P.acc, 0));
  c.globalAlpha = 1; c.fillStyle = glow; c.fillRect(cx - r * 2, cy - r * 2, r * 4, r * 4);
  if (k > 0){
    const RD = r * PH_DIAL_R, al = k * (1 - ck * 0.55), now = o.now, f = (60 - now.getMinutes()) / 60;
    phPen(c, P.ink, 0.35 * al, 1);
    c.beginPath(); c.arc(cx, cy, RD, 0, PH_TAU); c.stroke();
    if (o.quiet){
      phPen(c, P.ink, 0.1 * al, 9);
      c.beginPath(); c.arc(cx, cy, RD, o.quiet.a0, o.quiet.a1); c.stroke();
    }
    c.font = `10px ${P.mono}`; c.textAlign = "center"; c.textBaseline = "middle";
    for (let i = 0; i < 24; i++){
      const an = phDialAngle(f + i), hr = (now.getHours() + 1 + i) % 24, six = hr % 6 === 0, len = six ? 7 : 3;
      phPen(c, P.ink, (six ? 0.7 : 0.3) * al, 1);
      c.beginPath(); c.moveTo(cx + Math.cos(an) * RD, cy + Math.sin(an) * RD);
      c.lineTo(cx + Math.cos(an) * (RD - len), cy + Math.sin(an) * (RD - len)); c.stroke();
      if (six){ c.globalAlpha = 0.6 * al; c.fillText(phPad2(hr), cx + Math.cos(an) * (RD - 15), cy + Math.sin(an) * (RD - 15)); }
    }
    phPen(c, P.acc, al, 2);
    c.beginPath(); c.moveTo(cx, cy - RD + 10); c.lineTo(cx, cy - RD - 9); c.stroke();
    c.fillText("now", cx, cy - RD - 16);
    const placed = [];
    for (const e of o.events || []){
      phPen(c, P.acc, al, 6);
      c.beginPath(); c.arc(cx, cy, RD, e.a0, e.a1); c.stroke();
      const lx = cx + Math.cos(e.a0) * (RD + 14), W = o.w || 360;
      const left = Math.cos(e.a0) < -0.2, right = Math.cos(e.a0) > 0.2;
      // A label too wide for the room beside the dial goes on two lines, the
      // name over the time, so it never runs back across the ring.
      const room = left ? lx - 10 : right ? W - 10 - lx : W;
      const lines = c.measureText(e.label).width > room ? phSplitLabel(e.label) : [e.label];
      const w = Math.max(...lines.map(t => c.measureText(t).width));
      c.textAlign = left ? "right" : right ? "left" : "center";
      let x = lx, y = cy + Math.sin(e.a0) * (RD + 14) - (lines.length - 1) * 6;
      if (left) x = Math.max(x, 10 + w);
      if (right) x = Math.min(x, W - 10 - w);
      const x0 = left ? x - w : right ? x : x - w / 2;
      if (Math.abs(e.a0 + Math.PI / 2) < 0.3) y += 26;   // clear of the "now" mark
      const tall = 12 * lines.length;
      while (placed.some(p => y < p.y + p.h && p.y < y + tall && x0 < p.x1 && p.x0 < x0 + w)) y += 12;
      placed.push({x0, x1: x0 + w, y, h: tall});
      phPen(c, P.white, 0.9 * al, 1);
      lines.forEach((t, i) => c.fillText(t, x, y + i * 12));
    }
    c.textAlign = "center";
    if (o.share !== null && o.share !== undefined){
      const RT = r * PH_TOKEN_R;
      phPen(c, P.ink, 0.12 * al, 3);
      c.beginPath(); c.arc(cx, cy, RT, 0, PH_TAU); c.stroke();
      phPen(c, P.acc, 0.75 * al, 3);
      c.beginPath(); c.arc(cx, cy, RT, -Math.PI / 2, -Math.PI / 2 + Math.min(1, o.share) * PH_TAU); c.stroke();
    }
  }
  // The orb: loud and low sounds swell the middle, hissy ones brighten the
  // poles, an onset sends a ripple from the front, silence breathes slowly.
  const ry = t * 0.35, rx = 0.38, cy1 = Math.cos(ry), sy1 = Math.sin(ry), cx1 = Math.cos(rx), sx1 = Math.sin(rx);
  const sc = Math.max(0.5, r / 80), rp = o.ripple, age = rp ? rp.age : 0, on = rp ? ck * Math.exp(-age * 4) * rp.st : 0;
  phPen(c, P.acc, 1, 1);
  c.globalCompositeOperation = "lighter";
  for (const v of PH_FIB){
    const x = v[0] * cy1 + v[2] * sy1, z = -v[0] * sy1 + v[2] * cy1, y = v[1];
    const y2 = y * cx1 - z * sx1, z2 = y * sx1 + z * cx1, wL = 1 - Math.abs(y), wH = Math.abs(y);
    const rip = on * 0.22 * Math.exp(-((Math.acos(Math.max(-1, Math.min(1, z2))) - age * 9) ** 2) / 0.08);
    const d = 1 + (a * 0.38 * wL + H * 0.4 * wH) * (0.6 + 0.4 * Math.sin(v[3] * 1.7 + t * 14)) + rip + 0.03 * Math.sin(t * 1.5);
    c.globalAlpha = Math.min(1, 0.18 + 0.82 * (z2 + 1) / 2 + H * wH * 0.5);
    c.beginPath(); c.arc(cx + x * r * 0.8 * d, cy + y2 * r * 0.8 * d, (0.45 + (z2 + 1) * 0.65) * sc, 0, PH_TAU); c.fill();
  }
  c.globalCompositeOperation = "source-over";
  if (o.mic > 0.02){   // the owner's own voice: a white ring at the edge
    phPen(c, P.white, 0.75, 1);
    c.beginPath();
    for (let i = 0; i <= 72; i++){
      const an = i / 72 * PH_TAU, rr = r * 0.98 * (1 + o.mic * 0.12 * Math.sin(i * 1.9 + t * 11));
      if (i) c.lineTo(cx + Math.cos(an) * rr, cy + Math.sin(an) * rr);
      else c.moveTo(cx + Math.cos(an) * rr, cy + Math.sin(an) * rr);
    }
    c.stroke();
  }
  phPen(c, P.white, 1, 1);
  c.beginPath(); c.arc(cx, cy, Math.max(1.5, r * 0.035), 0, PH_TAU); c.fill();
  c.globalAlpha = 1;
}

// Fox's core, the radar. `o`: g, t, pal, ck, hk (0 to 1, on home), place
// (phRadarPlace), sweep (phSweepOn, and motion allowed), still (reduced
// motion), sel (the chosen job's id), loud, mic. Returns where each dot was
// drawn, so a tap can find it.
function phDrawFox(c, o){
  const [cx, cy, r] = o.g, P = o.pal, t = o.t, ck = o.ck || 0, hk = o.hk === undefined ? 1 : o.hk;
  const k = phClamp((r - 24) / 30), place = o.place || {counts: [0, 0, 0, 0], dots: []};
  for (let i = 1; i <= 4; i++){
    phPen(c, P.white, i === 4 ? 0.85 : 0.22, 1);
    c.beginPath(); c.arc(cx, cy, r * i / 4, 0, PH_TAU); c.stroke();
  }
  // The centre lines are the quarter boundaries.
  c.setLineDash([16, 4, 2, 4]);
  phPen(c, P.white, 0.5 * k, 1);
  c.beginPath(); c.moveTo(cx - r - 10, cy); c.lineTo(cx + r + 10, cy);
  c.moveTo(cx, cy - r - 10); c.lineTo(cx, cy + r + 10); c.stroke();
  c.setLineDash([]);
  if (k > 0.05){
    c.textBaseline = "middle"; c.font = `11px ${P.mono}`; c.textAlign = "center";
    phPen(c, P.white, 0.8 * k * (1 - ck * 0.6), 1);
    PH_SECTORS.forEach((s, i) => c.fillText(`${s} ${place.counts[i]}`,
      cx + Math.cos(PH_SECTOR_AT[i]) * (r + 26), cy + Math.sin(PH_SECTOR_AT[i]) * (r + 26)));
    // now / today / this week name the rings in the Shipped quarter only,
    // beside the vertical line (Mr Nair, 2026-12-10).
    c.textAlign = "right"; c.globalAlpha = phClamp(0.5 * k * hk);
    PH_SHIPPED_RING.forEach(([, ring], i) => c.fillText(PH_RINGS[i], cx - 6, cy - r * PH_RING_R[ring] + 14));
  }
  const sk = o.sweep && !o.still ? 1 - ck : 0;
  let ang = null;
  if (sk > 0.01){
    ang = (t * 1.05) % PH_TAU;   // six seconds a turn
    if (c.createConicGradient){
      const g = c.createConicGradient(ang - 1.1, cx, cy), e = 1.1 / PH_TAU;
      g.addColorStop(0, phHexA(P.acc, 0)); g.addColorStop(e, phHexA(P.acc, 0.34 * sk));
      g.addColorStop(e + 0.002, phHexA(P.acc, 0)); g.addColorStop(1, phHexA(P.acc, 0));
      c.globalAlpha = 1; c.fillStyle = g;
      c.beginPath(); c.moveTo(cx, cy); c.arc(cx, cy, r, 0, PH_TAU); c.fill();
    }
    phPen(c, P.acc, 0.95 * sk, 1);
    c.beginPath(); c.moveTo(cx, cy); c.lineTo(cx + Math.cos(ang) * r, cy + Math.sin(ang) * r); c.stroke();
  }
  const bpos = [];
  if (k > 0.05){
    for (const d of place.dots){
      const an = PH_SECTOR_AT[d.sec] + d.off, bx = cx + Math.cos(an) * d.r * r, by = cy + Math.sin(an) * d.r * r;
      const behind = ang === null ? 0 : (((ang - an) % PH_TAU) + PH_TAU) % PH_TAU;
      const gl = ang === null ? 0.6 : Math.exp(-behind * 1.3), al = (0.4 + 0.6 * gl) * k * (1 - ck * 0.85);
      if (d.fyi){ phPen(c, P.white, al * 0.75, 1); c.fillRect(bx - 2.5, by - 2.5, 5, 5); }
      else {
        phPen(c, P.acc, al, 1);
        c.beginPath(); c.arc(bx, by, 3.5 + gl * 2, 0, PH_TAU); c.fill();
        c.globalAlpha = phClamp(al * 0.55);
        c.beginPath(); c.arc(bx, by, 8 + gl * 6, 0, PH_TAU); c.stroke();
      }
      bpos.push({x: bx, y: by, id: d.id});
      if (d.id === o.sel && ck < 0.5){   // locked on: white corner brackets
        const s = 13 + (o.still ? 0 : Math.sin(t * 5) * 1.5), l = 5;
        phPen(c, P.white, 1, 1.5);
        c.beginPath();
        [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([sx, sy]) => {
          c.moveTo(bx + sx * s, by + sy * (s - l)); c.lineTo(bx + sx * s, by + sy * s); c.lineTo(bx + sx * (s - l), by + sy * s);
        });
        c.stroke();
      }
    }
  }
  if (ck > 0.01){   // on a call: his voice as 90 bars, the mic as 60 ticks inside them
    const R0 = r * 0.55, loud = o.loud || 0, mic = o.mic || 0;
    phPen(c, P.acc, 1, 2);
    c.beginPath();
    for (let i = 0; i < 90; i++){
      const an = i / 90 * PH_TAU, m = Math.abs(Math.sin(i * 0.7 + t * 6) * Math.sin(i * 0.23 - t * 3.1));
      const len = (r * 0.04 + r * 0.38 * loud * (0.3 + 0.7 * m)) * ck;
      c.moveTo(cx + Math.cos(an) * R0, cy + Math.sin(an) * R0);
      c.lineTo(cx + Math.cos(an) * (R0 + len), cy + Math.sin(an) * (R0 + len));
    }
    c.stroke();
    phPen(c, P.white, 0.7, 1);
    c.beginPath();
    for (let i = 0; i < 60; i++){
      const an = i / 60 * PH_TAU, len = r * 0.22 * mic * Math.abs(Math.sin(i * 1.3 + t * 5)) * ck;
      c.moveTo(cx + Math.cos(an) * (R0 - 6), cy + Math.sin(an) * (R0 - 6));
      c.lineTo(cx + Math.cos(an) * (R0 - 6 - len), cy + Math.sin(an) * (R0 - 6 - len));
    }
    c.stroke();
  }
  phPen(c, P.white, 1, 1);
  c.beginPath(); c.arc(cx, cy, Math.max(2.5, 4 * Math.min(1, r / 60)), 0, PH_TAU); c.fill();
  c.globalAlpha = 1;
  return bpos;
}

// The owner's own voice: a white ring at the edge, as on Alfred's orb.
function phMicRing(c, P, cx, cy, rad, mic, t){
  if (!(mic > 0.02)) return;
  phPen(c, P.white, 0.75, 1);
  c.beginPath();
  for (let i = 0; i <= 72; i++){
    const an = i / 72 * PH_TAU, rr = rad * (1 + mic * 0.12 * Math.sin(i * 1.9 + t * 11));
    if (i) c.lineTo(cx + Math.cos(an) * rr, cy + Math.sin(an) * rr);
    else c.moveTo(cx + Math.cos(an) * rr, cy + Math.sin(an) * rr);
  }
  c.stroke();
}

// The almond of Donna's eye as the current path; `h` is its control height.
function phAlmond(c, cx, cy, r, h){
  c.beginPath(); c.moveTo(cx - r, cy);
  c.bezierCurveTo(cx - r * 0.45, cy - h, cx + r * 0.45, cy - h, cx + r, cy);
  c.bezierCurveTo(cx + r * 0.45, cy + h, cx - r * 0.45, cy + h, cx - r, cy);
  c.closePath();
}

// Donna's core, her cat's eye. `o`: g, t, pal, loud, mic, bands (phBands),
// ripple {age, st}, blink (phBlink, 0 open to 1 shut). Fibres follow the
// spectrum, the slit widens with loudness and onsets, the lid shuts on a
// pause, the white ring is the owner's voice.
function phDrawDonna(c, o){
  const [cx, cy, r] = o.g, P = o.pal, a = o.loud || 0, bands = o.bands || [];
  const shut = phClamp(o.blink || 0), h = r * 0.62 * (1 - shut * 0.93), rp = o.ripple;
  const on = rp ? Math.exp(-rp.age * 4) * rp.st : 0, nb = bands.length || 1, N = 48;
  c.globalAlpha = 1;
  c.save();
  phAlmond(c, cx, cy, r, h * 1.45);
  c.clip();
  const iris = c.createRadialGradient(cx, cy, 0, cx, cy, r * 0.62);
  iris.addColorStop(0, phHexA(P.acc, 0.95)); iris.addColorStop(1, phHexA(P.acc, 0.35));
  c.fillStyle = iris; c.beginPath(); c.arc(cx, cy, r * 0.62, 0, PH_TAU); c.fill();
  for (let i = 0; i < N; i++){   // fibres: low bands below, high above, mirrored left and right
    const k = i < N / 2 ? i : N - 1 - i, b = bands[Math.min(nb - 1, Math.floor(k / (N / 2) * nb))] || 0;
    const an = i / N * PH_TAU, r0 = r * 0.16, r1 = r * (0.34 + 0.26 * b);
    phPen(c, P.ink, 0.2 + 0.8 * b, 1);
    c.beginPath(); c.moveTo(cx + Math.cos(an) * r0, cy + Math.sin(an) * r0);
    c.lineTo(cx + Math.cos(an) * r1, cy + Math.sin(an) * r1); c.stroke();
  }
  const pw = r * (0.04 + 0.2 * phClamp(a * 0.7 + on * 0.5)), ph = Math.max(1, h * 0.95);   // the slit
  c.globalAlpha = 1; c.fillStyle = P.ground;
  c.beginPath(); c.moveTo(cx, cy - ph);
  c.quadraticCurveTo(cx + pw * 2, cy, cx, cy + ph); c.quadraticCurveTo(cx - pw * 2, cy, cx, cy - ph);
  c.fill();
  c.restore();
  phPen(c, P.ink, 0.9, 2);
  phAlmond(c, cx, cy, r, h * 1.45); c.stroke();
  phMicRing(c, P, cx, cy, r * 1.12, o.mic || 0, o.t);
  c.globalAlpha = 1;
}

// Gordon's shield, a faint silhouette round the sight.
function phShield(c, P, cx, cy, r){
  phPen(c, P.ink, 0.22, 1.5);
  c.beginPath(); c.moveTo(cx - r * 1.3, cy - r * 1.35);
  c.lineTo(cx + r * 1.3, cy - r * 1.35); c.lineTo(cx + r * 1.3, cy + r * 0.2);
  c.quadraticCurveTo(cx + r * 1.2, cy + r * 1.2, cx, cy + r * 1.75);
  c.quadraticCurveTo(cx - r * 1.2, cy + r * 1.2, cx - r * 1.3, cy + r * 0.2);
  c.closePath(); c.stroke();
}

// Gordon's core, his sight. `o`: g, t, pal, state, still, loud, mic, bands.
// A segment lights per band, a sweep turns only while he is thinking, the
// sight lines open with loudness and close on a pause, the white ring is the
// owner's voice.
function phDrawGordon(c, o){
  const [cx, cy, r] = o.g, P = o.pal, t = o.t, a = phClamp(o.loud || 0), bands = o.bands || [];
  const n = PH_SIGHT_SEGS, gap = 0.1, ring = r * 0.9, wide = r * 0.16;
  phShield(c, P, cx, cy, r);
  for (let i = 0; i < n; i++){
    const b = bands[Math.min(bands.length - 1, Math.floor(i / n * bands.length))] || 0;
    phPen(c, P.acc, 0.14 + 0.86 * b, wide);
    c.beginPath();
    c.arc(cx, cy, ring, i / n * PH_TAU + gap / 2 - Math.PI / 2, (i + 1) / n * PH_TAU - gap / 2 - Math.PI / 2);
    c.stroke();
  }
  phPen(c, P.ink, 0.5, 1);
  c.beginPath(); c.arc(cx, cy, r * 0.7, 0, PH_TAU); c.stroke();
  if (o.state === "thinking" && !o.still){   // the scan: a head and a fading tail
    const head = t * 2.4 - Math.PI / 2;
    for (let k = 0; k < 6; k++){
      phPen(c, P.acc, 0.7 - k * 0.11, 3);
      c.beginPath(); c.arc(cx, cy, r * 0.7, head - (k + 1) * 0.12, head - k * 0.12); c.stroke();
    }
    c.beginPath(); c.moveTo(cx, cy); c.lineTo(cx + Math.cos(head) * r * 0.7, cy + Math.sin(head) * r * 0.7); c.stroke();
  }
  const g = r * (0.06 + 0.3 * a), len = r * 0.22;
  phPen(c, P.ink, 0.9, 1.5);
  c.beginPath();
  for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]){
    c.moveTo(cx + dx * g, cy + dy * g); c.lineTo(cx + dx * (g + len), cy + dy * (g + len));
  }
  c.stroke();
  phMicRing(c, P, cx, cy, r * 1.02, o.mic || 0, t);
  c.globalAlpha = 1;
}

if (typeof module !== "undefined") module.exports = {
  PH_TAU, PH_DIAL_R, PH_TOKEN_R, PH_QUIET, PH_SECTORS, PH_RINGS,
  phDialAngle, phDialEvents, phQuietBand, phTokenShare, phCountdown, phRadarPlace, phSweepOn,
  phJobTitle, phModelName, phHeader, phLevelsOf, phSmooth, phOnset, phBands, phBlink, phWordStress, phWordTimes,
  phDrawAlfred, phDrawFox, phDrawDonna, phDrawGordon, phSplitLabel};
