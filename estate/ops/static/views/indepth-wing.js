// The Estate in depth, step 3 of 5: the Wing's drawing set (decision 0154).
//
// Six of Fox's seven sections, each a draw function handed to the shell's
// indDraw: vitals, did, over_time, learned, handoffs and rules. The centrepiece,
// How it works, is another module's. The values are the ones
// estate/ops/indepth_wing.py returns. The shell calls a function only with a
// value that is there; a null field or an empty list inside it is drawn by
// indNone, so the missing mark's words stay typed once, in indepth.js. Every
// text from the payload goes through esc.
//
// What it did opens with a swimlane of the last seven days, one lane per job,
// each bar placed in true time. A job with no end recorded runs to the right
// edge as a dashed bar.
//
// Classic script, loaded after indepth.js, no read of its own: every top-level
// name starts with idf, every class with idf-. Its styles are
// views/indepth-wing.css, pinned by
// evals/deterministic/test_indepth_wing_page.py.

const idfDay = 86400000;
// The swimlane: the days it covers and each lane's frame, in viewBox units.
const idfLanes = {days: 7, w: 1000, h: 14, bar: 8, least: 2};
// A job status to the class its bar is coloured by; any other is under way.
const idfClasses = {
  live: "idf-s-done",
  drafted: "idf-s-draft", confirmed: "idf-s-draft", queued: "idf-s-queue",
  needs_you: "idf-s-wait", awaiting_mr: "idf-s-wait", interrupted: "idf-s-wait",
  in_review: "idf-s-review",
  failed: "idf-s-stop", cancelled: "idf-s-stop",
};
// A status that stopped for good also gets a cross at the end of its bar.
const idfCrossed = ["failed", "cancelled"];
const idfKey = [["idf-s-draft", "drafted"], ["idf-s-queue", "queued"], ["idf-s-run", "building"],
  ["idf-s-review", "in review"], ["idf-s-wait", "waiting on you"], ["idf-s-done", "live"], ["idf-s-stop", "failed or cancelled"]];

function idfList(a){
  return Array.isArray(a) ? a.filter(x => x) : [];
}

// A text from the payload, escaped, or the one missing mark.
function idfText(v){
  if (v == null || v === "") return indNone();
  return esc(v);
}

function idfNum(v){
  if (v == null || v === "" || !Number.isFinite(Number(v))) return indNone();
  return esc(Number(v).toLocaleString("en-GB", {maximumFractionDigits: 2}));
}

function idfPct(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idfNum(v)}%`;
}

function idfMinutes(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idfNum(v)} min`;
}

function idfDollars(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `$${esc(Number(v).toFixed(2))}`;
}

function idfStatus(v){
  if (v == null || v === "") return indNone();
  return esc(String(v).replace(/_/g, " "));
}

function idfStamp(iso){
  if (iso == null || iso === "") return indNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return esc(d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}));
}

function idfHead(text){
  return `<h3 class="idf-h">${esc(text)}</h3>`;
}

function idfSpan(days){
  return `<p class="idf-cap">last ${idfNum(days)} days</p>`;
}

// A ruled table: its name for a screen reader, its column heads and its rows,
// each row a list of cells already drawn. The columns in `figures` are numbers.
function idfTable(name, heads, rows, figures){
  if (!rows.length) return indNone();
  const cls = i => (figures.includes(i) ? ` class="idf-n"` : "");
  return `<div class="idf-scroll" tabindex="0" role="region" aria-label="${esc(name)}"><table class="idf-table"><thead><tr>`
    + heads.map((h, i) => `<th scope="col"${cls(i)}>${esc(h)}</th>`).join("")
    + `</tr></thead><tbody>`
    + rows.map(cells => `<tr>${cells.map((c, i) => `<td${cls(i)}>${c}</td>`).join("")}</tr>`).join("")
    + `</tbody></table></div>`;
}

// ---- vitals ----------------------------------------------------------------

function idfTile(t){
  return `<div class="idf-tile" data-key="${esc(t.key || "")}">`
    + `<span class="idf-tile-label">${idfText(t.label)}</span>`
    + `<span class="idf-tile-n">${indFigure(t.value, t.unit)}</span></div>`;
}

function idfVitals(v){
  const tiles = idfList(v.tiles);
  return tiles.length ? `<div class="idf-tiles">${tiles.map(idfTile).join("")}</div>` : indNone();
}

// ---- did: the swimlane, the latest moves and time in status ----------------

// Where a lane's bar sits between lo and hi, or null when it misses the window.
// An end of null runs to hi.
function idfPlace(start, end, lo, hi){
  const from = Date.parse(start);
  const to = end == null ? hi : Date.parse(end);
  if (!Number.isFinite(from) || !Number.isFinite(to) || to < lo || from > hi) return null;
  const x = t => (Math.min(Math.max(t, lo), hi) - lo) / (hi - lo) * idfLanes.w;
  const width = Math.max(x(to) - x(from), idfLanes.least);
  return {x: Math.min(x(from), idfLanes.w - width), width: width};
}

function idfTrack(lane, lo, hi){
  const g = idfLanes;
  const at = idfPlace(lane.start, lane.end, lo, hi);
  const rules = Array.from({length: g.days + 1}, (_, i) => {
    const x = i * g.w / g.days;
    return `<line class="idf-lane-day" x1="${x}" y1="0" x2="${x}" y2="${g.h}"/>`;
  }).join("");
  const open = lane.end == null ? " idf-bar-open" : "";
  const bar = at
    ? `<rect class="idf-bar ${idfClasses[lane.status] || "idf-s-run"}${open}" x="${at.x}" y="${(g.h - g.bar) / 2}" width="${at.width}" height="${g.bar}"/>`
    : "";
  const cross = at && idfCrossed.includes(lane.status)
    ? `<path class="idf-x" d="M${at.x + at.width - 5} 3l8 8M${at.x + at.width - 5} 11l8-8"/>` : "";
  const name = `${esc(lane.label || "")} ${esc(String(lane.status || "").replace(/_/g, " "))}`;
  return `<svg class="idf-lane-track" viewBox="0 0 ${g.w} ${g.h}" preserveAspectRatio="none" role="img" aria-label="${name}">`
    + `<title>${name}</title>${rules}${bar}${cross}</svg>`;
}

function idfLane(lane, lo, hi){
  return `<li class="idf-lane">`
    + `<span class="idf-lane-by">${idfText(lane.by)}</span>`
    + `<span class="idf-lane-name"><span class="idf-lane-id">${idfText(lane.label)}</span> ${idfText(lane.title)} <span class="idf-dim idf-lane-tag">${idfStatus(lane.status)}</span></span>`
    + (lane.start == null ? indNone() : idfTrack(lane, lo, hi))
    + `<span class="idf-lane-end"><span class="idf-dim">${idfStamp(lane.start)} to</span> ${idfStamp(lane.end)}</span></li>`;
}

function idfSwimlane(v){
  const hi = Date.parse(v.to);
  if (!Number.isFinite(hi)) return indNone();
  const lo = hi - idfLanes.days * idfDay;
  // A lane with no start cannot be placed, but is still listed with the mark.
  const lanes = idfList(v.lanes).filter(l => l.start == null || idfPlace(l.start, l.end, lo, hi));
  if (!lanes.length) return indNone();
  const days = Array.from({length: idfLanes.days}, (_, i) =>
    `<span>${esc(new Date(lo + i * idfDay).toLocaleDateString("en-GB", {weekday: "short", day: "numeric"}))}</span>`).join("");
  const key = idfKey.map(([cls, word]) =>
    `<span class="idf-key"><svg class="idf-swatch" viewBox="0 0 12 8" aria-hidden="true"><rect class="idf-bar ${cls}" x="1" y="1" width="10" height="6"/></svg>${esc(word)}</span>`).join("");
  return `<div class="idf-lane idf-axis" aria-hidden="true"><span>By</span><span>Job</span><span class="idf-days">${days}</span><span>Start to end</span></div>`
    + `<ol class="idf-lanes">${lanes.map(l => idfLane(l, lo, hi)).join("")}</ol>`
    + `<div class="idf-legend">${key}</div>`;
}

function idfMoves(moves){
  const rows = idfList(moves).map(m => [
    idfStamp(m.at),
    `<span class="idf-mono">Job ${idfNum(m.job)}</span> ${idfText(m.move)}`,
    idfText(m.why),
  ]);
  return idfTable("Latest moves", ["WHEN", "MOVE", "WHY OR WHO"], rows, []);
}

function idfStatuses(statuses){
  const rows = idfList(statuses).map(s => [
    idfStatus(s.status), idfPct(s.share), idfNum(s.entered), idfMinutes(s.total_min), idfMinutes(s.median_min),
  ]);
  return idfTable("Time in status", ["STATUS", "SHARE", "ENTERED", "TOTAL", "MEDIAN"], rows, [1, 2, 3, 4]);
}

function idfDid(v){
  return `<p class="idf-cap">${idfStamp(v.from)} to ${idfStamp(v.to)}</p>`
    + `<div class="idf-pair"><div class="idf-half">${idfHead("Every job on the board, true time scale")}${idfSwimlane(v)}</div>`
    + `<div class="idf-half">${idfHead("Ruled list, latest moves")}${idfMoves(v.moves)}</div></div>`
    + idfHead("Time in each status") + idfStatuses(v.statuses);
}

// ---- over_time -------------------------------------------------------------

function idfOverTime(v){
  const stages = idfList(v.stages).map(s => [idfText(s.stage), idfNum(s.tokens), idfNum(s.calls), idfNum(s.failures)]);
  const models = idfList(v.models).map(m => [idfText(m.model), idfNum(m.tokens), idfNum(m.cached), idfDollars(m.dollars)]);
  const rungs = idfList(v.rungs).map(r => [idfText(r.model), idfNum(r.slices), idfNum(r.merged), idfNum(r.back)]);
  return idfSpan(v.days)
    + `<div class="idf-over">`
    + `<div>${idfHead("Stages")}${idfTable("Stages", ["Stage", "Tokens", "Calls", "Failures"], stages, [1, 2, 3])}</div>`
    + `<div>${idfHead("Model split")}${idfTable("Model split", ["Model", "Tokens", "Cached", "Dollars"], models, [1, 2, 3])}</div>`
    + `<div>${idfHead("Review by rung")}${idfTable("Review by rung", ["Rung", "Slices", "Merged", "Sent back"], rungs, [1, 2, 3])}</div>`
    + `</div>`;
}

// ---- learned ---------------------------------------------------------------

function idfAudits(audits){
  const rows = idfList(audits);
  if (!rows.length) return indNone();
  const days = new Map();
  for (const a of rows){
    const day = a.day || "";
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(a);
  }
  // Newest day first; reports with no day recorded come last.
  const order = [...days.keys()].sort().reverse();
  return `<dl class="idf-audits">` + order.map(day =>
    `<dt>${idfText(day)}</dt>` + days.get(day).map(a => `<dd>${idfText(a.name)}</dd>`).join("")
  ).join("") + `</dl>`;
}

function idfLearned(v){
  const recipes = idfList(v.recipes).map(r => [idfText(r.name), idfText(r.status), idfText(r.stale)]);
  return idfHead("Recipes") + idfTable("Recipes", ["Recipe", "Ladder", "Stale"], recipes, [])
    + idfHead("Audit reports") + idfAudits(v.audits);
}

// ---- handoffs --------------------------------------------------------------

function idfHandoffs(v){
  const flows = idfList(v.flows);
  if (!flows.length) return idfSpan(v.days) + indNone();
  return idfSpan(v.days) + `<ul class="idf-flows">` + flows.map(f =>
    `<li class="idf-flow" data-key="${esc(f.key || "")}"><span class="idf-flow-label">${idfText(f.label)}</span>`
    + `<span>${idfText(f.from)}</span>`
    + `<svg class="idf-flow-arrow" viewBox="0 0 24 10" role="img" aria-label="to"><path class="idf-arrow-line" d="M0 5h22M17 1l5 4-5 4"/></svg>`
    + `<span>${idfText(f.to)}</span><span class="idf-n">${idfNum(f.count)}</span></li>`
  ).join("") + `</ul>`;
}

// ---- rules -----------------------------------------------------------------

function idfRules(v){
  const rules = idfList(v.rules);
  if (!rules.length) return indNone();
  return `<dl class="idf-rules">` + rules.map(r =>
    `<dt>${idfText(r.label)}</dt><dd>${idfText(r.value)}</dd>`
  ).join("") + `</dl>`;
}

indDraw("wing", "vitals", idfVitals);
indDraw("wing", "did", idfDid);
indDraw("wing", "over_time", idfOverTime);
indDraw("wing", "learned", idfLearned);
indDraw("wing", "handoffs", idfHandoffs);
indDraw("wing", "rules", idfRules);
