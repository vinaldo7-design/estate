// The Estate, step 3 of 7: Traces, the logbook page (decision 0089).
//
// Three columns. On the left the logbook of today's turns and the tools used
// most. In the centre, for the picked turn: every loop of the turn, every
// piece of context he was given, what he said back, and the workers on its
// job. On the right today in numbers, the slowest steps, the paths worth
// keeping, the front door by channel and turns by hour.
//
// Data: GET /api/logbook (estate/ops/logbook.py), or GET /api/logbook?turn=<id>
// once a turn is picked, read through lgFetch about every 5 s while the page is
// open. Any panel of the answer may be null, and any field inside one: the
// page hides it and never puts a stand-in in its place.
//
// The page's skeleton is built once and kept, as views/command.js does: the
// view returns an empty slot, the kept skeleton is put back into it, and each
// panel's innerHTML is written only when its HTML changed, so the scroll of
// the logbook and of the centre column survive a poll.
//
// Classic script, shared global scope: every top-level name starts with lbk
// or LBK, and every class with lk-.

const LBK_URL = "/api/logbook";
const LBK_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const LBK_STALE_MS = 4 * LBK_POLL_MS;
const LBK_NAMES = {alfred: "Alfred", fox: "Fox"};
const LBK_HOUR_MARKS = [0, 6, 12, 18];

const LBK = {
  root: null, parts: {}, html: {}, turn: null,
  data: null, dataAt: 0, live: false, held: null, timer: 0,
};

// ---- small formatters --------------------------------------------------------

const lbkName = who => LBK_NAMES[who] || String(who || "");

function lbkClock(value){
  if (value == null || value === "") return "";
  const d = new Date(String(value).replace(" ", "T"));
  return isNaN(d) ? "" : d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
}

function lbkTok(n){
  const v = Number(n) || 0;
  const cut = (x, unit) => (x >= 100 ? Math.round(x) : x.toFixed(1).replace(/\.0$/, "")) + unit;
  if (v >= 1e9) return cut(v / 1e9, "B");
  if (v >= 1e6) return cut(v / 1e6, "M");
  if (v >= 1e3) return cut(v / 1e3, "k");
  return String(Math.round(v));
}

// Under a second in ms, under a minute and a half in seconds, then minutes.
function lbkDur(ms){
  if (ms == null) return "";
  const v = Math.max(0, Number(ms) || 0);
  if (v < 1000) return `${Math.round(v)} ms`;
  if (v <= 90000) return `${(v / 1000).toFixed(1)} s`;
  return `${(v / 60000).toFixed(1).replace(/\.0$/, "")} min`;
}

const lbkUsd = x => "$" + (Number(x) || 0).toFixed(2);
const lbkPct = x => (Math.max(0, Math.min(1, x)) * 100).toFixed(2) + "%";

function lbkHead(title, side){
  return `<header class="lk-mh"><h2 class="lk-title">${title}</h2>${side ? `<span class="lk-side-note">${side}</span>` : ""}</header>`;
}

function lbkStat(label, value){
  return `<div class="lk-stat"><span class="lk-cap">${label}</span><b class="lk-num">${value}</b></div>`;
}

function lbkMark(agent){
  return `<b class="lk-who" data-agent="${esc(agent)}">${esc(lbkName(agent))}</b>`;
}

// ---- the left column -------------------------------------------------------

function lbkLog(list, picked){
  if (!Array.isArray(list)) return "";
  const head = lbkHead("Logbook, today");
  if (!list.length) return head + `<p class="lk-empty">No turns yet today.</p>`;
  const rows = list.map(t => {
    const on = picked != null && String(t.id) === String(picked);
    const right = [t.open ? "running" : lbkDur(t.ms), t.tokens != null ? lbkTok(t.tokens) : ""]
      .filter(Boolean).map(x => `<span class="lk-sub">${esc(x)}</span>`).join("");
    return `<li><button type="button" class="lk-row${on ? " lk-on" : ""}" data-turn="${esc(t.id)}"${on ? ' aria-current="true"' : ""}>`
      + `<time class="lk-time">${esc(lbkClock(t.at))}</time>${lbkMark(t.agent)}`
      + `<span class="lk-text">${esc(t.title || "")}</span><span class="lk-end">${right}</span></button></li>`;
  }).join("");
  return head + `<ol class="lk-list">${rows}</ol>`;
}

function lbkTools(list){
  if (!Array.isArray(list) || !list.length) return "";
  const max = Math.max(1, ...list.map(t => Number(t.calls) || 0));
  const rows = list.map(t => `<li class="lk-cx"><span class="lk-text">${esc(t.tool)}</span>`
    + `<span class="lk-bar"><i style="--w:${lbkPct((Number(t.calls) || 0) / max)}"></i></span>`
    + `<span class="lk-sub">${esc(t.calls)}${t.failed ? `, ${esc(t.failed)} failed` : ""}</span></li>`).join("");
  return lbkHead("Tools used most") + `<ul class="lk-list">${rows}</ul>`;
}

// ---- the centre column -----------------------------------------------------

// One loop row (ROW in the decision): its number, label, room, timing bar,
// tokens in and out, and time. Rows of the turn and of a worker use it alike.
function lbkRow(r, span){
  const tool = r.kind === "tool";
  const n = r.n != null ? `<b class="lk-n">${esc(r.n)}</b>` : `<span class="lk-n lk-none"></span>`;
  const failed = tool && r.ok === false ? ` <span class="lk-tago">failed</span>` : "";
  let bar = "";
  if (r.at_ms != null && r.ms != null && span){
    // A step written after the turn closed (a worker's) stops at the track's end.
    const x = Math.max(0, Math.min(1, r.at_ms / span));
    bar = `<span class="lk-wf"><i style="--x:${lbkPct(x)};--w:${lbkPct(Math.min(r.ms / span, 1 - x))}"></i></span>`;
  }
  const tokens = r.tokens_in != null || r.tokens_out != null
    ? `${r.tokens_in != null ? lbkTok(r.tokens_in) : ""} / ${r.tokens_out != null ? lbkTok(r.tokens_out) : ""}` : "";
  return `<li class="lk-lp${tool || r.indent ? " lk-tool" : ""}">${n}`
    + `<span class="lk-text">${esc(r.label || "")}${failed}</span>`
    + `<span class="lk-room">${esc(r.room || "")}</span>`
    + `<span class="lk-track">${bar}</span>`
    + `<span class="lk-sub">${esc(tokens)}</span><span class="lk-time">${esc(lbkDur(r.ms))}</span></li>`;
}

function lbkRows(rows, span){
  return `<ol class="lk-list">${rows.map(r => lbkRow(r, span)).join("")}</ol>`;
}

function lbkTurnHead(t){
  if (!t) return "";
  const bits = [lbkClock(t.at) ? `<time class="lk-time">${esc(lbkClock(t.at))}</time>` : "", lbkMark(t.agent)];
  if (t.model) bits.push(`<span class="lk-tag">${esc(t.model)}</span>`);
  if (t.channel) bits.push(`<span class="lk-sub">${esc(t.channel)}</span>`);
  const dur = t.open ? "running" : lbkDur(t.ms);
  if (dur) bits.push(`<span class="lk-sub">${esc(dur)}</span>`);
  if (t.job != null) bits.push(`<span class="lk-sub">job ${esc(t.job)}</span>`);
  return `<p class="lk-big">${esc(t.title || "")}</p><div class="lk-line">${bits.filter(Boolean).join("")}</div>`;
}

function lbkLoops(rows, span){
  if (!Array.isArray(rows) || !rows.length) return "";
  return lbkHead("Every loop of this turn") + lbkRows(rows, span);
}

function lbkContext(c){
  if (!c || !Array.isArray(c.pieces) || !c.pieces.length) return "";
  const stack = c.pieces.map(p => `<i class="lk-seg${p.cached ? " lk-cached" : ""}" style="flex-grow:${Math.max(0, Number(p.tokens) || 0)}" title="${esc(p.what)}"></i>`).join("");
  const sums = [];
  if (c.total != null) sums.push(`${lbkTok(c.total)} tokens`);
  if (c.cached != null) sums.push(`${lbkTok(c.cached)} cached`);
  const line = sums.length ? `<p class="lk-sub">${esc(sums.join(", "))}${c.loop != null ? `, as sent in loop ${esc(c.loop)}` : ""}</p>` : "";
  const rows = c.pieces.map(p => `<li class="lk-cx lk-px"><span class="lk-text">${esc(p.what || "")}</span>`
    + `<span class="lk-room">${esc(p.source || "")}</span>`
    + `<span>${p.cached === true ? `<span class="lk-tago">cached</span>` : ""}</span>`
    + `<span class="lk-sub">${esc(lbkTok(p.tokens))}</span></li>`).join("");
  return lbkHead("Every piece of context he was given")
    + `<div class="lk-stack" role="img" aria-label="context by piece">${stack}</div>${line}<ul class="lk-list">${rows}</ul>`;
}

function lbkReply(text){
  if (text == null || text === "") return "";
  return lbkHead("What he said back") + `<p class="lk-reply">${esc(text)}</p>`;
}

function lbkWorkers(list, span){
  if (!Array.isArray(list) || !list.length) return "";
  const groups = list.map(w => {
    const bits = [];
    if (w.model) bits.push(`<span class="lk-tag">${esc(w.model)}</span>`);
    if (w.tokens_in != null || w.tokens_out != null)
      bits.push(`<span class="lk-sub">${esc(lbkTok(w.tokens_in))} / ${esc(lbkTok(w.tokens_out))}</span>`);
    const rows = Array.isArray(w.rows) && w.rows.length ? lbkRows(w.rows, span) : "";
    return `<div class="lk-grp"><h3 class="lk-gh"><span class="lk-text">${esc(w.worker || "")}</span>${bits.join("")}</h3>${rows}</div>`;
  }).join("");
  return lbkHead("Workers on this job") + groups;
}

// ---- the right column ------------------------------------------------------

function lbkNumbers(n){
  if (!n) return "";
  const stats = [];
  if (n.turns != null) stats.push(lbkStat("turns", esc(n.turns)));
  if (n.tool_calls != null) stats.push(lbkStat("tool calls", esc(n.tool_calls)));
  if (n.failed_steps != null) stats.push(lbkStat("failed steps", esc(n.failed_steps)));
  if (n.tokens != null) stats.push(lbkStat("tokens", esc(lbkTok(n.tokens))));
  if (n.api_usd != null) stats.push(lbkStat("if paid at API rates", esc(lbkUsd(n.api_usd))));
  if (n.typical_ms != null) stats.push(lbkStat("typical reply", esc(lbkDur(n.typical_ms))));
  if (!stats.length) return "";
  return lbkHead("Today in numbers") + `<div class="lk-trio">${stats.join("")}</div>`;
}

function lbkSlowest(list){
  if (!Array.isArray(list) || !list.length) return "";
  const max = Math.max(1, ...list.map(s => Number(s.ms) || 0));
  const rows = list.map(s => `<li><button type="button" class="lk-row lk-slow" data-turn="${esc(s.turn)}">`
    + `${lbkMark(s.agent)}<span class="lk-text">${esc(s.label || "")}</span>`
    + `<span class="lk-bar"><i style="--w:${lbkPct((Number(s.ms) || 0) / max)}"></i></span>`
    + `<span class="lk-time">${esc(lbkDur(s.ms))}</span></button></li>`).join("");
  return lbkHead("Slowest steps") + `<ol class="lk-list">${rows}</ol>`;
}

function lbkPaths(list){
  if (!Array.isArray(list) || !list.length) return "";
  const rows = list.map(p => `<li class="lk-path"><span class="lk-text">${esc((p.tools || []).join(" > "))}</span>`
    + `<span class="lk-sub">${esc(p.turns)} ${Number(p.turns) === 1 ? "turn" : "turns"}</span></li>`).join("");
  return lbkHead("Paths worth keeping") + `<ul class="lk-list">${rows}</ul>`;
}

function lbkDoors(list){
  if (!Array.isArray(list) || !list.length) return "";
  const max = Math.max(1, ...list.map(d => Number(d.turns) || 0));
  const rows = list.map(d => `<li class="lk-cx"><span class="lk-text">${esc(d.channel || "")}</span>`
    + `<span class="lk-bar"><i style="--w:${lbkPct((Number(d.turns) || 0) / max)}"></i></span>`
    + `<span class="lk-sub">${esc(d.turns)}</span></li>`).join("");
  return lbkHead("Front door by channel") + `<ul class="lk-list">${rows}</ul>`;
}

function lbkHours(rows){
  if (!Array.isArray(rows) || !rows.length) return "";
  const sums = rows.map(r => (Number(r.alfred) || 0) + (Number(r.fox) || 0));
  const max = Math.max(...sums);
  if (!max) return "";
  const pad = h => String(h).padStart(2, "0");
  const bars = rows.map(r => {
    const alfred = lbkPct((Number(r.alfred) || 0) / max), fox = lbkPct((Number(r.fox) || 0) / max);
    const label = `${pad(r.hour)}:00, Alfred ${Number(r.alfred) || 0}, Fox ${Number(r.fox) || 0}`;
    return `<div class="lk-bl" title="${esc(label)}" aria-label="${esc(label)}" role="img">`
      + `<span class="lk-col-stack"><i class="lk-bar-alfred" style="--h:${alfred}"></i><i class="lk-bar-fox" style="--h:${fox}"></i></span>`
      + `<span class="lk-hour">${LBK_HOUR_MARKS.includes(Number(r.hour)) ? pad(r.hour) : ""}</span></div>`;
  }).join("");
  const legend = `<span class="lk-leg" data-agent="alfred">Alfred</span><span class="lk-leg" data-agent="fox">Fox</span>`;
  return lbkHead("Turns by hour", legend) + `<div class="lk-bars">${bars}</div>`;
}

// ---- the skeleton, built once -------------------------------------------------

function lbkBuild(){
  const root = document.createElement("div");
  root.className = "lk-page";
  root.innerHTML = `
    <p class="lk-fail" data-part="fail" role="status" hidden></p>
    <div class="lk-col lk-left">
      <section class="lk-mod lk-logbook lk-scroll" data-part="log" hidden></section>
      <section class="lk-mod" data-part="tools" hidden></section>
    </div>
    <div class="lk-col lk-mid">
      <p class="lk-empty" data-part="none" hidden></p>
      <div class="lk-turn" data-part="head" hidden></div>
      <section class="lk-mod" data-part="loops" hidden></section>
      <section class="lk-mod" data-part="context" hidden></section>
      <section class="lk-mod" data-part="reply" hidden></section>
      <section class="lk-mod" data-part="workers" hidden></section>
    </div>
    <div class="lk-col lk-right">
      <section class="lk-mod" data-part="numbers" hidden></section>
      <section class="lk-mod" data-part="slowest" hidden></section>
      <section class="lk-mod" data-part="paths" hidden></section>
      <section class="lk-mod" data-part="doors" hidden></section>
      <section class="lk-mod" data-part="hours" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { LBK.parts[el.dataset.part] = el; });
  LBK.root = root;
  // A button press (click, Enter or Space) on a row with a turn picks it.
  root.addEventListener("click", e => {
    const row = e.target.closest("button[data-turn]");
    if (row && root.contains(row)) lbkPick(row.dataset.turn);
  });
}

// ---- drawing ---------------------------------------------------------------

function lbkSet(part, html){
  const el = LBK.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (LBK.html[part] !== html){ LBK.html[part] = html; el.innerHTML = html; }
}

const lbkStale = () => !!LBK.dataAt && Date.now() - LBK.dataAt > LBK_STALE_MS;

function lbkPaint(data){
  if (!LBK.root) return;
  // While a newly picked turn is read, the last answer stays on screen.
  if (!data && LBK.data) data = LBK.data;
  if (data !== LBK.data){ LBK.data = data; LBK.dataAt = Date.now(); }
  const fail = !data ? "Reading the logbook."
    : data.error ? data.error
    : lbkStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  const turn = d.turn || null;
  const span = turn && turn.span_ms ? turn.span_ms : 0;
  const picked = turn ? turn.id : LBK.turn;
  // A row is drawn again when it is picked or the day moves on. Keyboard
  // focus goes back to the same turn's row in the same list afterwards.
  const active = document.activeElement;
  const focused = active && LBK.root.contains(active) && active.dataset.turn
    ? {part: active.closest("[data-part]"), turn: active.dataset.turn} : null;
  lbkSet("fail", fail ? esc(fail) : "");
  lbkSet("log", lbkLog(d.logbook, picked));
  lbkSet("tools", lbkTools(d.tools));
  const rows = Array.isArray(d.logbook) && d.logbook.length;
  lbkSet("none", !turn && rows ? "Pick a turn from the logbook." : "");
  lbkSet("head", lbkTurnHead(turn));
  lbkSet("loops", turn ? lbkLoops(turn.rows, span) : "");
  lbkSet("context", turn ? lbkContext(turn.context) : "");
  lbkSet("reply", turn ? lbkReply(turn.reply) : "");
  lbkSet("workers", turn ? lbkWorkers(turn.workers, span) : "");
  lbkSet("numbers", lbkNumbers(d.numbers));
  lbkSet("slowest", lbkSlowest(d.slowest));
  lbkSet("paths", lbkPaths(d.paths));
  lbkSet("doors", lbkDoors(d.doors));
  lbkSet("hours", lbkHours(d.hours));
  if (focused && focused.part && !LBK.root.contains(document.activeElement)){
    const again = [...focused.part.querySelectorAll("button[data-turn]")]
      .find(row => row.dataset.turn === focused.turn);
    if (again) again.focus({preventScroll: true});
  }
}

function lbkPick(id){
  if (id == null || id === "") return;
  LBK.turn = String(id);
  lgRedraw();
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus
// and each scroll stood, and whether the page was already on screen.
function lbkHold(){
  const root = LBK.root;
  LBK.live = !!(root && root.isConnected);
  if (!LBK.live){ LBK.held = null; return; }
  const active = document.activeElement;
  LBK.held = {
    focus: root.contains(active) ? active : null,
    scrolls: [...root.querySelectorAll(".lk-scroll, .lk-col")].map(el => [el, el.scrollTop]),
  };
}

function lbkAttach(data){
  const slot = document.getElementById("lk-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!LBK.root) lbkBuild();
  slot.replaceWith(LBK.root);
  const held = LBK.held;
  // Its last answer is not judged stale for the time he spent on another page.
  if (!LBK.live) LBK.dataAt = Date.now();
  if (!LBK.timer) LBK.timer = setInterval(lbkWatch, LBK_POLL_MS);
  lbkPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && LBK.root.contains(held.focus)) held.focus.focus({preventScroll: true});
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function lbkWatch(){
  if (!LBK.root || !LBK.root.isConnected) return;
  if (document.hidden){ LBK.dataAt = Date.now(); return; }   // no judgement while unseen
  lbkPaint(LBK.data);
}

VIEWS.logbook = lgView(() => {
  const id = LBK.turn;
  const data = id == null
    ? lgFetch("logbook", LBK_URL, LBK_POLL_MS)
    : lgFetch("logbook:" + id, LBK_URL + "?turn=" + encodeURIComponent(id), LBK_POLL_MS);
  lbkHold();
  queueMicrotask(() => lbkAttach(data));
  return `<div class="lk-slot" id="lk-slot"></div>`;
});
