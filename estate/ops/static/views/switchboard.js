// The Estate, step 7 of 7: Settings, the switchboard page (decision 0093).
//
// Three columns. On the left the section list, the recent changes and the
// records on disk. In the centre the models table, who pays (the plan or the
// API, the daily token limit, builders at once, the supervisor) and what they
// may do (the permission ladder). On the right the voices, quiet hours, the
// services, the phone and the master switch.
//
// Data: GET /api/switchboard, read through lgFetch about every 5 s while the
// page is open. Any panel of the answer may be null, and any field inside one:
// the page hides it and never puts a stand-in in its place. Its writes are the
// owner's clicks on routes that already exist: POST /api/route, /api/ladder
// and /api/chat/stop. Nothing here changes a model, a voice, a service or a
// phone key: those rows are read-only and link to the page that owns them.
//
// The page's skeleton (the stop button included) is built once and kept, as
// views/memorybook.js does: the view returns an empty slot, the kept skeleton
// is put back into it, and each panel's innerHTML is written only when its
// HTML changed, so scrolls and keyboard focus survive a poll. An armed button
// and a refusal live in SWB, not in the answer, so a poll leaves them alone.
//
// Classic script, shared global scope: every top-level name starts with swb or
// SWB, and every class with sb-. views.js owns the old Behaviour page.

const SWB_URL = "/api/switchboard";
const SWB_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const SWB_STALE_MS = 4 * SWB_POLL_MS;
// How long a first press stays armed before it needs pressing again.
const SWB_ARM_MS = 4000;
const SWB_ROUTE_URL = "/api/route";
const SWB_LADDER_URL = "/api/ladder";
const SWB_STOP_URL = "/api/chat/stop";

// Each panel's title, in the order the section list names them.
const SWB_TITLES = {
  changes: "Recent changes", records: "Records", models: "Models", paid: "Paid by",
  may: "What they may do", voices: "Voices", quiet: "Quiet hours", services: "Services",
  phone: "Phone", master: "Master switch",
};

const SWB = {
  root: null, parts: {}, html: {}, stop: null,
  data: null, dataAt: 0, live: false, held: null, timer: 0,
  busy: false, payArm: null, payTimer: 0, payNote: "", mayNote: "",
  stopArm: false, stopTimer: 0, stopNote: "",
};

// ---- small formatters --------------------------------------------------------

// An iso moment as a Date; one with no zone is UTC, as the server writes it.
function swbDay(value){
  if (value == null || value === "") return null;
  const s = String(value);
  const zoned = /(Z|[+-]\d{2}:?\d{2})$/.test(s);
  const d = new Date(s.replace(" ", "T") + (zoned ? "" : "Z"));
  return isNaN(d) ? null : d;
}

function swbClock(value){
  const d = swbDay(value);
  return d ? d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}) : "";
}

// A moment as its date and time, the British way.
function swbWhen(value){
  const d = swbDay(value);
  if (!d) return value == null ? "" : String(value);
  return d.toLocaleDateString("en-GB", {day: "numeric", month: "short"}) + ", " + swbClock(value);
}

const swbNum = n => Number(n).toLocaleString("en-GB");

// Bytes as B, KB, MB or GB, in steps of 1024.
function swbBytes(n){
  let v = Number(n);
  if (!isFinite(v) || v < 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (v >= 1024 && i < units.length - 1){ v /= 1024; i += 1; }
  return `${i && v < 10 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

function swbHead(title, side){
  return `<header class="sb-mh"><h2 class="sb-title">${title}</h2>${side ? `<span class="sb-side-note">${side}</span>` : ""}</header>`;
}

// One label-and-value row.
function swbRo(label, value, sub){
  return `<li class="sb-ro"><span class="sb-k">${label}</span><span class="sb-v">${value}`
    + `${sub ? `<span class="sb-sub sb-wrap">${sub}</span>` : ""}</span></li>`;
}

// A switch: on, off, or (null) not drawn. Read-only unless it sits in a button.
function swbSwitch(on, name){
  if (on == null) return "";
  return `<span class="sb-sw${on ? " sb-sw-on" : ""}" role="img" aria-label="${esc(name)}, ${on ? "on" : "off"}"></span>`;
}

function swbBtn(act, attrs, label, extra){
  const off = SWB.busy ? " disabled" : "";
  return `<button type="button" class="sb-bt${extra ? " " + extra : ""}" data-act="${esc(act)}" ${attrs}${off}>${label}</button>`;
}

function swbNote(text){
  return text ? `<p class="sb-note" role="status">${esc(text)}</p>` : "";
}

// ---- the left column -------------------------------------------------------

// One button per panel that is drawn: it scrolls that panel into view.
function swbSections(drawn, now){
  if (!drawn || !drawn.length) return "";
  const at = swbClock(now);
  const rows = drawn.map(part => `<li><button type="button" class="sb-row" data-goto="${esc(part)}">`
    + `<span class="sb-text">${esc(SWB_TITLES[part])}</span></button></li>`).join("");
  return swbHead("Settings", at ? `at ${esc(at)}` : "") + `<ol class="sb-list">${rows}</ol>`;
}

function swbChanges(changes){
  if (!Array.isArray(changes) || !changes.length) return "";
  const rows = changes.filter(c => c && c.what).map(c => `<li class="sb-change">`
    + `<span class="sb-v">${esc(c.what)}</span>`
    + (c.ts ? `<span class="sb-sub">${esc(swbWhen(c.ts))}</span>` : "") + `</li>`).join("");
  if (!rows) return "";
  return swbHead("Recent changes") + `<p class="sb-sub sb-wrap">Changes made on this page and the old settings pages.</p>`
    + `<ol class="sb-list">${rows}</ol>`;
}

function swbRecords(records){
  if (!records) return "";
  const rows = Array.isArray(records.rows) ? records.rows.filter(r => r && r.key != null) : [];
  const total = records.total_bytes != null ? swbBytes(records.total_bytes) : "";
  if (!rows.length && !total) return "";
  const body = rows.map(r => swbRo(esc(r.label || r.key), r.bytes != null ? esc(swbBytes(r.bytes)) : "")).join("");
  return swbHead("Records", total ? esc(total) : "") + (body ? `<ul class="sb-list">${body}</ul>` : "");
}

// ---- the centre column -----------------------------------------------------

function swbModels(models){
  if (!models) return "";
  const rows = Array.isArray(models.rows) ? models.rows.filter(r => r && r.work) : [];
  const groups = [["alfred", "Alfred"], ["fox", "Fox"]].map(([agent, name]) => {
    const mine = rows.filter(r => r.agent === agent);
    if (!mine.length) return "";
    return `<tbody data-agent="${agent}"><tr><th class="sb-group" colspan="3" scope="colgroup">${name}</th></tr>`
      + mine.map(r => `<tr><td class="sb-v">${esc(r.work)}</td><td class="sb-model">${esc(r.model || "")}</td>`
        + `<td class="sb-sub sb-wrap">${esc(r.why || "")}</td></tr>`).join("") + `</tbody>`;
  }).join("");
  const retry = Array.isArray(models.retry) ? models.retry.filter(Boolean) : [];
  const table = groups ? `<table class="sb-table"><thead><tr><th scope="col">Work</th><th scope="col">Model</th>`
    + `<th scope="col">Why</th></tr></thead>${groups}</table>` : "";
  return swbHead("Models", models.routing ? `routing ${esc(models.routing)}` : "") + table
    + (retry.length >= 2 ? `<p class="sb-sub sb-wrap">A failed slice is retried one model up: ${esc(retry.join(", "))}</p>` : "")
    + `<p class="sb-more"><a class="sb-link" href="#models">Change a model</a></p>`;
}

// One way to pay: the one in use is a plain row, the other a button that asks once.
function swbPayRow(route, label, on, offered){
  const sw = swbSwitch(on, label);
  if (on || !offered) return `<li class="sb-ro sb-pay"><span class="sb-k">${label}</span><span class="sb-v"></span>${sw}</li>`;
  const armed = SWB.payArm === route;
  const ask = route === "api" ? "Switch to the API?" : "Switch to the Claude plan?";
  return `<li>${swbBtn("route", `data-route="${route}" aria-pressed="false"`,
    `<span class="sb-k">${label}</span><span class="sb-v">${armed ? ask : ""}</span>${sw}`,
    "sb-ro sb-pay" + (armed ? " sb-armed" : ""))}</li>`;
}

function swbPaid(paid){
  if (!paid) return "";
  const rows = [
    swbPayRow("plan", "Claude plan", paid.route === "plan", paid.plan_available !== false),
    swbPayRow("api", "API", paid.route === "api", true),
  ];
  if (paid.limit != null){
    const used = paid.tokens_today != null && Number(paid.limit) > 0
      ? `${Math.round(Number(paid.tokens_today) / Number(paid.limit) * 100)}% used today` : "";
    rows.push(swbRo("Daily token limit", esc(swbNum(paid.limit)), used ? esc(used) : ""));
  }
  if (paid.builders != null) rows.push(swbRo("Builders at once", `up to ${esc(paid.builders)}`));
  const sup = paid.supervisor;
  if (sup && sup.event) rows.push(swbRo("Supervisor", esc(sup.event), sup.ts ? esc(swbWhen(sup.ts)) : ""));
  return swbHead("Paid by") + `<ul class="sb-list">${rows.join("")}</ul>` + swbNote(SWB.payNote);
}

// A rung as it reads: earned is allowed, ask is ask me, the rest as themselves.
function swbTag(rung){
  if (rung === "earned") return `<span class="sb-tag sb-tago">allowed</span>`;
  if (rung === "ask") return `<span class="sb-tag sb-tagw">ask me</span>`;
  return `<span class="sb-tag">${esc(rung || "")}</span>`;
}

function swbClass(c, may){
  const rungs = Array.isArray(may.rungs) ? may.rungs : [];
  const at = rungs.indexOf(c.rung);
  const up = at >= 0 && at + 1 < rungs.length ? rungs[at + 1] : null;
  const down = at > 0 ? rungs[at - 1] : null;
  const upOk = up != null && (up !== "earned" || (c.proposed && !c.capped));
  const acts = [];
  if (may.enabled){
    if (upOk) acts.push(swbBtn("ladder", `data-klass="${esc(c.klass)}" data-rung="${esc(up)}"`, "Up"));
    if (down != null) acts.push(swbBtn("ladder", `data-klass="${esc(c.klass)}" data-rung="${esc(down)}"`, "Down"));
  }
  const count = c.count != null && may.after != null ? `${c.count} of ${may.after}` : "";
  const days = c.days != null ? `${c.days} ${c.days === 1 ? "day" : "days"}` : "";
  return `<li class="sb-may">`
    + `<div class="sb-may-head"><span class="sb-name">${esc(c.label || c.klass)}</span>${swbTag(c.rung)}</div>`
    + (c.covers ? `<p class="sb-sub sb-wrap">${esc(c.covers)}</p>` : "")
    + (count || days ? `<p class="sb-sub">${esc([count, days].filter(Boolean).join(", "))}</p>` : "")
    + (c.capped ? `<p class="sb-sub sb-wrap">${esc(c.capped)}</p>` : "")
    + (acts.length ? `<div class="sb-acts">${acts.join("")}</div>` : "") + `</li>`;
}

function swbMay(may){
  if (!may) return "";
  const list = Array.isArray(may.classes) ? may.classes.filter(c => c && c.klass) : [];
  const side = may.after != null && may.over_days != null ? `${esc(may.after)} clean in ${esc(may.over_days)} days` : "";
  return swbHead("What they may do", side)
    + (may.enabled ? "" : `<p class="sb-empty">The permission ladder is off.</p>`)
    + (list.length ? `<ol class="sb-list">${list.map(c => swbClass(c, may)).join("")}</ol>` : "")
    + swbNote(SWB.mayNote);
}

// ---- the right column ------------------------------------------------------

function swbVoices(voices){
  if (!voices) return "";
  const rows = [];
  if (voices.alfred && voices.alfred.voice) rows.push(swbRo("Alfred", esc(voices.alfred.voice)));
  if (voices.fox) rows.push(swbRo("Fox", voices.fox.ready ? "from your recording" : "not set"));
  if (!rows.length) return "";
  return swbHead("Voices") + `<ul class="sb-list">${rows.join("")}</ul>`
    + `<p class="sb-more"><a class="sb-link" href="#fox">Fox's voice</a></p>`;
}

function swbQuiet(quiet){
  if (!quiet) return "";
  const rows = [];
  if (quiet.from) rows.push(swbRo("From", esc(quiet.from)));
  if (quiet.to) rows.push(swbRo("To", esc(quiet.to)));
  if (!rows.length) return "";
  return swbHead("Quiet hours") + `<ul class="sb-list">${rows.join("")}</ul>`;
}

function swbServices(services){
  if (!services) return "";
  const rows = (Array.isArray(services.rows) ? services.rows : []).filter(r => r && r.key != null).map(r => {
    const name = r.label || r.key;
    return `<li class="sb-ro sb-pay"><span class="sb-k">${esc(name)}</span><span class="sb-v"></span>${swbSwitch(r.on, name)}</li>`;
  }).join("");
  const side = services.running != null ? `${esc(services.running)} running` : "";
  if (!rows && !side) return "";
  return swbHead("Services", side) + (rows ? `<ul class="sb-list">${rows}</ul>` : "");
}

function swbPhone(phone){
  if (!phone) return "";
  const keys = Array.isArray(phone.keys) ? phone.keys.filter(k => k && k.name) : [];
  const names = keys.map(k => k.name).join(", ");
  return swbHead("Phone", phone.linked ? "linked" : "no live key")
    + `<ul class="sb-list">${swbRo("Keys", esc(keys.length), names ? esc(names) : "")}</ul>`;
}

// Who is running now; the stop button itself sits in the kept skeleton.
function swbMaster(master){
  if (!master) return "";
  const who = [["Alfred", master.alfred], ["Fox", master.fox]].filter(([, a]) => a && a.running).map(([n]) => n);
  return swbHead("Master switch")
    + `<ul class="sb-list">${swbRo("Running now", who.length ? esc(who.join(" and ")) : "nobody")}</ul>`
    + `<p class="sb-sub sb-wrap">Stops the running turn of Alfred and of Fox at its next step. `
    + `A stopped build is marked cancelled on the job board.</p>`;
}

// ---- the skeleton, built once -------------------------------------------------

function swbBuild(){
  const root = document.createElement("div");
  root.className = "sb-page";
  root.innerHTML = `
    <p class="sb-fail" data-part="fail" role="status" hidden></p>
    <div class="sb-col sb-left">
      <section class="sb-mod" data-part="sections" hidden></section>
      <section class="sb-mod" data-part="changes" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="records" tabindex="-1" hidden></section>
    </div>
    <div class="sb-col sb-mid">
      <section class="sb-mod" data-part="models" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="paid" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="may" tabindex="-1" hidden></section>
    </div>
    <div class="sb-col sb-right">
      <section class="sb-mod" data-part="voices" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="quiet" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="services" tabindex="-1" hidden></section>
      <section class="sb-mod" data-part="phone" tabindex="-1" hidden></section>
      <section class="sb-mod sb-master" data-box="master" tabindex="-1">
        <div data-part="master" hidden></div>
        <button type="button" class="sb-bt sb-stop" data-act="stop">STOP EVERYTHING</button>
        <p class="sb-note" data-part="stopnote" role="status" hidden></p>
      </section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { SWB.parts[el.dataset.part] = el; });
  SWB.stop = root.querySelector(".sb-stop");
  SWB.root = root;
  // A press on a section entry goes to its panel; on an action button, acts.
  root.addEventListener("click", e => {
    const go = e.target.closest("button[data-goto]");
    if (go && root.contains(go)) { swbGoto(go.dataset.goto); return; }
    const act = e.target.closest("button[data-act]");
    if (act && root.contains(act) && !act.disabled) swbAct(act);
  });
  // The armed stop clears when focus leaves it. The check waits a turn, so a
  // redraw that takes the page out and puts it back (focus restored) is not a blur.
  SWB.stop.addEventListener("blur", () => {
    setTimeout(() => { if (SWB.stopArm && document.activeElement !== SWB.stop) swbDisarmStop(); }, 0);
  });
}

// ---- drawing ---------------------------------------------------------------

function swbSet(part, html){
  const el = SWB.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (SWB.html[part] !== html){ SWB.html[part] = html; el.innerHTML = html; }
}

const swbStale = () => !!SWB.dataAt && Date.now() - SWB.dataAt > SWB_STALE_MS;

// What a focused button is, so focus can go back to its like after a redraw.
function swbFocusKey(el){
  if (!el || !el.dataset) return null;
  if (el.dataset.goto != null) return "goto:" + el.dataset.goto;
  if (el.dataset.act === "route") return "route:" + el.dataset.route;
  if (el.dataset.act === "ladder") return "ladder:" + el.dataset.klass + ":" + el.dataset.rung;
  return null;
}

function swbPaint(data){
  if (!SWB.root) return;
  if (!data && SWB.data) data = SWB.data;
  if (data !== SWB.data){ SWB.data = data; SWB.dataAt = Date.now(); }
  const fail = !data ? "Reading the settings."
    : data.error ? data.error
    : swbStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  const active = document.activeElement;
  const inside = active && SWB.root.contains(active);
  const focused = inside ? {part: active.closest("[data-part]"), key: swbFocusKey(active)} : null;
  swbSet("fail", fail ? esc(fail) : "");
  swbSet("changes", swbChanges(d.changes));
  swbSet("records", swbRecords(d.records));
  swbSet("models", swbModels(d.models));
  swbSet("paid", swbPaid(d.paid));
  swbSet("may", swbMay(d.may));
  swbSet("voices", swbVoices(d.voices));
  swbSet("quiet", swbQuiet(d.quiet));
  swbSet("services", swbServices(d.services));
  swbSet("phone", swbPhone(d.phone));
  swbSet("master", swbMaster(d.master));
  // the section list names only the panels drawn; the master switch always is
  const drawn = Object.keys(SWB_TITLES).filter(p => p === "master" || !SWB.parts[p].hidden);
  swbSet("sections", swbSections(drawn, d.now));
  swbStopPaint();
  if (focused && focused.key && !SWB.root.contains(document.activeElement)){
    const scope = focused.part && focused.part.isConnected ? focused.part : SWB.root;
    const again = [...scope.querySelectorAll("button")].find(b => swbFocusKey(b) === focused.key);
    if (again) again.focus({preventScroll: true});
  }
}

// The stop button is kept, not redrawn, so focus stays on it between presses.
function swbStopPaint(){
  if (!SWB.stop) return;
  const label = SWB.stopArm ? "PRESS AGAIN TO STOP" : "STOP EVERYTHING";
  if (SWB.stop.textContent !== label) SWB.stop.textContent = label;
  SWB.stop.classList.toggle("sb-armed", SWB.stopArm);
  SWB.stop.disabled = SWB.busy;
  swbSet("stopnote", SWB.stopNote ? esc(SWB.stopNote) : "");
}

function swbGoto(part){
  const panel = part === "master" ? SWB.root.querySelector('[data-box="master"]') : SWB.parts[part];
  if (!panel || panel.hidden) return;
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  panel.scrollIntoView({block: "start", behavior: still ? "auto" : "smooth"});
  panel.focus({preventScroll: true});
}

// ---- the writes --------------------------------------------------------------

function swbDisarmStop(){
  clearTimeout(SWB.stopTimer); SWB.stopTimer = 0;
  SWB.stopArm = false;
  swbStopPaint();
}

function swbDisarmPay(){
  clearTimeout(SWB.payTimer); SWB.payTimer = 0;
  SWB.payArm = null;
  swbPaint(SWB.data);
}

function swbAct(btn){
  if (SWB.busy) return;
  const act = btn.dataset.act;
  if (act === "stop"){
    if (!SWB.stopArm){
      SWB.stopArm = true; SWB.stopNote = "";
      clearTimeout(SWB.stopTimer);
      SWB.stopTimer = setTimeout(swbDisarmStop, SWB_ARM_MS);
      swbStopPaint();
      return;
    }
    swbDisarmStop();
    swbStopAll();
    return;
  }
  if (act === "route"){
    const route = btn.dataset.route;
    if (route !== "api" && route !== "plan") return;
    if (SWB.payArm !== route){
      SWB.payArm = route; SWB.payNote = "";
      clearTimeout(SWB.payTimer);
      SWB.payTimer = setTimeout(swbDisarmPay, SWB_ARM_MS);
      swbPaint(SWB.data);
      return;
    }
    clearTimeout(SWB.payTimer); SWB.payTimer = 0; SWB.payArm = null;
    swbWrite(SWB_ROUTE_URL, {route}, "payNote");
    return;
  }
  if (act === "ladder"){
    const klass = btn.dataset.klass, rung = btn.dataset.rung;
    if (!klass || !rung) return;
    swbWrite(SWB_LADDER_URL, {klass, rung}, "mayNote");
  }
}

// One post. A server that does not answer says so in the answer's shape.
async function swbSend(url, body){
  try { return await postJSON(url, body); }
  catch (e) { return {ok: false, error: "The dashboard server did not answer."}; }
}

// One write, then a fresh read; a refusal is kept in its panel until the next write.
async function swbWrite(url, body, note){
  SWB.busy = true; SWB[note] = ""; swbPaint(SWB.data);
  const out = await swbSend(url, body);
  SWB.busy = false;
  SWB[note] = (out && out.error) || (out && out.ok === false ? (out.message || "That did not go through. Nothing was changed.") : "");
  lgStale("switchboard");
  swbPaint(SWB.data);
  lgRedraw();
}

// Stop Alfred's turn and Fox's, then say how many were running.
async function swbStopAll(){
  SWB.busy = true; SWB.stopNote = ""; swbPaint(SWB.data);
  const answers = await Promise.all([swbSend(SWB_STOP_URL, {agent: "alfred"}), swbSend(SWB_STOP_URL, {agent: "fox"})]);
  SWB.busy = false;
  const failed = answers.filter(a => !a || a.ok === false).length;
  const stopping = answers.filter(a => a && a.stopping).length;
  SWB.stopNote = failed ? "The stop did not reach the server for every agent. Press again."
    : stopping ? `${stopping} running ${stopping === 1 ? "turn is" : "turns are"} stopping.`
    : "Nothing was running.";
  lgStale("switchboard");
  swbPaint(SWB.data);
  lgRedraw();
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus
// and each scroll stood, and whether the page was already on screen.
function swbHold(){
  const root = SWB.root;
  SWB.live = !!(root && root.isConnected);
  if (!SWB.live){ SWB.held = null; return; }
  const active = document.activeElement;
  SWB.held = {
    focus: root.contains(active) ? active : null,
    scrolls: [...root.querySelectorAll(".sb-col")].map(el => [el, el.scrollTop]),
  };
}

function swbAttach(data){
  const slot = document.getElementById("sb-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!SWB.root) swbBuild();
  slot.replaceWith(SWB.root);
  const held = SWB.held;
  // Its last answer is not judged stale for the time he spent on another page.
  if (!SWB.live) SWB.dataAt = Date.now();
  if (!SWB.timer) SWB.timer = setInterval(swbWatch, SWB_POLL_MS);
  swbPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && SWB.root.contains(held.focus)) held.focus.focus({preventScroll: true});
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function swbWatch(){
  if (!SWB.root || !SWB.root.isConnected) return;
  if (document.hidden){ SWB.dataAt = Date.now(); return; }   // no judgement while unseen
  swbPaint(SWB.data);
}

VIEWS.switchboard = lgView(() => {
  const data = lgFetch("switchboard", SWB_URL, SWB_POLL_MS);
  swbHold();
  queueMicrotask(() => swbAttach(data));
  return `<div class="sb-slot" id="sb-slot"></div>`;
});
