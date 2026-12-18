// The Estate, step 6 of 7: Memory, the memory book page (decision 0092).
//
// Three columns. On the left Alfred's strongroom and Fox's reference room
// store by store, what is set aside, what was kept each day, what has not been used in
// 30 days and the events on record. In the centre a search box and the entries
// of the picked store. On the right the picked entry with its original words,
// date, source and how sure it is, with Edit and Forget (or Confirm and Retire,
// or Keep and Reject); the latest sorting; where memories come from; what was
// used this week; and the facts and lessons that need your word.
//
// Data: GET /api/memorybook, with ?store=&q=&entry= once a store, a search or
// an entry is picked, read through lgFetch about every 5 s while the page is
// open. Any panel of the answer may be null, and any field inside one: the page
// hides it and never puts a stand-in in its place. Its writes are the owner's
// clicks on routes that already exist: POST /api/memory and
// /api/self/lesson/confirm and /retire.
//
// The page's skeleton (the search box and the edit box included) is built once
// and kept, as views/buildboard.js and views/rooms.js do: the view returns an
// empty slot, the kept skeleton is put back into it, and each panel's innerHTML
// is written only when its HTML changed, so scrolls, keyboard focus and typed
// text survive a poll.
//
// Classic script, shared global scope: every top-level name starts with mbk or
// MBK, and every class with mk-. js/memory.js owns the old Memory page.

const MBK_URL = "/api/memorybook";
const MBK_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const MBK_STALE_MS = 4 * MBK_POLL_MS;
const MBK_DEBOUNCE_MS = 250;
const MBK_MEMORY_URL = "/api/memory";
const MBK_CONFIRM_URL = "/api/self/lesson/confirm";
const MBK_RETIRE_URL = "/api/self/lesson/retire";

// What the page asks the route for. null and "" leave the parameter out, so
// the server picks its own default store and entry.
let mbkStore = null;
let mbkQuery = "";
let mbkEntry = null;

const MBK = {
  root: null, parts: {}, html: {}, search: null,
  data: null, dataAt: 0, live: false, held: null, timer: 0, qTimer: 0,
  busy: false, note: "", arm: null, editing: null, editFrom: "",
};

// ---- small formatters --------------------------------------------------------

// A date from an iso moment or a "YYYY-MM-DD" day, said the British way.
function mbkDay(value){
  if (value == null || value === "") return null;
  const s = String(value);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  // SQLite's "YYYY-MM-DD HH:MM:SS" carries no zone and is UTC, as the server reads it.
  const zoned = /(Z|[+-]\d{2}:?\d{2})$/.test(s);
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(s.replace(" ", "T") + (zoned ? "" : "Z"));
  return isNaN(d) ? null : d;
}

function mbkDate(value){
  const d = mbkDay(value);
  return d ? d.toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"}) : "";
}

function mbkClock(value){
  const d = mbkDay(value);
  return d ? d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}) : "";
}

// A moment as its date, and its time when the value carries one.
function mbkWhen(value){
  if (value == null || value === "") return "";
  const date = mbkDate(value);
  if (!date) return String(value);
  return /\d{2}:\d{2}/.test(String(value)) ? `${date}, ${mbkClock(value)}` : date;
}

const mbkPct = x => (Math.max(0, Math.min(1, Number(x) || 0)) * 100).toFixed(2) + "%";

// The number of an entry id: the part after the colon ("facts:12" is 12).
function mbkNum(id){
  const s = String(id == null ? "" : id);
  return Number(s.slice(s.indexOf(":") + 1));
}

function mbkHead(title, side){
  return `<header class="mk-mh"><h2 class="mk-title">${title}</h2>${side ? `<span class="mk-side-note">${side}</span>` : ""}</header>`;
}

// One label-and-value row.
function mbkRo(label, value){
  return `<li class="mk-ro"><span class="mk-k">${label}</span><span class="mk-v">${value}</span></li>`;
}

function mbkBtn(act, id, label, extra){
  const off = MBK.busy ? " disabled" : "";
  return `<button type="button" class="mk-bt${extra ? " " + extra : ""}" data-act="${esc(act)}" data-id="${esc(id)}"${off}>${label}</button>`;
}

// ---- the left column -------------------------------------------------------

// One button row per store: its label and its count when known.
function mbkStoreRow(s, listed){
  const on = s.key != null && String(s.key) === String(listed);
  return `<li><button type="button" class="mk-row${on ? " mk-on" : ""}" data-store="${esc(s.key)}"${on ? ' aria-current="true"' : ""}>`
    + `<span class="mk-text">${esc(s.label || s.key || "")}</span>`
    + `<span class="mk-sub">${s.count != null ? esc(s.count) : ""}</span></button></li>`;
}

function mbkStores(list, title, listed){
  if (!Array.isArray(list) || !list.length) return "";
  const rows = list.filter(s => s && s.key != null);
  if (!rows.length) return "";
  return mbkHead(title) + `<ol class="mk-list">${rows.map(s => mbkStoreRow(s, listed)).join("")}</ol>`;
}

function mbkAside(aside, listed){
  if (!aside || aside.key == null) return "";
  return mbkHead("Set aside") + `<ol class="mk-list">${mbkStoreRow(aside, listed)}</ol>`;
}

function mbkKept(kept){
  if (!Array.isArray(kept) || !kept.length) return "";
  const max = Math.max(1, ...kept.map(k => Number(k.facts) || 0));
  const bars = kept.map(k => {
    const n = Number(k.facts) || 0;
    const label = `${mbkDate(k.day) || k.day || ""}, ${n} ${n === 1 ? "fact" : "facts"}`;
    const d = mbkDay(k.day);
    return `<div class="mk-bl" title="${esc(label)}" aria-label="${esc(label)}" role="img">`
      + `<span class="mk-colbar"><i style="--h:${mbkPct(n / max)}"></i></span>`
      + `<span class="mk-day">${d ? esc(d.getDate()) : ""}</span></div>`;
  }).join("");
  const total = kept.reduce((a, k) => a + (Number(k.facts) || 0), 0);
  return mbkHead("Kept each day", `${esc(total)} in ${esc(kept.length)} days`) + `<div class="mk-bars">${bars}</div>`;
}

function mbkUnused(unused, now){
  if (unused == null) return "";
  const at = mbkClock(now);
  return mbkHead("Not used in 30 days", at ? `at ${esc(at)}` : "")
    + `<p class="mk-big">${esc(unused)}</p><p class="mk-sub">facts</p>`;
}

function mbkEvents(events){
  if (!events) return "";
  const rows = [];
  if (events.first) rows.push(mbkRo("First", esc(mbkDate(events.first))));
  if (events.last) rows.push(mbkRo("Last", esc(mbkDate(events.last))));
  const count = events.count != null ? `<p class="mk-big">${esc(events.count)}</p>` : "";
  if (!count && !rows.length) return "";
  return mbkHead("Events on record") + count + (rows.length ? `<ul class="mk-list">${rows.join("")}</ul>` : "");
}

// ---- the centre column -----------------------------------------------------

// The label of the listed store, as the server names it.
function mbkStoreLabel(stores, key){
  if (!stores) return "";
  const all = [...(Array.isArray(stores.alfred) ? stores.alfred : []), ...(Array.isArray(stores.fox) ? stores.fox : []),
    ...(stores.aside ? [stores.aside] : [])];
  const s = all.find(x => x && String(x.key) === String(key));
  return s ? (s.label || s.key || "") : "";
}

function mbkEntryRow(r, picked){
  const on = picked != null && String(r.id) === String(picked);
  const bits = [];
  if (r.uses != null) bits.push(`used ${r.uses}`);
  if (r.last_used) bits.push(`last used ${mbkDate(r.last_used)}`);
  if (!bits.length && r.when) bits.push(mbkDate(r.when));
  return `<li><button type="button" class="mk-row mk-entry${on ? " mk-on" : ""}" data-entry="${esc(r.id)}"${on ? ' aria-current="true"' : ""}>`
    + `<span class="mk-name">${esc(r.title || "")}</span>`
    + (r.text ? `<span class="mk-clamp">${esc(r.text)}</span>` : "")
    + (bits.length ? `<span class="mk-line">${bits.map(b => `<span class="mk-sub">${esc(b)}</span>`).join("")}</span>` : "")
    + `</button></li>`;
}

function mbkEntries(entries, label, picked){
  if (!entries) return "";
  const rows = Array.isArray(entries.rows) ? entries.rows.filter(r => r && r.id != null) : [];
  const total = entries.total != null ? Number(entries.total) : null;
  const head = mbkHead(label ? esc(label) : "Entries", total != null ? esc(total) : "");
  if (!rows.length) return head + `<p class="mk-empty">Nothing in this store matches.</p>`;
  const more = total != null && total > rows.length ? `<p class="mk-sub mk-more">${esc(rows.length)} of ${esc(total)}</p>` : "";
  return head + `<ol class="mk-list">${rows.map(r => mbkEntryRow(r, picked)).join("")}</ol>` + more;
}

// ---- the right column ------------------------------------------------------

function mbkSure(sure){
  if (!sure) return "";
  if (typeof sure.confirmed === "boolean") return sure.confirmed ? "Confirmed by you" : "Not confirmed";
  if (sure.confidence != null){
    const pct = `${Math.round((Number(sure.confidence) || 0) * 100)}%`;
    return sure.status ? `${pct}, ${sure.status}` : pct;
  }
  return "";
}

function mbkEntryView(entry){
  if (!entry) return "";
  const rows = [];
  if (entry.quote) rows.push(mbkRo("Original words", `<q class="mk-quote">${esc(entry.quote)}</q>`));
  if (entry.said_at) rows.push(mbkRo("Said at", esc(mbkWhen(entry.said_at))));
  if (entry.said_where) rows.push(mbkRo("Said where", esc(entry.said_where)));
  if (entry.said_by) rows.push(mbkRo("Said by", esc(entry.said_by)));
  if (entry.source) rows.push(mbkRo("Source", esc(entry.source)));
  if (entry.learnt) rows.push(mbkRo("Learnt", esc(mbkWhen(entry.learnt))));
  if (entry.uses != null) rows.push(mbkRo("Uses", esc(entry.uses)));
  if (entry.last_used) rows.push(mbkRo("Last used", esc(mbkWhen(entry.last_used))));
  const sure = mbkSure(entry.sure);
  if (sure) rows.push(mbkRo("How sure", esc(sure)));
  const jobs = Array.isArray(entry.jobs) ? entry.jobs.filter(j => j != null) : [];
  if (jobs.length) rows.push(mbkRo("Jobs", esc(jobs.join(", "))));
  const history = Array.isArray(entry.history) ? entry.history.filter(h => h && h.text) : [];
  if (history.length){
    const items = history.map(h => {
      const span = [h.from ? mbkDate(h.from) : "", h.to ? mbkDate(h.to) : ""].filter(Boolean).join(" to ");
      return `<li class="mk-old"><span class="mk-v">${esc(h.text)}</span>${span ? `<span class="mk-sub">${esc(span)}</span>` : ""}</li>`;
    }).join("");
    rows.push(mbkRo("Replaced", `<ul class="mk-items">${items}</ul>`));
  }
  return `<p class="mk-big mk-pick">${esc(entry.title || "")}</p>`
    + (entry.text ? `<p class="mk-about">${esc(entry.text)}</p>` : "")
    + (rows.length ? `<ul class="mk-list">${rows.join("")}</ul>` : "");
}

// The entry's buttons, from entry.can only.
function mbkActs(entry){
  if (!entry) return "";
  const can = Array.isArray(entry.can) ? entry.can : [];
  if (!can.length || MBK.editing === String(entry.id)) return "";
  const out = [];
  if (can.includes("edit")) out.push(mbkBtn("edit", entry.id, "Edit"));
  if (can.includes("forget")){
    const armed = MBK.arm === String(entry.id);
    out.push(mbkBtn("forget", entry.id, armed ? "Forget, sure?" : "Forget", armed ? "mk-armed" : ""));
  }
  if (can.includes("confirm")) out.push(mbkBtn("confirm", entry.id, "Confirm"));
  if (can.includes("retire")) out.push(mbkBtn("retire", entry.id, "Retire"));
  if (can.includes("keep")) out.push(mbkBtn("keep", entry.id, "Keep"));
  if (can.includes("reject")) out.push(mbkBtn("reject", entry.id, "Reject"));
  return `<div class="mk-acts">${out.join("")}</div>`;
}

// The edit box: its HTML depends only on which entry is edited, so a poll
// never rewrites it and the typed text stays.
function mbkEditBox(){
  if (MBK.editing == null) return "";
  return `<label class="mk-label" for="mk-edit">Correct this fact</label>`
    + `<textarea id="mk-edit" class="mk-edit" rows="4" spellcheck="true">${esc(MBK.editFrom)}</textarea>`
    + `<div class="mk-acts">${mbkBtn("save", MBK.editing, "Save")}${mbkBtn("cancel", MBK.editing, "Cancel")}</div>`;
}

function mbkSorting(s){
  if (!s) return "";
  const rows = [];
  if (s.exchanges != null) rows.push(mbkRo("Exchanges", esc(s.exchanges)));
  if (s.proposed != null) rows.push(mbkRo("Proposed", esc(s.proposed)));
  if (s.kept != null) rows.push(mbkRo("Kept", esc(s.kept)));
  (Array.isArray(s.dropped) ? s.dropped : []).filter(d => d && d.filter).forEach(d => {
    rows.push(mbkRo(`Dropped by ${esc(d.filter)}`, d.n != null ? esc(d.n) : ""));
  });
  if (s.waiting_rows != null) rows.push(mbkRo("Waiting", esc(s.waiting_rows)));
  const at = mbkClock(s.ts);
  if (!rows.length && !at) return "";
  return mbkHead("Latest sorting", at ? `at ${esc(at)}` : "") + (rows.length ? `<ul class="mk-list">${rows.join("")}</ul>` : "");
}

function mbkSources(sources){
  if (!Array.isArray(sources) || !sources.length) return "";
  const rows = sources.filter(s => s && s.where != null);
  if (!rows.length) return "";
  const max = Math.max(1, ...rows.map(s => Number(s.facts) || 0));
  const body = rows.map(s => {
    const n = Number(s.facts) || 0;
    return `<li class="mk-src"><span class="mk-text">${esc(s.where)}</span>`
      + `<span class="mk-track" role="img" aria-label="${esc(`${s.where}, ${n}`)}"><i style="--w:${mbkPct(n / max)}"></i></span>`
      + `<span class="mk-sub">${esc(n)}</span></li>`;
  }).join("");
  return mbkHead("Where memories come from", "open facts") + `<ul class="mk-list">${body}</ul>`;
}

function mbkUsedWeek(rows, picked){
  if (!Array.isArray(rows) || !rows.length) return "";
  const list = rows.filter(r => r && r.id != null);
  if (!list.length) return "";
  return mbkHead("Used this week") + `<ol class="mk-list">${list.map(r => mbkEntryRow(r, picked)).join("")}</ol>`;
}

function mbkNeeds(needs){
  if (!Array.isArray(needs) || !needs.length) return "";
  const list = needs.filter(n => n && n.id != null);
  if (!list.length) return "";
  const rows = list.map(n => {
    const acts = n.kind === "lesson"
      ? mbkBtn("confirm", n.id, "Confirm") + mbkBtn("retire", n.id, "Retire")
      : n.kind === "fact" ? mbkBtn("keep", n.id, "Keep") + mbkBtn("reject", n.id, "Reject") : "";
    return `<li class="mk-need">`
      + (n.title ? `<p class="mk-name">${esc(n.title)}</p>` : "")
      + (n.text ? `<p class="mk-about">${esc(n.text)}</p>` : "")
      + (n.reason ? `<p class="mk-sub mk-wrap">${esc(n.reason)}</p>` : "")
      + (n.replaces ? `<p class="mk-sub mk-wrap">would replace: ${esc(n.replaces)}</p>` : "")
      + (n.when ? `<p class="mk-sub">${esc(mbkWhen(n.when))}</p>` : "")
      + (acts ? `<div class="mk-acts">${acts}</div>` : "") + `</li>`;
  }).join("");
  return mbkHead("Needs your word", esc(list.length)) + `<ol class="mk-list">${rows}</ol>`;
}

// ---- the skeleton, built once -------------------------------------------------

function mbkBuild(){
  const root = document.createElement("div");
  root.className = "mk-page";
  root.innerHTML = `
    <p class="mk-fail" data-part="fail" role="status" hidden></p>
    <div class="mk-col mk-left">
      <section class="mk-mod" data-part="alfred" data-agent="alfred" hidden></section>
      <section class="mk-mod" data-part="fox" data-agent="fox" hidden></section>
      <section class="mk-mod" data-part="aside" hidden></section>
      <section class="mk-mod" data-part="kept" hidden></section>
      <section class="mk-mod" data-part="unused" hidden></section>
      <section class="mk-mod" data-part="events" hidden></section>
    </div>
    <div class="mk-col mk-mid">
      <section class="mk-mod mk-find" data-box="search" hidden>
        <label class="mk-label" for="mk-q">Search this store</label>
        <input id="mk-q" class="mk-q" type="search" autocomplete="off" spellcheck="false">
      </section>
      <section class="mk-mod mk-scroll" data-part="entries" hidden></section>
    </div>
    <div class="mk-col mk-right">
      <p class="mk-note" data-part="note" role="status" hidden></p>
      <section class="mk-mod" data-box="entry" hidden>
        <div data-part="entry" hidden></div>
        <div data-part="edit" hidden></div>
        <div data-part="acts" hidden></div>
      </section>
      <section class="mk-mod" data-part="sorting" hidden></section>
      <section class="mk-mod" data-part="sources" hidden></section>
      <section class="mk-mod" data-part="week" hidden></section>
      <section class="mk-mod" data-part="needs" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { MBK.parts[el.dataset.part] = el; });
  MBK.search = root.querySelector(".mk-q");
  MBK.root = root;
  // A button press (click, Enter or Space) on a store row lists it, on an
  // entry row picks it, and on an action button acts.
  root.addEventListener("click", e => {
    const store = e.target.closest("button[data-store]");
    if (store && root.contains(store)) { mbkPickStore(store.dataset.store); return; }
    const row = e.target.closest("button[data-entry]");
    if (row && root.contains(row)) { mbkPickEntry(row.dataset.entry); return; }
    const act = e.target.closest("button[data-act]");
    if (act && root.contains(act) && !act.disabled) mbkAct(act.dataset.act, act.dataset.id);
  });
  // The search waits for a pause in typing; Enter reads at once.
  MBK.search.addEventListener("input", () => {
    clearTimeout(MBK.qTimer);
    MBK.qTimer = setTimeout(mbkSearch, MBK_DEBOUNCE_MS);
  });
  MBK.search.addEventListener("keydown", e => {
    if (e.key === "Enter"){ e.preventDefault(); clearTimeout(MBK.qTimer); mbkSearch(); }
  });
}

// ---- drawing ---------------------------------------------------------------

function mbkSet(part, html){
  const el = MBK.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (MBK.html[part] !== html){ MBK.html[part] = html; el.innerHTML = html; }
}

const mbkStale = () => !!MBK.dataAt && Date.now() - MBK.dataAt > MBK_STALE_MS;

// What a focused button is, so focus can go back to its like after a redraw.
function mbkFocusKey(el){
  if (!el || !el.dataset) return null;
  if (el.dataset.store != null) return "store:" + el.dataset.store;
  if (el.dataset.entry != null) return "entry:" + el.dataset.entry;
  if (el.dataset.act != null) return "act:" + el.dataset.act + ":" + el.dataset.id;
  return null;
}

function mbkPaint(data){
  if (!MBK.root) return;
  // While a newly picked store, search or entry is read, the last answer stays on screen.
  if (!data && MBK.data) data = MBK.data;
  if (data !== MBK.data){ MBK.data = data; MBK.dataAt = Date.now(); }
  const fail = !data ? "Reading the memory."
    : data.error ? data.error
    : mbkStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  const stores = d.stores || null;
  const listed = d.store != null ? d.store : mbkStore;
  const entry = d.entry || null;
  const picked = entry ? entry.id : mbkEntry;
  // an open edit or an armed Forget belongs to one entry; a failed read keeps them
  if (!fail && MBK.editing != null && (!entry || String(entry.id) !== MBK.editing)) MBK.editing = null;
  if (!fail && MBK.arm != null && (!entry || String(entry.id) !== MBK.arm)) MBK.arm = null;
  const active = document.activeElement;
  const inside = active && MBK.root.contains(active);
  const focused = inside ? {part: active.closest("[data-part]"), key: mbkFocusKey(active)} : null;
  mbkSet("fail", fail ? esc(fail) : "");
  mbkSet("note", MBK.note ? esc(MBK.note) : "");
  mbkSet("alfred", stores ? mbkStores(stores.alfred, "Alfred's strongroom", listed) : "");
  mbkSet("fox", stores ? mbkStores(stores.fox, "Fox's reference room", listed) : "");
  mbkSet("aside", stores ? mbkAside(stores.aside, listed) : "");
  mbkSet("kept", mbkKept(d.kept));
  mbkSet("unused", mbkUnused(d.unused_30d, d.now));
  mbkSet("events", mbkEvents(d.events));
  // the search box belongs to the page: an answer never writes into it, so a
  // repaint that shows the last answer cannot blank what he typed
  const box = MBK.root.querySelector('[data-box="search"]');
  box.hidden = !d.entries;
  mbkSet("entries", mbkEntries(d.entries, mbkStoreLabel(stores, listed), picked));
  mbkSet("entry", mbkEntryView(entry));
  mbkSet("edit", entry ? mbkEditBox() : "");
  mbkSet("acts", mbkActs(entry));
  MBK.root.querySelector('[data-box="entry"]').hidden = !entry;
  mbkSet("sorting", mbkSorting(d.sorting));
  mbkSet("sources", mbkSources(d.sources));
  mbkSet("week", mbkUsedWeek(d.used_week, picked));
  mbkSet("needs", mbkNeeds(d.needs));
  if (focused && focused.key && !MBK.root.contains(document.activeElement)){
    const scope = focused.part && focused.part.isConnected ? focused.part : MBK.root;
    const again = [...scope.querySelectorAll("button")].find(b => mbkFocusKey(b) === focused.key);
    if (again) again.focus({preventScroll: true});
  }
}

function mbkSearch(){
  MBK.qTimer = 0;
  const q = MBK.search ? MBK.search.value.trim() : "";
  if (q === mbkQuery) return;
  mbkQuery = q;
  mbkEntry = null;
  lgRedraw();
}

function mbkPickStore(key){
  if (key == null || key === "") return;
  mbkStore = String(key);
  mbkQuery = "";
  mbkEntry = null;
  clearTimeout(MBK.qTimer); MBK.qTimer = 0;
  if (MBK.search) MBK.search.value = "";
  lgRedraw();
}

function mbkPickEntry(id){
  if (id == null || id === "") return;
  const s = String(id);
  // an entry from another store (Used this week) lists its own store
  const store = s.includes(":") ? s.slice(0, s.indexOf(":")) : null;
  const listed = MBK.data && MBK.data.store != null ? String(MBK.data.store) : mbkStore;
  if (store && store !== listed){ mbkStore = store; mbkQuery = ""; if (MBK.search) MBK.search.value = ""; }
  mbkEntry = s;
  lgRedraw();
}

// ---- the writes --------------------------------------------------------------

function mbkAct(act, id){
  if (id == null || id === "" || MBK.busy) return;
  const key = String(id);
  const num = mbkNum(key);
  if (act === "edit"){
    const entry = MBK.data && MBK.data.entry;
    MBK.editing = key; MBK.editFrom = entry && String(entry.id) === key ? String(entry.text || "") : "";
    MBK.arm = null;
    mbkPaint(MBK.data);
    const area = MBK.root.querySelector(".mk-edit");
    if (area){ area.focus(); area.setSelectionRange(area.value.length, area.value.length); }
    return;
  }
  if (act === "cancel"){ MBK.editing = null; mbkPaint(MBK.data); return; }
  if (act === "save"){
    const area = MBK.root.querySelector(".mk-edit");
    const content = area ? area.value.trim() : "";
    if (!content) return;
    // the box is redrawn while the post runs; it must come back with his words
    MBK.editFrom = area.value;
    mbkPost(MBK_MEMORY_URL, {action: "correct_fact", id: num, content}, true);
    return;
  }
  if (act === "forget"){
    if (MBK.arm !== key){ MBK.arm = key; mbkPaint(MBK.data); return; }
    mbkPost(MBK_MEMORY_URL, {action: "forget_fact", id: num}, true);
    return;
  }
  if (act === "confirm") mbkPost(MBK_CONFIRM_URL, {id: num}, false);
  else if (act === "retire") mbkPost(MBK_RETIRE_URL, {id: num}, false);
  else if (act === "keep") mbkPost(MBK_MEMORY_URL, {action: "confirm_pending", id: num}, false);
  else if (act === "reject") mbkPost(MBK_MEMORY_URL, {action: "reject_pending", id: num}, false);
}

// One post, then a fresh read. A corrected or forgotten fact leaves its id
// behind, so the page goes back to the store's first entry.
async function mbkPost(url, body, gone){
  MBK.busy = true; MBK.note = ""; mbkPaint(MBK.data);
  let out;
  try { out = await postJSON(url, body); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  MBK.busy = false;
  // a refused forget answers {ok: false} with no error text
  MBK.note = (out && out.error) || (out && out.ok === false ? "That did not go through. Nothing was changed." : "");
  if (!MBK.note){
    MBK.arm = null; MBK.editing = null;
    if (gone) mbkEntry = null;
  }
  lgStale("memorybook");
  mbkPaint(MBK.data);
  lgRedraw();
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus,
// the caret and each scroll stood, and whether the page was already on screen.
function mbkHold(){
  const root = MBK.root;
  MBK.live = !!(root && root.isConnected);
  if (!MBK.live){ MBK.held = null; return; }
  const active = document.activeElement;
  const focus = root.contains(active) ? active : null;
  const typed = focus && (focus.tagName === "INPUT" || focus.tagName === "TEXTAREA");
  MBK.held = {
    focus,
    caret: typed ? [focus.selectionStart, focus.selectionEnd] : null,
    scrolls: [...root.querySelectorAll(".mk-scroll, .mk-col")].map(el => [el, el.scrollTop]),
  };
}

function mbkAttach(data){
  const slot = document.getElementById("mk-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!MBK.root) mbkBuild();
  slot.replaceWith(MBK.root);
  const held = MBK.held;
  // Its last answer is not judged stale for the time he spent on another page.
  if (!MBK.live) MBK.dataAt = Date.now();
  if (!MBK.timer) MBK.timer = setInterval(mbkWatch, MBK_POLL_MS);
  mbkPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && MBK.root.contains(held.focus)){
      held.focus.focus({preventScroll: true});
      if (held.caret && held.caret[0] != null) held.focus.setSelectionRange(held.caret[0], held.caret[1]);
    }
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function mbkWatch(){
  if (!MBK.root || !MBK.root.isConnected) return;
  if (document.hidden){ MBK.dataAt = Date.now(); return; }   // no judgement while unseen
  mbkPaint(MBK.data);
}

// The route with what is picked: ?store=&q=&entry=, each part only when set.
function mbkQueryString(){
  const parts = [];
  if (mbkStore) parts.push("store=" + encodeURIComponent(mbkStore));
  if (mbkQuery) parts.push("q=" + encodeURIComponent(mbkQuery));
  if (mbkEntry) parts.push("entry=" + encodeURIComponent(mbkEntry));
  return parts.join("&");
}

VIEWS.memorybook = lgView(() => {
  const query = mbkQueryString();
  const data = query
    ? lgFetch("memorybook:" + query, MBK_URL + "?" + query, MBK_POLL_MS)
    : lgFetch("memorybook", MBK_URL, MBK_POLL_MS);
  mbkHold();
  queueMicrotask(() => mbkAttach(data));
  return `<div class="mk-slot" id="mk-slot"></div>`;
});
