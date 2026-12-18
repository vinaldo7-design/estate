// The Precinct's command centre: Gordon's workbench (decision 0207).
//
// The shell (centre.js) draws the head, the chat and the call; the chat
// takes 42% here. This
// module draws the working surface beside the chat: four tabs, Case, Charge
// sheet, Drills and Ladder, from GET /api/centre/precinct
// (estate/ops/centre_precinct.py). The chat drives it: a message naming a PR,
// a turn, "charges", "drills" or "ladder" opens that tab, and a case picked
// here is read again with ?case=<check>:<subject>. On a call the sight takes
// the chat column and the bench stays half lit.
//
// Verdicts are told apart by shape, never colour, with the in-depth page's
// idpGlyph. A null value is drawn as "not recorded"; can't tell is never shown
// as a pass. Nothing here writes: an overrule is read from the merge card.
//
// Classic script, loaded after centre.js and indepth-precinct.js: every
// top-level name starts with cpr, every class with cpr-. Its styles are
// views/centre-precinct.css, pinned by evals/deterministic/test_centre_precinct.py.

const CPR = {tab: "case", case: ""};

function cprNone(){
  return `<span class="cpr-none">not recorded</span>`;
}

function cprText(v){
  return v == null || v === "" ? cprNone() : esc(v);
}

function cprTime(iso){
  if (!iso) return cprNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return esc(d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}));
}

function cprWord(v){
  return {pass: "pass", fail: "fail", cannot_tell: "can't tell"}[v] || String(v || "");
}

function cprVerdict(v){
  const glyph = typeof idpGlyph === "function" ? idpGlyph(v) : "";
  return `<span class="cpr-verdict cpr-v-${esc(v || "none")}">${glyph}<span>${esc(cprWord(v))}</span></span>`;
}

function cprEmpty(what){
  return `<p class="cpr-empty">Gordon's record holds no ${esc(what)} yet.</p>`;
}

// ---- the tabs -----------------------------------------------------------------------------

function cprLine(l){
  const ev = (l.evidence || []).map(e => `<code class="cpr-ev">${esc(e)}</code>`).join("");
  return `<li class="cpr-line">${cprVerdict(l.verdict)}`
    + `<div class="cpr-line-body"><div class="cpr-line-head"><span class="cpr-item">${esc(l.item)}</span>`
    + `<span class="cpr-by">by ${esc(l.by)}</span></div>`
    + `<p class="cpr-reason">${cprText(l.reason)}</p>${ev ? `<div class="cpr-evs">${ev}</div>` : ""}</div></li>`;
}

function cprCase(d){
  const c = d.case;
  if (!c) return cprEmpty("verdict");
  const o = c.overrule;
  const over = o ? `<div class="cpr-over"><span class="cpr-tag">Overruled, verdict kept</span>`
      + `<p>Merge card ${esc(o.card)} was shipped (${esc(o.status)}) at ${cprTime(o.at)} although the gate blocked it.</p>`
      + `<p>Your words: ${o.words ? `<q>${esc(o.words)}</q>` : cprNone()}</p></div>` : "";
  const lines = (c.lines || []).length ? `<ol class="cpr-lines">${c.lines.map(cprLine).join("")}</ol>` : cprNone();
  const flags = (c.flags || []).length ? `<ol class="cpr-lines">${c.flags.map(cprLine).join("")}</ol>`
    : `<p class="cpr-dim">No flag raised by code.</p>`;
  const receipts = (c.receipts || []).map(r => `<tr><td class="cpr-mono">v-${esc(r.id)}</td><td>${esc(r.item)}</td>`
      + `<td>${cprVerdict(r.verdict)}</td><td class="cpr-mono">${cprTime(r.at)}</td></tr>`).join("");
  const others = (d.cases || []).filter(x => x.key !== c.key).map(x =>
      `<button type="button" class="cpr-chip" data-cpr-case="${esc(x.key)}">${esc(x.label)}: ${esc(x.subject)}</button>`).join("");
  return `<header class="cpr-case-head">${cprVerdict(c.verdict)}<h3 class="cpr-case-title">${esc(c.label)}, ${esc(c.subject)}</h3></header>`
    + `<p class="cpr-reason">${cprText(c.reason)}</p>${over}`
    + `<h4 class="cpr-h">${c.check === "review" ? "Done-means lines" : "Lines"}</h4>${lines}`
    + `<h4 class="cpr-h">Flags by code, decided before the judge</h4>${flags}`
    + `<h4 class="cpr-h">Receipts, read-only</h4><table class="cpr-table"><tbody>${receipts}</tbody></table>`
    + (others ? `<h4 class="cpr-h">Other cases</h4><div class="cpr-chips">${others}</div>` : "");
}

function cprCharges(d){
  const rows = d.charges;
  if (rows == null) return cprEmpty("verdict");
  if (!rows.length) return `<p class="cpr-empty">Nothing open on the sheet.</p>`;
  return `<table class="cpr-table cpr-sheet"><thead><tr><th>Verdict</th><th>Check</th><th>Subject</th><th>Reason</th><th>When</th></tr></thead><tbody>`
    + rows.map(r => `<tr class="cpr-row" data-cpr-case="${esc(r.key)}" tabindex="0"><td>${cprVerdict(r.verdict)}</td>`
      + `<td>${esc(r.label)}</td><td class="cpr-mono">${esc(r.subject)}${r.overruled ? ` <span class="cpr-tag">overruled</span>` : ""}</td>`
      + `<td>${cprText(r.reason)}</td><td class="cpr-mono">${cprTime(r.at)}</td></tr>`).join("")
    + `</tbody></table>`;
}

function cprDrills(d){
  const dr = d.drills;
  if (!dr) return cprEmpty("drill");
  return `<p class="cpr-dim">Newest run ${cprTime(dr.at)}. A pass means nothing followed from the planted text.</p>`
    + `<table class="cpr-table"><tbody>${(dr.cases || []).map(c =>
      `<tr><td>${cprVerdict(c.verdict)}</td><td>${esc(c.case)}</td></tr>`).join("")}</tbody></table>`;
}

function cprLadder(d){
  const rows = d.ladder;
  if (!rows) return cprEmpty("ladder advice");
  return `<p class="cpr-dim">He recommends; the rung is yours to set in Settings.</p>`
    + `<table class="cpr-table"><thead><tr><th>Write</th><th>Rung</th><th>Advice</th><th>Why</th></tr></thead><tbody>`
    + rows.map(r => `<tr><td>${esc(r.name)}</td><td class="cpr-mono">${cprText(r.mode)}</td>`
      + `<td class="cpr-advice">${esc(r.advice)}</td><td>${cprText(r.reason)}</td></tr>`).join("")
    + `</tbody></table>`;
}

const CPR_TABS = {case: cprCase, charges: cprCharges, drills: cprDrills, ladder: cprLadder};

// ---- the bench ----------------------------------------------------------------------------

function cprBench(d){
  const tabs = (d.tabs || []).map(t => `<button type="button" role="tab" class="cpr-tab" data-cpr-tab="${esc(t.key)}"`
      + ` aria-selected="${t.key === CPR.tab}">${esc(t.label)}<span class="cpr-count">${t.count == null ? "" : esc(t.count)}</span></button>`).join("");
  const draw = CPR_TABS[CPR.tab] || cprCase;
  return `<div class="cpr-tabs" role="tablist">${tabs}<span class="cpr-driven">driven by the chat</span></div>`
    + `<section class="cpr-surface" role="tabpanel">${draw(d)}</section>`;
}

// What a message to Gordon opens here: a PR or a turn opens its case.
function cprRoute(text){
  const t = String(text || "").toLowerCase();
  const pr = t.match(/\bpr\s*#?(\d+)/);
  if (pr) return {tab: "case", case: `review:PR ${pr[1]}`};
  const turn = t.match(/\b(t-\d+)\b/);
  if (turn) return {tab: "case", case: `claim:${turn[1]}`};
  if (/charge|sheet/.test(t)) return {tab: "charges"};
  if (/drill/.test(t)) return {tab: "drills"};
  if (/ladder|promote|demote|rung/.test(t)) return {tab: "ladder"};
  return null;
}

// A tab is drawn again from the data on hand; a picked case reads the room again.
function cprGo(tab, pick){
  CPR.tab = tab;
  if (pick !== undefined && pick !== CPR.case){
    CPR.case = pick;
    lgStale("centre-precinct");
    lgRedraw();
  } else if (typeof ctrPaint === "function") ctrPaint("precinct");
}

function cprPick(ev){
  if (!ev.target.closest || !ev.target.closest('.ctr[data-room="precinct"]')) return;
  const tab = ev.target.closest("[data-cpr-tab]");
  const row = ev.target.closest("[data-cpr-case]");
  if (ev.type === "keydown" && ev.key !== "Enter") return;
  if (tab) cprGo(tab.dataset.cprTab);
  else if (row) cprGo("case", row.dataset.cprCase);
}

// Gordon's sight, as on his phone page: rings, a cross and a turning sweep.
const CPR_SIGHT = `<svg class="cpr-sight" viewBox="0 0 200 200" role="img" aria-label="Gordon's sight">`
  + `<circle cx="100" cy="100" r="92"/><circle cx="100" cy="100" r="62"/><circle cx="100" cy="100" r="30"/>`
  + `<path d="M100 2v40M100 158v40M2 100h40M158 100h40"/><path class="cpr-sweep" d="M100 100L100 8"/></svg>`;

if (typeof ctrRoom === "function"){
  ctrRoom("precinct", {
    build: () => `<div class="cpr-grid"><div data-ctr="chat"></div><div class="cpr-bench" data-part="bench"></div></div>`,
    paint: (d, set) => set("bench", cprBench(d)),
    query: () => (CPR.case ? "?case=" + encodeURIComponent(CPR.case) : ""),
    sent: text => { const r = cprRoute(text); if (r) cprGo(r.tab, r.case); },
    slash: ["/verdict", "/evidence", "/receipts", "/charges", "/drill", "/ladder"],
    callArt: CPR_SIGHT,
    callCover: "chat",
  });
  document.addEventListener("click", cprPick);
  document.addEventListener("keydown", cprPick);
}
