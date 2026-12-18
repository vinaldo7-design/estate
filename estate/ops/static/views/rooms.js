// The Estate, step 5 of 7: Overview, the rooms page (decision 0091).
//
// Three columns. On the left the rooms in their three groups, with who is in
// each, and the Estate today. In the centre the large 3D Estate
// (views/rooms-estate.js). On the right the picked room, today through the
// rooms (visits and time inside) and how work moves.
//
// Data: GET /api/rooms, read through lgFetch about every 5 s while the page is
// open. Any panel of the answer may be null, and any field inside one: the
// page hides it and never puts a stand-in in its place.
//
// The page's skeleton (the canvas included) is built once and kept, as
// views/command.js does: the view returns an empty slot, the kept skeleton is
// put back into it, and each panel's innerHTML is written only when its HTML
// changed, so the Estate keeps turning and scrolls and focus survive a poll.
//
// Classic script, shared global scope: every top-level name starts with rms or
// RMS, and every class with rm-. views/rooms-estate.js owns rmsEst and RMS_EST.

const RMS_URL = "/api/rooms";
const RMS_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const RMS_STALE_MS = 4 * RMS_POLL_MS;
const RMS_DEFAULT_ROOM = "Office";
const RMS_GROUPS = [
  {key: "alfred", label: "The Manor"},
  {key: "corridor", label: "Corridor"},
  {key: "fox", label: "The Wing"},
];
const RMS_WHO = {alfred: "Alfred is here", fox: "Fox is here"};

// What each room is for: copy about how the Estate is built, not what happened
// today, so it holds no figure: [the wing in words, one sentence]. A room not
// named here shows its name and facts only.
const RMS_ABOUT = {
  "Strongroom": ["The Manor", "Where his memory is kept: facts about you, past conversations and the skills he has learnt."],
  "Sorting room": ["The Manor", "After a reply, the conversation is sorted here into facts and episodes worth keeping."],
  "Briefing room": ["The Manor", "Before he answers, Alfred gathers the skills and context the message needs."],
  "Office": ["The Manor", "Alfred's own desk, where he thinks, uses his tools and writes his reply to you."],
  "Your in-tray": ["Corridor", "Every write Alfred or Fox wants to make waits here until you approve it."],
  "Job board": ["Corridor", "Work Alfred passes to Fox is pinned here until Fox picks it up."],
  "Logbook": ["Corridor", "Every turn is written down here, step by step, as it happens."],
  "Master switch": ["Corridor", "A change that has passed its checks and your approval is merged here."],
  "Reference room": ["The Wing", "Fox's written record: his lessons, recipes, decisions and journal."],
  "Drafting room": ["The Wing", "Fox plans a job here and cuts it into slices before anything is built."],
  "Workshop": ["The Wing", "Fox and his workers write the code here, each slice in its own copy of the repository."],
  "Workshop copy": ["The Wing", "The spare copies of the repository a worker builds a slice in, apart from the live one."],
  "Inspection bay": ["The Wing", "Tests and the blind review run here before any change is allowed near the Master switch."],
};

const RMS_HOW = "You speak at the Front door. Alfred gathers what he needs in the Briefing room and the Strongroom, "
  + "answers from his Office, and puts any write in your in-tray. A job he cannot do himself goes on the Job board "
  + "for Fox, who plans it in the Drafting room, builds it in the Winghop and tests it in the Inspection bay. "
  + "Once you approve, it is merged at the Master switch. The Logbook keeps every step.";

const RMS = {
  root: null, parts: {}, html: {}, canvas: null, pick: RMS_DEFAULT_ROOM, estate: "", estPick: null,
  data: null, dataAt: 0, live: false, held: null, timer: 0,
};

// ---- small formatters --------------------------------------------------------

// A length of time in seconds, said short: under a minute, under an hour, longer.
function rmsDur(seconds){
  if (seconds == null || seconds === "") return "";
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  if (s < 60) return `${s} s`;
  if (s < 3600){
    const m = Math.floor(s / 60), r = s % 60;
    return r ? `${m} min ${String(r).padStart(2, "0")}` : `${m} min`;
  }
  if (s < 86400){
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
  }
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  return `${d} ${d === 1 ? "day" : "days"}` + (h ? ` ${h} h` : "");
}

// The time from an iso moment to another, as a duration; "" when either is unknown.
function rmsSince(from, to){
  if (!from) return "";
  const a = new Date(String(from).replace(" ", "T"));
  const b = to ? new Date(String(to).replace(" ", "T")) : new Date();
  if (isNaN(a) || isNaN(b)) return "";
  return rmsDur((b - a) / 1000);
}

// Bytes as megabytes, one decimal place under ten.
function rmsMb(bytes){
  const mb = Math.max(0, Number(bytes) || 0) / 1e6;
  return (mb < 10 ? mb.toFixed(1).replace(/\.0$/, "") : String(Math.round(mb))) + " MB";
}

function rmsHead(title, side){
  return `<header class="rm-mh"><h2 class="rm-title">${title}</h2>${side ? `<span class="rm-side-note">${side}</span>` : ""}</header>`;
}

function rmsStat(label, value){
  return `<div class="rm-stat"><span class="rm-cap">${label}</span><b class="rm-num">${value}</b></div>`;
}

// One label-and-value row.
function rmsRo(label, value){
  return `<li class="rm-ro"><span class="rm-k">${label}</span><span class="rm-v">${value}</span></li>`;
}

// ---- the left column -------------------------------------------------------

function rmsList(rooms, picked){
  if (!Array.isArray(rooms) || !rooms.length) return "";
  const head = rmsHead("Rooms", esc(rooms.length));
  const body = RMS_GROUPS.map(g => {
    const mine = rooms.filter(r => r && r.group === g.key);
    if (!mine.length) return "";
    const rows = mine.map(r => {
      const on = String(r.name) === String(picked);
      const who = (Array.isArray(r.who) ? r.who : []).filter(w => RMS_WHO[w])
        .map(w => `<span class="rm-who" data-agent="${esc(w)}">${esc(RMS_WHO[w])}</span>`).join("");
      return `<li><button type="button" class="rm-row${on ? " rm-on" : ""}" data-room="${esc(r.name)}"${on ? ' aria-current="true"' : ""}>`
        + `<span class="rm-text">${esc(r.name || "")}</span><span class="rm-here">${who}</span></button></li>`;
    }).join("");
    return `<h3 class="rm-grp">${esc(g.label)}</h3><ol class="rm-list">${rows}</ol>`;
  }).join("");
  return head + body;
}

function rmsToday(today, now){
  if (!today) return "";
  const stats = [];
  if (today.turns != null) stats.push(rmsStat("turns", esc(today.turns)));
  if (today.jobs != null) stats.push(rmsStat("jobs", esc(today.jobs)));
  if (today.asked != null) stats.push(rmsStat("asked of you", esc(today.asked)));
  const trio = stats.length ? `<div class="rm-trio">${stats.join("")}</div>` : "";
  const rows = [];
  const up = rmsSince(today.up_since, now);
  if (up) rows.push(rmsRo("Up since", esc(up)));
  const rec = today.records;
  if (rec && rec.tables != null && rec.bytes != null)
    rows.push(rmsRo("Records kept", `${esc(rec.tables)} ${Number(rec.tables) === 1 ? "table" : "tables"}, ${esc(rmsMb(rec.bytes))}`));
  const list = rows.length ? `<ul class="rm-list">${rows.join("")}</ul>` : "";
  if (!trio && !list) return "";
  return rmsHead("The Estate today") + trio + list;
}

// ---- the right column ------------------------------------------------------

function rmsRoom(room){
  if (!room) return "";
  const about = RMS_ABOUT[room.name] || null;
  const group = about ? about[0] : "";
  const sentence = about ? about[1] : "";
  const facts = (Array.isArray(room.facts) ? room.facts : []).filter(f => f && f.k != null);
  const rows = facts.length ? `<ul class="rm-list">${facts.map(f => rmsRo(esc(f.k), esc(f.v == null ? "" : f.v))).join("")}</ul>` : "";
  return `<p class="rm-big">${esc(room.name || "")}</p>`
    + (group ? `<p class="rm-wing">${esc(group)}</p>` : "")
    + (sentence ? `<p class="rm-about">${esc(sentence)}</p>` : "")
    + rows;
}

function rmsVisits(rooms){
  if (!Array.isArray(rooms) || !rooms.length) return "";
  const seen = rooms.filter(r => r && r.visits != null && Number(r.visits) > 0);
  if (!seen.length) return "";
  const rows = seen.map(r => `<li class="rm-visit"><span class="rm-text">${esc(r.name || "")}</span>`
    + `<span class="rm-sub">${esc(r.visits)}</span>`
    + `<span class="rm-sub">${r.seconds != null ? esc(rmsDur(r.seconds)) : ""}</span></li>`).join("");
  return rmsHead("Today through the rooms", "visits, time inside") + `<ol class="rm-list">${rows}</ol>`;
}

function rmsHow(){
  return rmsHead("How work moves") + `<p class="rm-about">${esc(RMS_HOW)}</p>`;
}

// ---- the skeleton, built once -------------------------------------------------

function rmsBuild(){
  const root = document.createElement("div");
  root.className = "rm-page";
  root.innerHTML = `
    <p class="rm-fail" data-part="fail" role="status" hidden></p>
    <div class="rm-col rm-left">
      <section class="rm-mod rm-rooms rm-scroll" data-part="list" hidden></section>
      <section class="rm-mod" data-part="today" hidden></section>
    </div>
    <div class="rm-col rm-mid">
      <section class="rm-mod rm-estate" data-part="estate" hidden>
        ${rmsHead("The Estate", "pick a room on the left")}
        <canvas class="rm-canvas" aria-label="The Estate"></canvas>
      </section>
    </div>
    <div class="rm-col rm-right">
      <section class="rm-mod" data-part="room" hidden></section>
      <section class="rm-mod" data-part="visits" hidden></section>
      <section class="rm-mod" data-part="how" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { RMS.parts[el.dataset.part] = el; });
  RMS.canvas = root.querySelector(".rm-canvas");
  RMS.root = root;
  // A button press (click, Enter or Space) on a room row picks it.
  root.addEventListener("click", e => {
    const row = e.target.closest("button[data-room]");
    if (row && root.contains(row)) rmsPick(row.dataset.room);
  });
}

// ---- drawing ---------------------------------------------------------------

function rmsSet(part, html){
  const el = RMS.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (RMS.html[part] !== html){ RMS.html[part] = html; el.innerHTML = html; }
}

const rmsStale = () => !!RMS.dataAt && Date.now() - RMS.dataAt > RMS_STALE_MS;

function rmsPaint(data){
  if (!RMS.root) return;
  if (data !== RMS.data){ RMS.data = data; RMS.dataAt = Date.now(); }
  const fail = !data ? "Reading the rooms."
    : data.error ? data.error
    : rmsStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  const rooms = Array.isArray(d.rooms) ? d.rooms : [];
  const picked = rooms.find(r => r && String(r.name) === String(RMS.pick)) || null;
  // Keyboard focus goes back to the same room's row after a redraw.
  const active = document.activeElement;
  const focused = active && RMS.root.contains(active) && active.dataset.room ? active.dataset.room : null;
  rmsSet("fail", fail ? esc(fail) : "");
  rmsSet("list", rmsList(rooms, RMS.pick));
  rmsSet("today", rmsToday(d.today, d.now));
  rmsSet("room", rmsRoom(picked));
  rmsSet("visits", rmsVisits(rooms));
  rmsSet("how", fail ? "" : rmsHow());
  // the Estate: hidden when it is null or the drawing script is not loaded;
  // the canvas itself is never rebuilt
  const drawn = !!d.estate && typeof rmsEstSet === "function";
  RMS.parts.estate.hidden = !drawn;
  if (drawn){
    const text = JSON.stringify(d.estate);
    if (text !== RMS.estate){ RMS.estate = text; rmsEstSet(d.estate); }
    if (RMS.estPick !== RMS.pick && typeof rmsEstPick === "function"){ RMS.estPick = RMS.pick; rmsEstPick(RMS.pick); }
  }
  if (focused && !RMS.root.contains(document.activeElement)){
    const again = [...RMS.root.querySelectorAll("button[data-room]")].find(b => b.dataset.room === focused);
    if (again) again.focus({preventScroll: true});
  }
}

function rmsPick(name){
  if (name == null || name === "") return;
  RMS.pick = String(name);
  rmsPaint(RMS.data);
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus
// and each scroll stood, and whether the page was already on screen.
function rmsHold(){
  const root = RMS.root;
  RMS.live = !!(root && root.isConnected);
  if (!RMS.live){ RMS.held = null; return; }
  const active = document.activeElement;
  RMS.held = {
    focus: root.contains(active) ? active : null,
    scrolls: [...root.querySelectorAll(".rm-scroll, .rm-col")].map(el => [el, el.scrollTop]),
  };
}

function rmsAttach(data){
  const slot = document.getElementById("rm-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!RMS.root) rmsBuild();
  slot.replaceWith(RMS.root);
  const held = RMS.held;
  // A page newly on screen starts the drawing; one that stayed keeps turning.
  // Its last answer is not judged stale for the time he spent on another page.
  if (!RMS.live) RMS.dataAt = Date.now();
  if (!RMS.live && typeof rmsEstMount === "function") rmsEstMount(RMS.canvas);
  if (!RMS.timer) RMS.timer = setInterval(rmsWatch, RMS_POLL_MS);
  rmsPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && RMS.root.contains(held.focus)) held.focus.focus({preventScroll: true});
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function rmsWatch(){
  if (!RMS.root || !RMS.root.isConnected) return;
  if (document.hidden){ RMS.dataAt = Date.now(); return; }   // no judgement while unseen
  rmsPaint(RMS.data);
}

VIEWS.overview = lgView(() => {
  const data = lgFetch("rooms", RMS_URL, RMS_POLL_MS);
  rmsHold();
  queueMicrotask(() => rmsAttach(data));
  return `<div class="rm-slot" id="rm-slot"></div>`;
});
