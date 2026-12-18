// The Estate, step 2 of 7: Command, the landing page (decision 0088).
//
// Three columns. On the left the 3D Estate (drawn by views/command-estate.js),
// what is waiting for you, and tokens and cost today. In the centre the
// channel, a group chat (decision 0158): one log for you and the four agents,
// what they say to each other folded to a line each, and a command line whose
// switcher and chip show who will receive the message before it is sent, with
// that agent's talk-model picker (views/talkpick.js) by Send. On the right tokens
// by hour, Fox's pipeline, Alfred's desk, your next 24 hours and the Studio.
//
// Data: GET /api/command (estate/ops/command.py payload()), read through
// lgFetch, which marks its reads as background, and read again about every
// 5 s while the page is open. Any panel of the answer may be null, and any
// field inside one: the page hides it and never puts a stand-in in its place.
//
// The page's skeleton (the canvas, the log, the command line) is built once
// and kept. main.js writes the view's HTML into #view on its redraws; the
// view returns an empty slot and the kept skeleton is put back into it, so
// the Estate keeps turning, typed text and the caret survive, and each panel's
// innerHTML is written only when its HTML changed.
//
// Approve and Decline post to the approvals routes that exist, as
// views/approvals.js does. Sending goes through the dock's sendChat with
// chatAgentNext set to the agent the chip shows, as views/fox.js does. The
// talk-model picker is the shared one in views/talkpick.js (decision 0229); a
// pick there posts to /api/talk-model. The model that answered stays on each
// reply's own line.
//
// Classic script, shared global scope: every top-level name starts with cmd
// or CMD (cmdEst and CMD_EST belong to command-estate.js).

const CMD_URL = "/api/command";
const CMD_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const CMD_STALE_MS = 4 * CMD_POLL_MS;
const CMD_DAY_MS = 24 * 3600 * 1000;
const CMD_SEGS = 20;                 // segments in one of the Studio's bars
const CMD_PIN_SLACK = 24;            // pixels from the bottom that still count as pinned
const CMD_PICKED = "your pick";
const CMD_STAGES = ["Plan", "Build", "Test", "Review", "Merge"];
const CMD_NAMES = {you: "You", alfred: "Alfred", fox: "Fox", oracle: "Donna", gordon: "Gordon"};
const CMD_AGENTS = ["alfred", "fox", "oracle", "gordon"];   // the switcher's order
const CMD_ONLY_KEY = "cmd-only-me";

const CMD = {
  root: null, parts: {}, html: {}, input: null, log: null, chip: null, send: null, canvas: null,
  data: null, dataAt: 0, estate: "", pick: null, pinned: true, live: false,
  held: null, busy: 0, note: "", noteFor: 0, timer: 0,
  picks: [],
  open: new Set(),                     // the side lines he has unfolded
};

// "only to me": show just the lines he said or was told. Kept across reloads
// when the browser allows it.
let cmdOnlyMe = cmdOnlyRead();

function cmdOnlyRead(){
  try { return localStorage.getItem(CMD_ONLY_KEY) === "1"; }
  catch (e) { return false; }
}

// ---- small formatters --------------------------------------------------------

const cmdName = who => CMD_NAMES[who] || String(who || "");

// An ISO time. SQLite writes "YYYY-MM-DD HH:MM:SS" in UTC with no zone, so
// `naiveUtc` reads a time with no zone as UTC (the approvals queue does this).
function cmdDate(value, naiveUtc){
  if (value == null || value === "") return null;
  if (value instanceof Date) return isNaN(value) ? null : value;
  let text = String(value).replace(" ", "T");
  if (naiveUtc && /T\d\d:\d\d(:\d\d(\.\d+)?)?$/.test(text)) text += "Z";
  const d = new Date(text);
  return isNaN(d) ? null : d;
}

function cmdClock(value, naiveUtc){
  const d = cmdDate(value, naiveUtc);
  return d ? d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}) : "";
}

function cmdTok(n){
  const v = Number(n) || 0;
  const cut = (x, unit) => (x >= 100 ? Math.round(x) : x.toFixed(1).replace(/\.0$/, "")) + unit;
  if (v >= 1e9) return cut(v / 1e9, "B");
  if (v >= 1e6) return cut(v / 1e6, "M");
  if (v >= 1e3) return cut(v / 1e3, "k");
  return String(Math.round(v));
}

const cmdUsd = x => "$" + (Number(x) || 0).toFixed(2);

function cmdHead(title, side){
  return `<header class="cm-mh"><h2 class="cm-title">${title}</h2>${side ? `<span class="cm-side-note">${side}</span>` : ""}</header>`;
}

function cmdStat(label, value, sub){
  return `<div class="cm-stat"><span class="cm-cap">${label}</span><b class="cm-num">${value}</b>${sub ? `<span class="cm-sub">${sub}</span>` : ""}</div>`;
}

// ---- routing: who a message is for -------------------------------------------
// The rules are the server's (estate/ops/command.py route_guess, decision 0174):
// a name at the start, else Alfred; the chip's pick overrides. Only the names
// the server sends are used, so the chip and the log agree.

const cmdEscRe = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function cmdGuess(text, routing){
  const r = routing || {};
  const said = text || "";
  for (const [agent, names] of Object.entries(r.names || {})){
    for (const name of names || []){
      if (new RegExp(`^\\s*(?:/|mr\\.?\\s+)?${cmdEscRe(name)}\\b`, "i").test(said))
        return {agent, why: `you named ${cmdName(agent)}`, named: true};
    }
  }
  return {agent: "alfred", why: "Alfred answers first", named: false};
}

// His pick holds until he sends, unless the text starts with a name.
function cmdTarget(text, routing){
  const guess = cmdGuess(text, routing);
  if (CMD.pick && !guess.named) return {agent: CMD.pick, why: CMD_PICKED, named: false};
  return guess;
}

const cmdWhy = why => why === CMD_PICKED ? why : "auto, " + why;

// ---- the panels: each returns "" when its data is null -----------------------

function cmdVerdict(id){
  const n = Number(id);
  const busy = CMD.busy === n ? " disabled" : "";
  const note = CMD.note && CMD.noteFor === n ? `<p class="cm-note" role="status">${esc(CMD.note)}</p>` : "";
  return `<div class="cm-verdict"><button type="button" class="cm-bt cm-approve" onclick="cmdAct(${n}, 'approve')"${busy}>Approve</button>`
    + `<button type="button" class="cm-bt" onclick="cmdAct(${n}, 'decline')"${busy}>Decline</button></div>${note}`;
}

function cmdWaiting(list){
  if (!Array.isArray(list)) return "";
  const head = cmdHead("Waiting for you", `<b class="cm-num">${list.length}</b>`);
  if (!list.length) return head + `<p class="cm-empty">Nothing is waiting.</p>`;
  // newest on top: the server sends them oldest first (decision 0228)
  const rows = list.slice().reverse().map(w => `<li class="cm-req">
      <div class="cm-rt"><b class="cm-who" data-agent="${esc(w.from)}">${esc(cmdName(w.from))}</b>${
        w.to != null ? ` <span class="cm-arrow" aria-label="to">&rarr;</span> <span class="cm-to">${esc(w.to)}</span>` : ""}${
        cmdClock(w.asked_at, true) ? ` <time class="cm-time">${esc(cmdClock(w.asked_at, true))}</time>` : ""}</div>
      <p class="cm-text">${esc(w.summary)}</p>${cmdVerdict(w.id)}</li>`).join("");
  return head + `<ul class="cm-list cm-scroll">${rows}</ul>`;
}

function cmdSpend(s){
  if (!s) return "";
  const stats = [];
  if (s.tokens != null){
    const share = s.limit ? `${Math.round(s.tokens / s.limit * 100)}% of ${cmdTok(s.limit)}` : "";
    stats.push(cmdStat("tokens", cmdTok(s.tokens), share));
  }
  if (s.api_usd != null) stats.push(cmdStat("if paid at API rates", cmdUsd(s.api_usd)));
  if (s.spent_usd != null) stats.push(cmdStat("actually spent", cmdUsd(s.spent_usd)));
  const by = s.by_agent || {};
  const total = ["alfred", "fox"].reduce((n, a) => n + ((by[a] && by[a].tokens) || 0), 0);
  const split = ["alfred", "fox"].filter(a => by[a]).map(a => {
    const mine = by[a];
    const bits = [];
    if (mine.tokens != null) bits.push(`${cmdTok(mine.tokens)} tokens`);
    if (mine.api_usd != null) bits.push(cmdUsd(mine.api_usd));
    const width = total && mine.tokens ? (mine.tokens / total * 100).toFixed(1) : "0";
    return `<li class="cm-split-row" data-agent="${a}"><b class="cm-who">${cmdName(a)}</b><span class="cm-split-bar"><i style="--w:${width}%"></i></span><span class="cm-sub">${esc(bits.join(", "))}</span></li>`;
  }).join("");
  if (!stats.length && !split) return "";
  return cmdHead("Tokens and cost today") + `<div class="cm-trio">${stats.join("")}</div>`
    + (split ? `<ul class="cm-split">${split}</ul>` : "");
}

// when, who and to whom
function cmdRoute(l){
  return `${cmdClock(l.ts) ? `<time class="cm-time">${esc(cmdClock(l.ts))}</time> ` : ""}<b class="cm-who" data-agent="${esc(l.from)}">${esc(l.name || cmdName(l.from))}</b> <span class="cm-arrow" aria-label="to">&rarr;</span> <b class="cm-who" data-agent="${esc(l.to)}">${esc(l.to_name || cmdName(l.to))}</b>`;
}

function cmdCard(l, waiting){
  if (l.approval == null) return "";
  const w = (waiting || []).find(x => Number(x.id) === Number(l.approval));
  return `<div class="cm-inline">${w ? `<p class="cm-text">${esc(w.summary)}</p>` : ""}${cmdVerdict(l.approval)}</div>`;
}

function cmdLine(l, waiting){
  if (l.side) return cmdSide(l, waiting);
  const you = l.from === "you";
  let tag = "";
  if (you && l.why != null) tag = `<span class="cm-why">${esc(cmdWhy(l.why))}</span>`;
  else if (!you && l.model_tag) tag = `<span class="cm-tag" title="${esc(l.model || l.model_tag)}">${esc(l.model_tag)}</span>`;
  return `<li class="cm-line" data-from="${esc(l.from)}">
    <div class="cm-rt">${cmdRoute(l)}${tag}</div>
    ${cmdText(l.text, you)}${cmdCard(l, waiting)}</li>`;
}

// A side line, one agent to another: folded to one line until he opens it. An
// approval's buttons stay outside the fold, so they are never hidden.
function cmdSide(l, waiting){
  const said = String(l.text || "");
  const key = [l.ts, l.from, l.to, l.source, said.slice(0, 80)].join("|");
  return `<li class="cm-line cm-aside" data-from="${esc(l.from)}">
    <details class="cm-side" data-key="${esc(key)}"><summary class="cm-side-line">${cmdRoute(l)} <span class="cm-side-text">${esc(said.replace(/\s+/g, " ").trim())}</span></summary>
    <div class="cm-text cm-md">${renderMarkdown(said)}</div></details>${cmdCard(l, waiting)}</li>`;
}

// What was said. Yours stays plain; an agent's reply is drawn from its
// markdown, and a long one (a build report) folds to its first line, so one
// report does not fill the channel. CMD_FOLD is where a reply counts as long.
const CMD_FOLD = 480;
function cmdText(text, you){
  const said = String(text || "");
  if (you && said.length <= CMD_FOLD) return `<p class="cm-text">${esc(said)}</p>`;
  if (said.length <= CMD_FOLD) return `<div class="cm-text cm-md">${renderMarkdown(said)}</div>`;
  // a long one folds, yours (a brief) as plain text, an agent's from its markdown
  const first = said.split(/\r?\n/).find(line => line.trim()) || said;
  const whole = you ? `<p class="cm-text">${esc(said)}</p>` : `<div class="cm-text cm-md">${renderMarkdown(said)}</div>`;
  return `<details class="cm-fold"><summary class="cm-text">${esc(first.replace(/^[#\s]+/, "").slice(0, 160))}</summary>`
    + `${whole}</details>`;
}

function cmdLog(channel, waiting){
  if (!channel) return "";
  const all = channel.lines || [];
  if (!all.length) return `<p class="cm-empty">Nothing has been said today.</p>`;
  const lines = cmdOnlyMe ? all.filter(l => l.from === "you" || l.to === "you") : all;
  if (!lines.length) return `<p class="cm-empty">Nothing to or from you today.</p>`;
  return `<ol class="cm-lines">${lines.map(l => cmdLine(l, waiting)).join("")}</ol>`;
}

function cmdHours(rows){
  if (!Array.isArray(rows) || !rows.length) return "";
  const sums = rows.map(r => (r.alfred || 0) + (r.fox || 0));
  const max = Math.max(...sums);
  if (!max) return "";
  const pad = h => String(h).padStart(2, "0");
  const bars = rows.map((r, i) => {
    const fox = ((r.fox || 0) / max * 100).toFixed(1), alfred = ((r.alfred || 0) / max * 100).toFixed(1);
    const label = `${pad(r.hour)}:00, Alfred ${cmdTok(r.alfred || 0)}, Fox ${cmdTok(r.fox || 0)}`;
    return `<div class="cm-bar" title="${esc(label)}" aria-label="${esc(label)}" role="img">
      <span class="cm-stack"><i class="cm-bar-alfred" style="--h:${alfred}%"></i><i class="cm-bar-fox" style="--h:${fox}%"></i></span>
      <span class="cm-hour">${i % 3 === 0 ? pad(r.hour) : ""}</span></div>`;
  }).join("");
  const legend = `<span class="cm-leg" data-agent="alfred">Alfred</span><span class="cm-leg" data-agent="fox">Fox</span>`;
  return cmdHead("Tokens by hour", legend) + `<div class="cm-bars">${bars}</div>`;
}

function cmdPipeline(p){
  if (!p) return "";
  const counts = [["queued", "queued"], ["building", "building"], ["needs_you", "need you"], ["shipped", "shipped today"]]
    .filter(([k]) => p[k] != null).map(([k, label]) => cmdStat(label, esc(p[k])));
  let job = "";
  if (p.job && p.job.stage != null){
    const at = CMD_STAGES.findIndex(s => s.toLowerCase() === String(p.job.stage).toLowerCase());
    const steps = CMD_STAGES.map((s, i) =>
      `<li class="cm-step${i < at ? " cm-done" : ""}${i === at ? " cm-now" : ""}"${i === at ? ' aria-current="step"' : ""}><i></i><span>${s}</span></li>`).join("");
    job = `<div class="cm-job"><p class="cm-job-title">${p.job.id != null ? `<b class="cm-num">#${esc(p.job.id)}</b> ` : ""}${esc(p.job.title || "")}</p><ol class="cm-steps">${steps}</ol></div>`;
  }
  if (!counts.length && !job) return "";
  return cmdHead("Fox's pipeline") + `<div class="cm-quad">${counts.join("")}</div>${job}`;
}

function cmdDesk(d){
  if (!d) return "";
  const counts = [["sorted", "sorted"], ["flagged", "flagged"], ["needs_you", "need a reply"], ["nudges", "nudges unseen"]]
    .filter(([k]) => d[k] != null).map(([k, label]) => cmdStat(label, esc(d[k])));
  const next = d.next && d.next.name
    ? `<p class="cm-next">Next: ${esc(d.next.name)}${cmdClock(d.next.at) ? `, ${esc(cmdClock(d.next.at))}` : ""}</p>` : "";
  if (!counts.length && !next) return "";
  return cmdHead("Alfred's desk") + `<div class="cm-quad">${counts.join("")}</div>${next}`;
}

// The quiet band, from ISO times or from "HH:MM" clock times, as up to two
// spans on the strip (tonight's and tomorrow's).
function cmdQuiet(q, now){
  if (!q || q.start == null || q.end == null) return [];
  const at = (value, day) => {
    const d = cmdDate(value);
    if (d && /\d{4}-/.test(String(value))) return d;
    const m = /^(\d{1,2}):(\d{2})/.exec(String(value));
    if (!m) return null;
    const t = new Date(now);
    t.setHours(Number(m[1]), Number(m[2]), 0, 0);
    t.setDate(t.getDate() + day);
    return t;
  };
  const spans = [];
  for (const day of [-1, 0, 1]){
    const s = at(q.start, day);
    let e = at(q.end, day);
    if (!s || !e) return spans;
    if (e <= s) e = new Date(e.getTime() + CMD_DAY_MS);
    spans.push([s, e]);
    if (/\d{4}-/.test(String(q.start))) break;
  }
  return spans;
}

function cmdDay(d, nowValue){
  if (!d) return "";
  const now = cmdDate(nowValue) || new Date();
  const pos = t => Math.min(100, Math.max(0, (t - now) / CMD_DAY_MS * 100));
  const events = Array.isArray(d.events) ? d.events : [];
  const quiet = cmdQuiet(d.quiet, now).map(([s, e]) => {
    const x = pos(s), w = pos(e) - x;
    return w > 0 ? `<i class="cm-quiet" style="--x:${x.toFixed(2)}%;--w:${w.toFixed(2)}%"></i>` : "";
  }).join("");
  const rows = ["you", "alfred", "fox"].map(who => {
    const marks = events.filter(e => e.who === who).map(e => {
      const s = cmdDate(e.start);
      if (!s) return "";
      const end = cmdDate(e.end);
      const x = pos(s), w = end ? Math.max(0, pos(end) - x) : 0;
      const title = `${e.title || ""}, ${cmdClock(e.start)}`;
      return `<i class="cm-ev${w ? "" : " cm-tick"}" style="--x:${x.toFixed(2)}%;--w:${w.toFixed(2)}%" title="${esc(title)}"></i>`;
    }).join("");
    return `<div class="cm-dayrow" data-agent="${who}"><span class="cm-who">${cmdName(who)}</span><div class="cm-track">${quiet}${marks}</div></div>`;
  }).join("");
  const ticks = [0, 6, 12, 18, 24].map(h =>
    `<span class="cm-dayclock" style="--x:${(h / 24 * 100).toFixed(2)}%">${esc(cmdClock(new Date(now.getTime() + h * 3600 * 1000)))}</span>`).join("");
  const next = events.map(e => ({e, at: cmdDate(e.start)}))
    .filter(x => x.e.who === "you" && x.at && x.at >= now).sort((a, b) => a.at - b.at)[0];
  let side = "";
  if (next){
    const mins = Math.round((next.at - now) / 60000);
    side = `${esc(next.e.title || "")} in ${Math.floor(mins / 60)} h ${mins % 60} min`;
  }
  return cmdHead("Your next 24 hours", side) + `<div class="cm-day">${rows}<div class="cm-dayrow"><span></span><div class="cm-dayticks">${ticks}</div></div></div>`;
}

function cmdStudio(s){
  if (!s) return "";
  const meter = (label, pct) => {
    if (pct == null) return "";
    const v = Math.max(0, Math.min(100, Number(pct) || 0));
    const lit = Math.round(v / 100 * CMD_SEGS);
    const segs = Array.from({length: CMD_SEGS}, (_, i) => `<i${i < lit ? ' class="cm-lit"' : ""}></i>`).join("");
    return `<div class="cm-meter"><span class="cm-cap">${label}</span><span class="cm-segs" role="meter" aria-label="${label}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${v}">${segs}</span><b class="cm-num">${v}%</b></div>`;
  };
  const onoff = (label, on) => on == null ? "" : `<span class="cm-onoff${on ? " cm-on" : ""}">${label} ${on ? "on" : "off"}</span>`;
  // The pressure level sits under the used percentage it qualifies.
  const pressure = s.pressure ? `<div class="cm-pressure${s.pressure === "normal" ? "" : " cm-strained"}">Memory pressure ${esc(s.pressure)}</div>` : "";
  const meters = meter("Processor", s.cpu) + meter("Memory", s.memory) + pressure
    + meter("GPU", s.gpu) + meter("Storage", s.storage);
  const size = bytes => {
    if (bytes == null) return "";
    const giga = bytes / 1e9;
    return giga < 1 ? `${Math.round(giga * 1000)} MB` : `${giga.toFixed(1)} GB`;
  };
  const rows = (s.models || []).map(m =>
    `<div class="cm-loaded"><span class="cm-cap">${esc(m.from)}</span><span class="cm-cut" title="${esc(m.name)}">${esc(m.name)}</span><b class="cm-num">${size(m.bytes)}</b></div>`).join("");
  const models = rows ? `<div class="cm-live"><span class="cm-cap">Models in memory</span>${rows}</div>` : "";
  const spent = secs => {
    if (secs == null) return "";
    const mins = Math.floor(secs / 60);
    return mins < 60 ? `${mins} min` : `${Math.floor(mins / 60)} h ${mins % 60} min`;
  };
  const job = s.job ? `<div class="cm-live"><div class="cm-loaded"><span class="cm-cap">Fox job ${esc(s.job.id)}</span><span class="cm-cut" title="${esc(s.job.title)}">${esc(s.job.title)}</span><b class="cm-num">${spent(s.job.elapsed_s)}</b></div></div>` : "";
  const flags = onoff("Phone link", s.phone) + onoff("Voice", s.voice)
    + (s.tests_passing != null ? `<span class="cm-onoff">${esc(s.tests_passing)} tests pass</span>` : "");
  if (!meters && !models && !job && !flags) return "";
  let up = "";
  if (s.uptime_s != null){
    const days = Math.floor(s.uptime_s / 86400), hrs = Math.floor(s.uptime_s % 86400 / 3600);
    up = days ? `up ${days} ${days === 1 ? "day" : "days"} ${hrs} h` : `up ${hrs} h`;
  }
  return cmdHead("The Studio", up) + meters + models + job + (flags ? `<div class="cm-flags">${flags}</div>` : "");
}

// ---- the skeleton, built once -------------------------------------------------

function cmdBuild(){
  const root = document.createElement("div");
  root.className = "cm-page";
  root.innerHTML = `
    <p class="cm-fail" data-part="fail" role="status" hidden></p>
    <div class="cm-col cm-left">
      <section class="cm-mod cm-estate" data-part="estate" hidden>
        ${cmdHead("The Estate, live", "each icon is an agent, drag to turn")}
        <canvas class="cm-canvas" aria-label="The Estate"></canvas>
      </section>
      <section class="cm-mod" data-part="waiting" hidden></section>
      <section class="cm-mod" data-part="spend" hidden></section>
    </div>
    <div class="cm-col cm-mid">
      <section class="cm-mod cm-channel" data-part="channel" hidden>
        ${cmdHead("The channel", "you and the agents")}
        <label class="cm-only"><input type="checkbox" class="cm-only-box" onchange="cmdOnly(this.checked)"> only to me</label>
        <div class="cm-log cm-scroll" data-part="log" role="log" aria-live="polite" tabindex="0"></div>
        <div class="cm-talk">
          <div class="cm-switch" role="group" aria-label="Who gets the message">${CMD_AGENTS.map(a =>
            `<button type="button" class="cm-pick" data-agent="${a}" aria-pressed="false" onclick="cmdChoose('${a}')">${cmdName(a)}</button>`).join("")}</div>
        </div>
        <form class="cm-ask" onsubmit="event.preventDefault(); cmdSend()">
          <button type="button" class="cm-chip" onclick="cmdFlip()"></button>
          <input class="cm-cmd" type="text" autocomplete="off" aria-label="Message for the Estate">
          ${tpkHtml()}
          <button type="submit" class="cm-bt cm-send">Send</button>
        </form>
        <p class="tpk-note" role="status" hidden></p>
        <p class="cm-said" data-part="note" role="status" hidden></p>
        <p class="cm-hint">Alfred answers unless you start with Fox's name. Tab switches who gets it.</p>
      </section>
    </div>
    <div class="cm-col cm-right">
      <section class="cm-mod" data-part="hours" hidden></section>
      <section class="cm-mod" data-part="pipeline" hidden></section>
      <section class="cm-mod" data-part="desk" hidden></section>
      <section class="cm-mod" data-part="day" hidden></section>
      <section class="cm-mod" data-part="studio" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { CMD.parts[el.dataset.part] = el; });
  CMD.root = root;
  CMD.log = CMD.parts.log;
  CMD.canvas = root.querySelector(".cm-canvas");
  CMD.input = root.querySelector(".cm-cmd");
  CMD.chip = root.querySelector(".cm-chip");
  CMD.send = root.querySelector(".cm-send");
  CMD.picks = [...root.querySelectorAll(".cm-pick")];
  // the talk-model picker by Send (views/talkpick.js), for the agent the chip shows
  tpkWire(root, {
    agent: () => { const ch = cmdChannel(); return ch ? cmdTarget(CMD.input.value, ch.routing).agent : null; },
    talk: () => CMD.data && CMD.data.talk,
    keep: talk => { if (CMD.data) CMD.data.talk = talk; lgStale("command"); },
    paint: () => { cmdChip(); cmdReady(); },
  });
  root.querySelector(".cm-only-box").checked = cmdOnlyMe;
  // toggle does not bubble, so it is caught on the way down
  CMD.log.addEventListener("toggle", e => {
    const key = e.target.dataset && e.target.dataset.key;
    if (!key) return;
    if (e.target.open) CMD.open.add(key); else CMD.open.delete(key);
  }, true);
  CMD.log.addEventListener("scroll", () => {
    CMD.pinned = CMD.log.scrollHeight - CMD.log.scrollTop - CMD.log.clientHeight < CMD_PIN_SLACK;
  });
  CMD.input.addEventListener("input", () => { cmdChip(); cmdReady(); });
  CMD.input.addEventListener("keydown", e => {
    // Tab flips the chip only while the box holds text. Shift+Tab, and Tab
    // from an empty box, still move focus, so a keyboard user is never trapped.
    if (e.key === "Tab" && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey && CMD.input.value.trim()){
      e.preventDefault();
      cmdFlip();
    }
  });
}

// ---- drawing ---------------------------------------------------------------

function cmdSet(part, html){
  const el = CMD.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (CMD.html[part] !== html){ CMD.html[part] = html; el.innerHTML = html; }
}

const cmdRunning = () => typeof chatRunning !== "undefined" && !!chatRunning;

function cmdReady(){
  if (!CMD.send) return;
  const off = cmdRunning() || tpkSaving() || !CMD.input.value.trim();
  if (CMD.send.disabled !== off) CMD.send.disabled = off;
  CMD.send.title = cmdRunning() ? "A turn is running" : tpkSaving() ? "Saving the talk model" : "";
}

function cmdChannel(){
  const d = CMD.data;
  return d && !d.error && !cmdStale() ? d.channel : null;
}

function cmdChip(){
  const ch = cmdChannel();
  if (!ch || !CMD.chip) return;
  const t = cmdTarget(CMD.input.value, ch.routing);
  const tag = ch.models && ch.models[t.agent];
  const html = `<span class="cm-cap">to</span> <b class="cm-who" data-agent="${esc(t.agent)}">${esc(cmdName(t.agent))}</b>`
    + (tag ? ` <span class="cm-tag">${esc(tag)}</span>` : "") + ` <span class="cm-why">${esc(cmdWhy(t.why))}</span>`;
  if (CMD.chip.innerHTML !== html) CMD.chip.innerHTML = html;
  CMD.chip.setAttribute("aria-label", `Sends to ${cmdName(t.agent)}, ${cmdWhy(t.why)}. Press to switch.`);
  CMD.picks.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.agent === t.agent)));
  tpkPaint(CMD.root, CMD.data && CMD.data.talk, t.agent);
}

// The switcher's pick, which cmdTarget reads: it holds until he sends.
function cmdChoose(agent){
  CMD.pick = agent;
  cmdChip();
}

function cmdFlip(){
  const ch = cmdChannel();
  if (!ch) return;
  const now = cmdTarget(CMD.input.value, ch.routing).agent;
  cmdChoose(CMD_AGENTS[(CMD_AGENTS.indexOf(now) + 1) % CMD_AGENTS.length]);
}

function cmdOnly(on){
  cmdOnlyMe = !!on;
  try { localStorage.setItem(CMD_ONLY_KEY, cmdOnlyMe ? "1" : "0"); }
  catch (e) { /* the filter still works, it is just not remembered */ }
  CMD.pinned = true;
  cmdPaint(CMD.data);
}

const cmdStale = () => !!CMD.dataAt && Date.now() - CMD.dataAt > CMD_STALE_MS;

function cmdPaint(data){
  if (!CMD.root) return;
  if (data !== CMD.data){ CMD.data = data; CMD.dataAt = Date.now(); }
  const fail = !data ? "Reading the Estate."
    : data.error ? data.error
    : cmdStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  cmdSet("fail", fail ? esc(fail) : "");
  cmdSet("waiting", cmdWaiting(d.waiting));
  cmdSet("spend", cmdSpend(d.spend));
  cmdSet("hours", cmdHours(d.hours));
  cmdSet("pipeline", cmdPipeline(d.pipeline));
  cmdSet("desk", cmdDesk(d.desk));
  cmdSet("day", cmdDay(d.day, d.now));
  cmdSet("studio", cmdStudio(d.studio));
  // the Estate: hidden when the drawing script is not loaded
  const drawn = !!d.estate && typeof cmdEstSet === "function";
  CMD.parts.estate.hidden = !drawn;
  if (drawn){
    CMD.waiting = Array.isArray(d.waiting) ? d.waiting.length : null;   // the hologram's fountain (command-holo.js)
    const text = JSON.stringify([d.estate, CMD.waiting]);
    if (text !== CMD.estate){ CMD.estate = text; (typeof cmdHoloSet === "function" ? cmdHoloSet : cmdEstSet)(d.estate); }
  }
  // the channel: the log keeps its place unless it was at the newest line
  CMD.parts.channel.hidden = !d.channel;
  const log = cmdLog(d.channel, d.waiting);
  if (CMD.html.log !== log){
    CMD.html.log = log;
    CMD.log.innerHTML = log;
    CMD.log.querySelectorAll("details[data-key]").forEach(el => { el.open = CMD.open.has(el.dataset.key); });
    if (CMD.pinned) CMD.log.scrollTop = CMD.log.scrollHeight;
  }
  cmdChip();
  cmdReady();
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus,
// the caret and each scroll stood, and whether the page was already on screen.
function cmdHold(){
  const root = CMD.root;
  CMD.live = !!(root && root.isConnected);
  if (!CMD.live){ CMD.held = null; return; }
  const active = document.activeElement;
  CMD.held = {
    focus: root.contains(active) ? active : null,
    caret: active === CMD.input ? [CMD.input.selectionStart, CMD.input.selectionEnd] : null,
    scrolls: [...root.querySelectorAll(".cm-scroll, .cm-col")].map(el => [el, el.scrollTop]),
  };
}

function cmdAttach(data){
  const slot = document.getElementById("cm-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!CMD.root) cmdBuild();
  slot.replaceWith(CMD.root);
  const held = CMD.held;
  if (held){
    held.scrolls.forEach(([el, top]) => { el.scrollTop = top; });
    if (CMD.pinned) CMD.log.scrollTop = CMD.log.scrollHeight;
    if (held.focus && CMD.root.contains(held.focus)){
      held.focus.focus({preventScroll: true});
      if (held.caret) CMD.input.setSelectionRange(held.caret[0], held.caret[1]);
    }
  }
  // A page newly on screen starts the drawing; one that stayed keeps turning.
  // Its last answer is not judged stale for the time he spent on another page.
  if (!CMD.live) CMD.dataAt = Date.now();
  if (!CMD.live && typeof cmdHoloMount === "function") cmdHoloMount(CMD.canvas);   // the phone's hologram
  else if (!CMD.live && typeof cmdEstMount === "function") cmdEstMount(CMD.canvas);
  if (!CMD.timer) CMD.timer = setInterval(cmdWatch, CMD_POLL_MS);
  cmdPaint(data);
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering) and a turn that started or ended.
function cmdWatch(){
  if (!CMD.root || !CMD.root.isConnected) return;
  if (document.hidden){ CMD.dataAt = Date.now(); return; }   // no judgement while unseen
  cmdPaint(CMD.data);
}

// ---- actions ---------------------------------------------------------------

async function cmdAct(id, verb){
  CMD.busy = Number(id); CMD.note = ""; cmdPaint(CMD.data);
  let out;
  try { out = await postJSON("/api/approvals/" + Number(id) + "/" + verb, {}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  CMD.busy = 0;
  CMD.note = (out && out.error) || "";
  CMD.noteFor = Number(id);
  lgStale("command"); lgStale("approvals");
  if (typeof lgApprovalsBadge === "function") lgApprovalsBadge();
  cmdPaint(CMD.data);
  lgRedraw();
}

// Send what is in the command line through the dock's own sendChat, to the
// agent the chip shows. A leading name stays in the text.
async function cmdSend(){
  const dock = document.getElementById("dmsg");
  const text = (CMD.input && CMD.input.value || "").trim();
  if (!text) return;
  const ch = cmdChannel();
  // Decision 0174: a message is never dropped without a word.
  if (!dock || !ch || typeof sendChat !== "function")
    return cmdNote("Not sent: this page has lost the server. Reload the page and send it again.");
  if (cmdRunning()) return cmdNote("Not sent: a reply is still coming. Wait for it, or press Stop in the chat.");
  const to = cmdTarget(text, ch.routing).agent;
  cmdNote("");
  dock.value = text;
  if (typeof autogrow === "function") autogrow(dock);
  CMD.input.value = "";
  CMD.pick = null;
  CMD.pinned = true;
  cmdChip();
  chatAgentNext = to;
  const sending = sendChat(dock);
  cmdReady();
  await sending;
  lgStale("command"); lgRedraw();
  cmdReady();
  cmdUnlogged(to);
}

// A reply that never becomes a turn in the trace (a job queued for a busy Fox,
// a refusal, a command) is not drawn in the log, so it is shown under the
// command line, once the next read has had its chance.
function cmdUnlogged(to){
  const last = typeof CHAT !== "undefined" ? CHAT[CHAT.length - 1] : null;
  const said = last && last.role === "alfred" ? String(last.reply || last.text || "").trim() : "";
  if (!said) return;
  const key = cmdFlat(said).slice(0, 40);
  setTimeout(() => {
    if (CMD.log && !cmdFlat(CMD.log.innerText).includes(key))
      cmdNote(`${cmdName(last.agent || to)}: ${said}`);
  }, CMD_POLL_MS + 1500);
}

const cmdFlat = s => String(s || "").replace(/\s+/g, " ").trim();

function cmdNote(text){
  const el = CMD.parts && CMD.parts.note;
  if (!el) return;
  el.textContent = text;
  el.hidden = !text;
}

VIEWS.command = lgView(() => {
  const data = lgFetch("command", CMD_URL, CMD_POLL_MS);
  cmdHold();
  queueMicrotask(() => cmdAttach(data));
  return `<div class="cm-slot" id="cm-slot"></div>`;
});
