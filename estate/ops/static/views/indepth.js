// The Estate in depth: the shell (decision 0145).
//
// One page per room: the Manor, the Wing, the Library and the Precinct. The
// head names the room's agent, the room and his role; below it the seven
// numbered sections of the payload in its order, each framed with two corner
// ticks. How it works also holds the picker, which chooses the turn, job,
// night run or review the page describes.
//
// Data: GET /api/indepth/<room>, read through lgFetch, with ?pick=<id> once
// the picker has been used. A missing value is drawn by indNone alone, and the
// section numbers and titles come from the payload, never from this script.
// The Library and the Precinct also end with a voice block: GET
// /api/voice/<agent>, and a POST of the owner's consent (decision 0157).
//
// A room that has been built draws its own sections: its script calls
// indDraw(room, key, fn) for each, and fn(value) returns the section's HTML.
// fn is never called with a missing value. The Precinct's are
// views/indepth-precinct.js and views/indepth-precinct-works.js (decision 0146);
// the Wing's are views/indepth-wing.js and views/indepth-wing-works.js (decision 0154);
// the Manor's are views/indepth-manor.js and views/indepth-manor-works.js (decision 0155);
// the Library's are views/indepth-library.js and views/indepth-library-works.js (decision 0156).
//
// Classic script, shared global scope: every top-level name starts with ind or
// IND, and every class with id-. Its styles are views/indepth.css, pinned by
// evals/deterministic/test_indepth_page.py.

const IND_ROOMS = ["manor", "wing", "library", "precinct"];
const IND_URL = "/api/indepth/";
// What each built room draws, by "room/key", and what each room's picker holds.
const IND_DRAW = {};
const IND_PICK = {};

// The one way a missing value is drawn.
function indNone(){
  return `<span class="id-none">not recorded</span>`;
}

// A value from the payload, escaped, or indNone when it is missing.
function indValue(v){
  if (v == null || v === "") return indNone();
  return esc(v);
}

// A vitals tile's figure at the mockups' size: 382,902 tokens reads 383k, a
// dollar figure carries its sign, %, s and min stay, and a unit the tile's
// label already names (turns, calls, jobs) is left off.
function indFigure(v, unit){
  if (v == null || v === "" || !Number.isFinite(Number(v))) return indNone();
  const n = Number(v), a = Math.abs(n);
  const s = a >= 1e6 ? (n / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M"
    : a >= 1e4 ? (n / 1e3).toFixed(a >= 1e5 ? 0 : 1) + "k"
    : n.toLocaleString("en-GB", {maximumFractionDigits: a < 10 ? 2 : 1});
  if (unit === "$" || unit === "USD") return "$" + s;
  if (unit === "%") return s + "%";
  if (unit === "s" || unit === "min" || unit === "ms") return `${s} ${unit}`;
  return s;
}

// A room's script registers the function that draws one of its sections.
function indDraw(room, key, fn){
  IND_DRAW[room + "/" + key] = fn;
}

// A section's body: the room's own drawing when it has one and a value to draw.
function indBody(room, s){
  const fn = IND_DRAW[room + "/" + s.key];
  if (s.value == null || typeof fn !== "function") return indValue(s.value);
  return fn(s.value);
}

// The picker in How it works: a labelled select, disabled with no options.
function indPicker(picker){
  const p = picker || {};
  const unit = p.unit || "";
  const options = Array.isArray(p.options) ? p.options.filter(o => o) : [];
  const rows = options.length
    ? options.map(o => `<option value="${esc(o.id)}"${o.id === p.picked ? " selected" : ""}>${esc(o.label)}</option>`).join("")
    : `<option value="">no ${esc(unit)} recorded</option>`;
  return `<label class="id-pick">Pick a ${esc(unit)} `
    + `<select class="id-select" ${options.length ? "" : "disabled"}>${rows}</select></label>`;
}

// One numbered section: two corner ticks, its head and its body.
function indSection(s, picker, room){
  const key = esc(s.key);
  return `<section class="id-sec" data-section="${key}" aria-labelledby="id-h-${key}">`
    + `<i class="id-tick id-tick-a" aria-hidden="true"></i><i class="id-tick id-tick-b" aria-hidden="true"></i>`
    + `<div class="id-sec-head"><h2 class="id-sec-title" id="id-h-${key}"><span class="id-n">${esc(s.n)}</span> ${esc(s.title)}</h2>`
    + `${s.key === "works" ? indPicker(picker) : ""}</div>`
    + `<div class="id-sec-body">${indBody(room, s)}</div>`
    + `</section>`;
}

// The voice block (decision 0157), on the two rooms whose agent has one. Its
// status is read apart from the room, so a failed read costs only this block.
const IND_VOICE = {
  library: {agent: "oracle", title: "Her voice", url: "/api/voice/oracle", ref: "/api/voice/oracle/ref"},
  precinct: {agent: "gordon", title: "His voice", url: "/api/voice/gordon", ref: "/api/voice/gordon/ref"},
};
// Why the last consent click failed, by agent.
const IND_VOICE_NOTE = {};

// The consent click: the only thing on this page that writes anything.
async function indConsent(agent){
  let r = null;
  try { r = await postJSON("/api/voice/consent", {agent}); } catch(e){ r = {ok: false, error: String(e)}; }
  IND_VOICE_NOTE[agent] = r && r.ok ? "" : (r && r.error) || "That failed.";
  lgStale("indvoice-"); lgRedraw();
}

// What the block holds once the status is read. The status words are the
// payload's own: "ready" or "waiting for consent".
function indVoiceBody(room, v){
  const room_voice = IND_VOICE[room];
  if (!v) return lgLoading("the voice");
  if (v.error) return lgFailed(v);
  const note = IND_VOICE_NOTE[room_voice.agent];
  // the consent button sits above the voice, as the brief places it (decision 0157)
  return (v.marker ? "" : `<div>${uiButton(esc(v.consent), {size: "sm", onclick: `indConsent('${room_voice.agent}')`})}</div>`)
    + `<p class="id-voice-state">${indValue(v.status)}</p>`
    + `<p>Speaker: ${indValue(v.speaker)}</p>`
    + `<p class="id-voice-words">${indValue(v.transcript)}</p>`
    + (v.clip ? `<audio controls preload="none" src="${room_voice.ref}" data-slot="audio"></audio>` : "")
    + (note ? `<p>${esc(note)}</p>` : "");
}

function indVoice(room){
  const room_voice = IND_VOICE[room];
  if (!room_voice) return "";
  const v = lgFetch("indvoice-" + room_voice.agent, room_voice.url);
  return `<section class="id-sec" data-section="voice" aria-labelledby="id-h-voice">`
    + `<i class="id-tick id-tick-a" aria-hidden="true"></i><i class="id-tick id-tick-b" aria-hidden="true"></i>`
    + `<div class="id-sec-head"><h2 class="id-sec-title" id="id-h-voice">${room_voice.title}</h2></div>`
    + `<div class="id-sec-body">${indVoiceBody(room, v)}</div>`
    + `</section>`;
}

function indPage(d, room){
  const sections = Array.isArray(d.sections) ? d.sections.filter(s => s && s.key) : [];
  const tag = d.role ? `${esc(d.role)}, in depth` : "";
  return `<div class="id-page" data-room="${room}">`
    + `<header class="id-head"><h1 class="id-who">${esc(d.who || "")}</h1>`
    + `<span class="id-room">${esc(d.name || "")}</span>`
    + `<span class="id-tag">${tag}</span>`
    + `<nav class="id-acts" aria-label="${esc(d.name || "")}"><a class="id-to" href="#centre/${room}">Command</a>`
    + `<span class="id-to id-here" aria-current="page">In depth</span></nav></header>`
    + `<div class="id-grid">${sections.map(s => indSection(s, d.picker, room)).join("")}${indVoice(room)}</div>`
    + `</div>`;
}

// Choosing in the picker reads the room again for that choice.
document.addEventListener("change", e => {
  const el = e.target;
  if (!el || !el.matches || !el.matches(".id-select")) return;
  const page = el.closest(".id-page");
  if (!page) return;
  IND_PICK[page.dataset.room] = el.value;
  lgRedraw();
});

VIEWS.indepth = lgView(sub => {
  const room = IND_ROOMS.includes(sub) ? sub : "manor";
  const pick = IND_PICK[room] || "";
  const d = lgFetch("indepth-" + room + pick, IND_URL + room + (pick ? "?pick=" + encodeURIComponent(pick) : ""));
  if (!d) return `<div class="id-page" data-room="${room}">${lgLoading("the room in depth")}</div>`;
  if (d.error) return `<div class="id-page" data-room="${room}">${lgFailed(d)}</div>`;
  return indPage(d, room);
});
