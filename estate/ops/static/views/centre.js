// Each room's command centre: the shell (decision 0200).
//
// The landing page of a room (#centre/<room>; the room links in the top bar
// open it). The shell draws what every room shares: the head (the agent, the
// room, his line, In depth, Call), the chat with that one agent, and the
// "When you press Call" frame. Each room draws the rest from its own script,
// which registers itself:
//
//   ctrRoom(room, {
//     build()           -> the room's HTML. It must hold <div data-ctr="chat"></div>,
//                          where the shell puts the chat column; every element with
//                          data-part="name" is a panel the room fills.
//     paint(d, set)     -> fill the panels: set(name, html) writes one only when
//                          its HTML changed. d is GET /api/centre/<room>.
//     query()           -> optional, the data route's query ("?thread=..."), so a
//                          pick in the room reads the room again.
//     rows(d)           -> optional, extra items in the chat ({at, html}), merged
//                          with the lines by time: the room's inline cards.
//     line(row, d)      -> optional, the HTML of one chat line, to replace the shell's.
//     sent(text)        -> optional, told what the owner just sent ("show me 11").
//     slash             -> the slash commands drawn under the composer.
//     callArt           -> the HTML of the agent's call animation.
//     callCover         -> "page" (the whole page dims under the call) or "chat"
//                          (the call takes the chat column; the room stays half lit).
//   })
//
// A room with no script registered goes straight to its in-depth page.
//
// The page is built once per room and kept, as views/command.js does, so a
// typed message, the caret and each scroll survive a poll. Sending goes
// through the dock's own sendChat with chatAgentNext set to the room's agent;
// Call uses call.js's startCall and endCall, so the call runs the existing
// pipeline and voices and its turns are kept in the same chat. Next to Send is
// the shared talk-model picker (views/talkpick.js, decision 0229).
//
// Data: GET /api/centre/<room> (estate/ops/centre.py), every 5 s while open.
// A missing value is drawn by ctrNone alone: "not recorded".
//
// Classic script, shared global scope: every top-level name starts with ctr or
// CTR, and every class with ctr-. Its styles are views/centre.css.

const CTR_URL = "/api/centre/";
const CTR_POLL_MS = 5000;
const CTR_PIN_SLACK = 24;
const CTR_ROOMS_ALL = ["manor", "wing", "library", "precinct"];
const CTR_SPECS = {};
const CTR = {pages: {}, call: null, timer: null};

function ctrRoom(room, spec){ CTR_SPECS[room] = spec; }

function ctrNone(){ return `<span class="ctr-none">not recorded</span>`; }
function ctrVal(v){ return v == null || v === "" ? ctrNone() : esc(v); }

// A stored time ("2026-12-11 07:03:00", UTC without a zone, or ISO) as HH:MM here.
function ctrClock(value){
  if (!value) return "";
  const s = String(value);
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s.replace(" ", "T") + "Z");
  if (isNaN(d)) return "";
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}
function ctrTime(value){
  const s = String(value || "");
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s.replace(" ", "T") + "Z");
  return isNaN(d) ? 0 : d.getTime();
}

function ctrHead(title, side){
  return `<header class="ctr-mod-head"><h2 class="ctr-mod-title">${title}</h2>${side ? `<span class="ctr-mod-side">${side}</span>` : ""}</header>`;
}

// ---- the chat column ---------------------------------------------------------

function ctrLine(row, page){
  const spec = CTR_SPECS[page.room];
  if (spec.line){ const own = spec.line(row, page.data); if (own) return own; }
  const you = row.role === "you";
  const who = you ? "You" : esc(page.who);
  const meta = [ctrClock(row.at), row.source].filter(Boolean).map(esc).join(" &middot; ");
  return `<div class="ctr-msg${you ? " ctr-you" : ""}"><div class="ctr-msg-meta"><b>${who}</b>${meta ? " &middot; " + meta : ""}</div>`
    + `<p class="ctr-msg-text">${esc(row.text || "")}</p></div>`;
}

// The turn running now, from the dock's own CHAT, so his reply streams here.
function ctrPending(page){
  if (typeof chatRunning === "undefined" || !chatRunning || typeof CHAT === "undefined") return "";
  const last = CHAT[CHAT.length - 1];
  if (!last || !last.pending) return "";
  const said = String(last.stream || "").trim();
  return `<div class="ctr-msg ctr-live"><div class="ctr-msg-meta"><b>${esc(page.who)}</b> &middot; working</div>`
    + `<p class="ctr-msg-text">${said ? esc(said) : "&hellip;"}</p></div>`;
}

function ctrLog(page){
  const d = page.data || {};
  const chat = d.chat || {};
  const spec = CTR_SPECS[page.room];
  if (chat.rows == null) return `<p class="ctr-empty">The chat could not be read: ${ctrNone()}.</p>`;
  const items = chat.rows.map((r, i) => ({at: ctrTime(r.at), i, html: ctrLine(r, page)}));
  if (spec.rows) (spec.rows(d) || []).forEach((x, j) => items.push({at: ctrTime(x.at), i: 1e6 + j, html: x.html}));
  items.sort((a, b) => a.at - b.at || a.i - b.i);
  const body = items.length ? items.map(x => x.html).join("")
    : `<p class="ctr-empty">Nothing said yet. Write below, or press Call.</p>`;
  return body + ctrPending(page);
}

function ctrChatHtml(page){
  const spec = CTR_SPECS[page.room];
  const slash = (spec.slash || []).map(s => `<button type="button" class="ctr-slash" data-slash="${esc(s)}">${esc(s)}</button>`).join("");
  const id = "ctr-msg-" + page.room;
  const first = esc(page.who.split(" ").pop());
  return `<section class="ctr-chat" aria-label="Chat with ${esc(page.who)}">
      <div class="ctr-chat-head" data-part="chathead"></div>
      <div class="ctr-log ctr-scroll" role="log" aria-live="polite" tabindex="0"></div>
      <form class="ctr-ask">
        ${slash ? `<div class="ctr-quick"><span class="ctr-label">Quick</span><span class="ctr-slashes">${slash}</span></div>` : ""}
        <label class="ctr-label" for="${id}">Message ${first}</label>
        <p class="ctr-said" role="status" hidden></p>
        <div class="ctr-ask-row">
          <textarea id="${id}" class="ctr-input" rows="1" autocomplete="off" placeholder="Ask ${first}. Type / for commands."></textarea>
          <button type="button" class="ctr-bt ctr-call-small" data-do="call" aria-label="Call ${first}" title="Call ${first}"><span class="ctr-ring" aria-hidden="true"></span></button>
          ${tpkHtml()}
          <button type="submit" class="ctr-bt ctr-send">Send</button>
        </div>
        <p class="tpk-note" role="status" hidden></p>
      </form>
    </section>`;
}

// ---- building, keeping and painting one room's page ---------------------------

function ctrBuild(room, d){
  const spec = CTR_SPECS[room];
  const page = {room, who: d.who || "", parts: {}, html: {}, data: null, pinned: true};
  const root = document.createElement("div");
  root.className = "ctr";
  root.dataset.room = room;
  root.innerHTML = `
    <header class="ctr-head">
      <div class="ctr-id">
        <span class="ctr-orb" aria-hidden="true"></span>
        <h1 class="ctr-who">${esc(d.who || "")}</h1>
        <span class="ctr-room">${esc(d.name || "")} &middot; command</span>
        <p class="ctr-line" data-part="line"></p>
      </div>
      <nav class="ctr-acts" aria-label="${esc(d.name || "")}">
        <span class="ctr-here" aria-current="page">Command</span>
        <a class="ctr-depth" href="#indepth/${room}">In depth &rarr;</a>
        <button type="button" class="ctr-bt ctr-call" data-do="call"><span class="ctr-ring" aria-hidden="true"></span>Call ${esc((d.who || "").split(" ").pop())}</button>
      </nav>
    </header>
    <p class="ctr-fail" data-part="fail" role="status" hidden></p>
    <div class="ctr-body">${spec.build()}</div>
    <div class="ctr-callframe" hidden></div>`;
  const slot = root.querySelector('[data-ctr="chat"]');
  if (slot) slot.outerHTML = ctrChatHtml(page);
  root.querySelectorAll("[data-part]").forEach(el => { page.parts[el.dataset.part] = el; });
  page.root = root;
  page.log = root.querySelector(".ctr-log");
  page.input = root.querySelector(".ctr-input");
  page.send = root.querySelector(".ctr-send");
  page.said = root.querySelector(".ctr-said");
  page.frame = root.querySelector(".ctr-callframe");
  // the talk-model picker next to Send (views/talkpick.js): it shows and sets
  // the saved talk model of the room's agent
  tpkWire(root, {
    agent: () => page.data && page.data.agent,
    talk: () => page.data && page.data.talk,
    keep: talk => { if (page.data) page.data.talk = talk; lgStale("command"); },
    paint: () => ctrPaint(room),
  });
  if (page.log) page.log.addEventListener("scroll", () => {
    page.pinned = page.log.scrollHeight - page.log.scrollTop - page.log.clientHeight < CTR_PIN_SLACK;
  });
  const form = root.querySelector(".ctr-ask");
  if (form) form.addEventListener("submit", e => { e.preventDefault(); ctrSend(room); });
  if (page.input){
    // Dictation, autofill and some pastes fill the box with no "input" event
    // (decision 0223), so the button's look is rechecked on each of these too.
    const ready = () => ctrReady(page);
    ["input", "keyup", "change", "compositionend", "focus"].forEach(t => page.input.addEventListener(t, ready));
    page.input.addEventListener("paste", () => setTimeout(ready, 0));
    page.input.addEventListener("keydown", e => {
      if (e.isComposing || e.keyCode === 229) return;   // this Enter commits a composition
      if (e.key === "Enter" && !e.shiftKey){ e.preventDefault(); ctrSend(room); }
    });
  }
  root.addEventListener("click", e => {
    const b = e.target.closest("[data-do], [data-slash]");
    if (!b || !root.contains(b)) return;
    if (b.dataset.slash && page.input){
      page.input.value = b.dataset.slash + " ";
      page.input.focus();
      ctrReady(page);
    } else if (b.dataset.do === "call") ctrCall(room);
    else if (b.dataset.do === "mute") ctrMute();
    else if (b.dataset.do === "hangup") ctrHangUp(false);
    else if (b.dataset.do === "type") ctrHangUp(true);
  });
  CTR.pages[room] = page;
  return page;
}

function ctrSet(page, part, html){
  const el = page.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (page.html[part] !== html){ page.html[part] = html; el.innerHTML = html; }
}

const ctrRunning = () => typeof chatRunning !== "undefined" && !!chatRunning;

// Send is never `disabled`: a disabled button over text swallowed his press
// (decision 0223). An empty box, or a talk-model save in flight (decision
// 0229), only looks off; ctrSend re-reads both.
function ctrReady(page){
  if (!page.send || !page.input) return;
  const empty = !page.input.value.trim();
  if (empty && page.queued) ctrWait(page, false);
  if (empty || tpkSaving()) page.send.setAttribute("aria-disabled", "true");
  else page.send.removeAttribute("aria-disabled");
}

function ctrPaint(room){
  const page = CTR.pages[room];
  if (!page) return;
  const d = page.data;
  const fail = !d ? "Reading the room." : d.error && !d.chat ? d.error : "";
  ctrSet(page, "fail", fail ? esc(fail) : "");
  if (!d || fail) return;
  ctrSet(page, "line", d.line ? esc(d.line) : "");
  const chat = d.chat || {};
  tpkPaint(page.root, d.talk, d.agent);
  ctrSet(page, "chathead", ctrHead(chat.title ? esc(chat.title) : `Today with ${esc(page.who.split(" ").pop())}`,
    Array.isArray(chat.rows) ? `${chat.rows.length} lines` : ""));
  const log = ctrLog(page);
  if (page.log && page.html.__log !== log){
    page.html.__log = log;
    page.log.innerHTML = log;
    if (page.pinned) page.log.scrollTop = page.log.scrollHeight;
  }
  CTR_SPECS[room].paint(d, (part, html) => ctrSet(page, part, html));
  ctrReady(page);
  ctrCallPaint();
}

// Before main.js replaces #view: note focus, caret and scrolls.
function ctrHold(room){
  const page = CTR.pages[room];
  if (!page || !page.root.isConnected){ if (page) page.held = null; return; }
  const active = document.activeElement;
  page.held = {
    focus: page.root.contains(active) ? active : null,
    caret: active && active === page.input ? [page.input.selectionStart, page.input.selectionEnd] : null,
    scrolls: [...page.root.querySelectorAll(".ctr-scroll")].map(el => [el, el.scrollTop]),
  };
}

function ctrAttach(room, data){
  const slot = document.getElementById("ctr-slot");
  if (!slot) return;
  let page = CTR.pages[room];
  if (!page){
    if (!data || data.error && !data.who) return;   // build once the frame is known
    page = ctrBuild(room, data);
  }
  slot.replaceWith(page.root);
  const held = page.held;
  if (held){
    held.scrolls.forEach(([el, top]) => { el.scrollTop = top; });
    if (held.focus && page.root.contains(held.focus)){
      held.focus.focus({preventScroll: true});
      if (held.caret) page.input.setSelectionRange(held.caret[0], held.caret[1]);
    }
  }
  if (data) page.data = data;
  ctrPaint(room);
  if (!CTR.timer) CTR.timer = setInterval(ctrWatch, 1000);
}

// Each second while a room is open: the streaming reply, a finished turn, the call.
function ctrWatch(){
  const room = Object.keys(CTR.pages).find(r => CTR.pages[r].root.isConnected);
  if (!room || document.hidden) return;
  const page = CTR.pages[room];
  const log = ctrLog(page);
  if (page.log && page.html.__log !== log){
    page.html.__log = log;
    page.log.innerHTML = log;
    if (page.pinned) page.log.scrollTop = page.log.scrollHeight;
  }
  ctrReady(page);
  ctrFlush();
  ctrCallPaint();
}

// ---- sending -------------------------------------------------------------------

function ctrNote(page, text){
  if (!page.said) return;
  page.said.textContent = text;
  page.said.hidden = !text;
}

async function ctrSend(room){
  const page = CTR.pages[room];
  const dock = document.getElementById("dmsg");
  const text = (page && page.input.value || "").trim();
  if (!page) return;
  if (!text){ if (page.queued) ctrWait(page, false); return; }
  if (!dock || typeof sendChat !== "function"){
    ctrWait(page, false);
    return ctrNote(page, "Not sent: this page has lost the chat. Reload the page and send it again.");
  }
  if (ctrRunning()) return ctrWait(page, true);
  if (tpkSaving()) return ctrNote(page, "Not sent yet: the talk model is still saving. Press Send again in a moment.");
  // Never write over a draft he has in the dock's box: wait until it is gone.
  const draft = dock.value.trim();
  if (draft && draft !== text) return ctrWait(page, true, CTR_DRAFT);
  ctrWait(page, false);
  const spec = CTR_SPECS[room];
  if (spec.sent) spec.sent(text);
  dock.value = text;
  if (typeof autogrow === "function") autogrow(dock);
  page.input.value = "";
  page.pinned = true;
  chatAgentNext = page.data && page.data.agent || "alfred";
  const sending = sendChat(dock);
  ctrReady(page);
  ctrWatch();
  await sending;
  lgStale("centre-" + room);
  lgRedraw();
}

// A press while a reply is still coming keeps his text and sends it when the
// turn ends. The note is shown above Send and on the box and the button, where
// a tall box cannot clip it out of view (decision 0223).
const CTR_WAITING = "Waiting: a reply is still coming. This sends when it ends.";
const CTR_DRAFT = "Waiting: the chat box below holds another draft. This sends once that is sent or cleared.";

function ctrWait(page, on, why){
  page.queued = on;
  const note = on ? why || CTR_WAITING : "";
  if (page.input) page.input.title = note;
  if (page.send){ page.send.title = note; page.send.textContent = on ? "Queued" : "Send"; }
  ctrNote(page, note);
}

function ctrFlush(){
  if (ctrRunning()) return;
  const room = Object.keys(CTR.pages).find(r => CTR.pages[r].queued);
  if (room) ctrSend(room);   // one at a time: the next waits for this turn's end
}

if (typeof turnWatchers !== "undefined")
  turnWatchers.push(ev => { if (ev.kind === "turn_end") setTimeout(ctrFlush, 0); });

// ---- when you press Call ---------------------------------------------------------

function ctrCallAgent(room){
  const page = CTR.pages[room];
  return page && page.data && page.data.agent || "alfred";
}

async function ctrCall(room){
  if (typeof startCall !== "function") return;
  if (typeof callOn !== "undefined" && callOn){ ctrHangUp(false); return; }
  CTR.call = {room, since: typeof CHAT !== "undefined" ? CHAT.length : 0, at: Date.now(), muted: false};
  ctrCallPaint();
  if (typeof micLastHint !== "undefined") micLastHint = "";
  await startCall(ctrCallAgent(room));
  if (typeof callOn === "undefined" || !callOn){
    CTR.call = null; ctrCallPaint();
    // the reason went to the dock, which this page hides: say it here
    const page = CTR.pages[room];
    const why = typeof micLastHint !== "undefined" && micLastHint;
    if (page) ctrNote(page, "The call did not connect: " + (why || "the microphone or the voice did not start") + ".");
  }
}

function ctrMute(){
  if (!CTR.call || typeof callStream === "undefined" || !callStream) return;
  CTR.call.muted = !CTR.call.muted;
  callStream.getAudioTracks().forEach(t => { t.enabled = !CTR.call.muted; });
  ctrCallPaint();
}

function ctrHangUp(typing){
  const room = CTR.call && CTR.call.room;
  if (typeof callOn !== "undefined" && callOn && typeof endCall === "function") endCall();
  CTR.call = null;
  ctrCallPaint();
  if (room){
    lgStale("centre-" + room); lgRedraw();
    const page = CTR.pages[room];
    if (typing && page && page.input) page.input.focus();
  }
}

function ctrCallHtml(page){
  const spec = CTR_SPECS[page.room];
  const call = CTR.call;
  const secs = Math.floor((Date.now() - call.at) / 1000);
  const clock = String(Math.floor(secs / 60)).padStart(2, "0") + ":" + String(secs % 60).padStart(2, "0");
  const name = esc(page.who.split(" ").pop());
  const said = (typeof CHAT !== "undefined" ? CHAT.slice(call.since) : []).map(m => {
    const you = m.role === "user";
    const text = String(you ? m.text : (m.reply || m.text || m.stream || "")).trim();
    return text ? `<div class="ctr-tx${you ? " ctr-you" : ""}"><b>${you ? "You" : name}</b><p>${esc(text)}</p></div>` : "";
  }).join("");
  const state = typeof callOn !== "undefined" && callOn ? "live " + clock : "connecting";
  return `<div class="ctr-call-card" role="dialog" aria-label="Call with ${esc(page.who)}">
      <div class="ctr-call-top"><b>Call with ${name}</b><span class="ctr-call-state">${state}</span></div>
      <div class="ctr-call-art" aria-hidden="true">${spec.callArt || ""}</div>
      <div class="ctr-call-tx ctr-scroll"><span class="ctr-cap">Live transcript, saved to today's chat</span>${said || `<p class="ctr-empty">Just talk.</p>`}</div>
      <div class="ctr-call-btns">
        <button type="button" class="ctr-bt" data-do="mute" aria-pressed="${call.muted ? "true" : "false"}">${call.muted ? "Unmute" : "Mute"}</button>
        <button type="button" class="ctr-bt ctr-end" data-do="hangup">End call</button>
        <button type="button" class="ctr-bt" data-do="type">Switch to typing</button>
      </div></div>`;
}

function ctrCallPaint(){
  for (const page of Object.values(CTR.pages)){
    const on = !!CTR.call && CTR.call.room === page.room;
    if (CTR.call && on && typeof callOn !== "undefined" && !callOn && Date.now() - CTR.call.at > 15000){
      CTR.call = null;   // the call ended elsewhere (the dock, or a failed mic)
      const why = typeof micLastHint !== "undefined" && micLastHint;
      if (why) ctrNote(page, "The call ended: " + why + ".");
    }
    const show = !!CTR.call && CTR.call.room === page.room;
    page.root.classList.toggle("ctr-on-call", show);
    page.root.dataset.cover = CTR_SPECS[page.room].callCover || "page";
    if (!page.frame) continue;
    page.frame.hidden = !show;
    const html = show ? ctrCallHtml(page) : "";
    if (page.html.__call !== html){
      page.html.__call = html;
      page.frame.innerHTML = html;
      const tx = page.frame.querySelector(".ctr-call-tx");
      if (tx) tx.scrollTop = tx.scrollHeight;
    }
  }
}

// ---- the view --------------------------------------------------------------------

VIEWS.centre = lgView(sub => {
  const room = CTR_ROOMS_ALL.includes(sub) ? sub : "manor";
  const spec = CTR_SPECS[room];
  if (!spec){
    // no command centre for this room yet: its in-depth page instead
    queueMicrotask(() => location.replace("#indepth/" + room));
    return `<div class="ctr">${lgLoading("the room")}</div>`;
  }
  const q = spec.query ? spec.query() : "";
  const data = lgFetch("centre-" + room + q, CTR_URL + room + q, CTR_POLL_MS);
  ctrHold(room);
  queueMicrotask(() => ctrAttach(room, data));
  if (!data && !CTR.pages[room]) return `<div class="ctr">${lgLoading("the room")}</div><div id="ctr-slot"></div>`;
  return `<div class="ctr-slot" id="ctr-slot"></div>`;
});
