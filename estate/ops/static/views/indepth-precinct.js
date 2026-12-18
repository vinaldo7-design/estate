// The Estate in depth, step 2 of 5: the Precinct's charge sheet (decision 0146).
//
// Six of Gordon's seven sections, each a draw function handed to the shell's
// indDraw: vitals, did, over_time, learned, handoffs and rules. The works
// section is another module's (indepth-precinct-works.js). The shell calls a
// function only with a value that is there; a null field inside it is drawn
// by indNone, so the missing mark's words stay typed once, in indepth.js.
//
// Verdicts are told apart by shape, never colour: a solid square passes, a
// crossed box fails, a hatched box cannot tell. idpGlyph draws one, and is put
// on window so the works module may borrow it.
//
// Classic script, loaded after indepth.js, no fetch of its own: every
// top-level name starts with idp, every class with idp-. Its styles are
// views/indepth-precinct.css, pinned by
// evals/deterministic/test_indepth_precinct_page.py.

const idpShapes = {
  pass: {cls: "idp-g-pass", d: "M.5 .5h13v13H.5z", word: "pass"},
  fail: {cls: "idp-g-fail", d: "M.75 .75h12.5v12.5H.75zM1 1l12 12M13 1L1 13", word: "fail"},
  cannot_tell: {cls: "idp-g-ct", d: "M.5 .5h13v13H.5zM.5 4.5l4-4M.5 8.5l8-8M.5 12.5l12-12M4.5 13.5l9-9M8.5 13.5l5-5", word: "cannot tell"},
};

// The timeline's frame, in viewBox units.
const idpFrame = {w: 1330, h: 210, left: 170, right: 1240, top: 44, gap: 22, mark: 11, count: 1322};
// Rows of one duty shown in the charge sheet before its "more" line.
const idpSheetRows = 6;

function idpList(a){
  return Array.isArray(a) ? a.filter(x => x) : [];
}

// A text from the payload, escaped, or the one missing mark.
function idpText(v){
  if (v == null || v === "") return indNone();
  return esc(v);
}

function idpNum(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return esc(Number(v).toLocaleString("en-GB", {maximumFractionDigits: 1}));
}

function idpPct(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idpNum(v)}%`;
}

function idpWhen(iso, opts){
  if (iso == null || iso === "") return indNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return esc(d.toLocaleString("en-GB", opts));
}

// A time as plain text for inside an SVG.
function idpPlain(iso){
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
}

function idpTime(iso){
  return idpWhen(iso, {hour: "2-digit", minute: "2-digit"});
}

function idpStamp(iso){
  return idpWhen(iso, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
}

function idpWord(verdict){
  const s = idpShapes[verdict];
  return s ? s.word : idpText(verdict);
}

// The inner shape of a verdict's mark, on a 14 by 14 box.
function idpShape(verdict){
  const s = idpShapes[verdict];
  return s ? `<path class="idp-g ${s.cls}" d="${s.d}"/>` : "";
}

// One verdict as a 14 by 14 glyph with its word for a screen reader.
function idpGlyph(verdict){
  const s = idpShapes[verdict];
  if (!s) return idpText(verdict);
  return `<svg class="idp-glyph" viewBox="0 0 14 14" width="14" height="14" role="img" aria-label="${s.word}">`
    + `<title>${s.word}</title>${idpShape(verdict)}</svg>`;
}
window.idpGlyph = idpGlyph;

// A glyph and its word, as the tables show a verdict.
function idpVerdict(verdict){
  if (!idpShapes[verdict]) return idpText(verdict);
  return `<span class="idp-verdict">${idpGlyph(verdict)}<span>${idpWord(verdict)}</span></span>`;
}

function idpHead(text){
  return `<h3 class="idp-h">${esc(text)}</h3>`;
}

// ---- vitals ----------------------------------------------------------------

// Today against the average, signed, from the two numbers the tile holds.
function idpChange(t){
  const v = Number(t.value), a = Number(t.avg);
  if (t.value == null || t.avg == null || !Number.isFinite(v) || !Number.isFinite(a)) return "";
  const d = Math.round((v - a) * 10) / 10;
  if (d === 0) return "same";
  const pt = t.unit === "%" ? " pt" : "";
  return `${d > 0 ? "+" : "-"}${esc(indFigure(Math.abs(d), ""))}${pt}`;
}

function idpTile(t){
  const avg = t.avg == null ? indNone() : `avg ${indFigure(t.avg, t.unit)}`;
  const change = idpChange(t);
  return `<div class="idp-tile" data-key="${esc(t.key)}">`
    + `<span class="idp-tile-label">${idpText(t.label)}</span>`
    + `<span class="idp-tile-value"><span class="idp-tile-n">${indFigure(t.value, t.unit)}</span></span>`
    + (change ? `<span class="idp-tile-chg">${change}</span>` : "")
    + `<span class="idp-tile-avg">${avg}</span></div>`;
}

function idpVitals(v){
  const tiles = idpList(v.tiles);
  return (tiles.length ? `<div class="idp-tiles">${tiles.map(idpTile).join("")}</div>` : indNone())
    + `<p class="idp-cap">${idpStamp(v.from)} to ${idpStamp(v.to)}</p>`;
}

// ---- did: the timeline and the charge sheet --------------------------------

// Hour ticks for a night, day ticks for a week: a label every two hours up
// to a day and a half, else one at each midnight, so no two labels collide.
function idpTicks(from, to){
  const g = idpFrame;
  const span = to - from;
  const hour = 3600000;
  const long = span > 36 * hour;
  const step = long ? 6 * hour : hour;
  const out = [];
  for (let t = Math.ceil(from / step) * step; t <= to; t += step){
    const x = g.left + (t - from) / span * (g.right - g.left);
    const d = new Date(t);
    const major = long ? d.getHours() < 6 : d.getHours() % 2 === 0;
    const label = long ? d.toLocaleDateString("en-GB", {weekday: "short", day: "numeric"})
      : d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
    out.push(`<line class="idp-tl-tick${major ? " idp-tl-major" : ""}" x1="${x}" y1="${g.top - 14}" x2="${x}" y2="${g.top - 6}"/>`
      + (major ? `<text class="idp-tl-hour" x="${x}" y="${g.top - 20}" text-anchor="middle">${esc(label)}</text>` : ""));
  }
  return out.join("");
}

function idpLane(lane, i, from, to){
  const g = idpFrame;
  const y = g.top + i * g.gap + g.gap / 2;
  const span = to - from;
  const marks = idpList(lane.marks).map(m => {
    const t = Date.parse(m.at);
    if (!idpShapes[m.verdict] || !Number.isFinite(t) || t < from || t > to) return "";
    const x = g.left + (t - from) / span * (g.right - g.left);
    return `<svg x="${x - g.mark / 2}" y="${y - g.mark / 2}" width="${g.mark}" height="${g.mark}" viewBox="0 0 14 14">${idpShape(m.verdict)}</svg>`;
  }).join("");
  return `<g class="idp-tl-lane"><line class="idp-tl-rule" x1="${g.left}" y1="${y}" x2="${g.right}" y2="${y}"/>`
    + `<text class="idp-tl-label" x="${g.left - 10}" y="${y}" text-anchor="end" dominant-baseline="middle">${esc(lane.label || lane.check || "")}</text>`
    + `${marks}<text class="idp-tl-count" x="${g.count}" y="${y}" text-anchor="end" dominant-baseline="middle">${idpNum(idpList(lane.marks).length)}</text></g>`;
}

function idpTimeline(v){
  const g = idpFrame;
  const lanes = idpList(v.lanes);
  const from = Date.parse(v.from);
  const to = Date.parse(v.to);
  if (!lanes.length || !Number.isFinite(from) || !Number.isFinite(to) || to <= from) return indNone();
  const h = Math.max(g.h - 40, g.top + lanes.length * g.gap + g.gap + 8);
  return `<svg class="idp-tl" viewBox="0 0 ${g.w} ${h}" role="img" aria-label="Verdicts by check, from ${esc(v.from)} to ${esc(v.to)}">`
    + `<title>Verdicts by check over the window</title>`
    + `<line class="idp-tl-axis" x1="${g.left}" y1="${g.top - 6}" x2="${g.right}" y2="${g.top - 6}"/>`
    + idpTicks(from, to)
    + lanes.map((lane, i) => idpLane(lane, i, from, to)).join("")
    + `<line class="idp-tl-now" x1="${g.right}" y1="${g.top - 14}" x2="${g.right}" y2="${h - 16}"/>`
    + `<text class="idp-tl-nowword" x="${g.right + 6}" y="${g.top - 6}">NOW</text>`
    + `<text class="idp-tl-window" x="${(g.left + g.right) / 2}" y="${h - 2}" text-anchor="middle">SHIFT WINDOW ${esc(idpPlain(v.from))} TO ${esc(idpPlain(v.to))}</text>`
    + `</svg>`;
}

// The state of a row: open, overruled or closed as the server derived it. A pass has
// nothing to track (a dash); any other row the server could not place gets the missing mark.
function idpState(r){
  if (r.state) return `<span class="idp-state idp-state-${esc(r.state)}">${idpText(r.state)}</span>`;
  return r.verdict === "pass" ? `<span class="idp-dim">-</span>` : indNone();
}

function idpSheetRow(r){
  const subject = [r.subject, r.item].filter(x => x != null && x !== "").join(" / ");
  return `<tr><td class="idp-mono">${idpTime(r.at)}</td><td>${idpText(subject)}</td>`
    + `<td class="idp-mono">${idpText(r.by)}</td><td>${idpVerdict(r.verdict)}</td>`
    + `<td class="idp-reason" title="${esc(r.reason == null ? "" : r.reason)}">${idpText(r.reason)}</td>`
    + `<td>${idpState(r)}</td></tr>`;
}

// A duty's head: its name, the span of its rows and a glyph with a count per verdict.
function idpGroupHead(grp){
  const times = grp.rows.map(r => Date.parse(r.at)).filter(Number.isFinite);
  const span = times.length ? `<span class="idp-group-span">${idpTime(new Date(Math.min(...times)).toISOString())} to ${idpTime(new Date(Math.max(...times)).toISOString())}</span>` : "";
  const counts = Object.keys(idpShapes).map(k =>
    `<span class="idp-verdict">${idpGlyph(k)}<span>${grp.rows.filter(r => r.verdict === k).length}</span></span>`).join("");
  return `<div class="idp-group"><span class="idp-group-name">${idpText(grp.label)}</span>${span}<span class="idp-group-counts">${counts}</span></div>`;
}

function idpGroupTable(grp, limit){
  const shown = grp.rows.slice(0, limit);
  const more = grp.rows.length - shown.length;
  return `<section class="idp-duty">${idpGroupHead(grp)}<table class="idp-table idp-sheet"><thead><tr>`
    + `<th scope="col">Time</th><th scope="col">Subject</th><th scope="col">Agent</th><th scope="col">Verdict</th><th scope="col">Evidence</th><th scope="col">State</th>`
    + `</tr></thead><tbody>${shown.map(idpSheetRow).join("")}</tbody></table>`
    + (more > 0 ? `<p class="idp-more">${idpNum(more)} more</p>` : "") + `</section>`;
}

function idpSheet(recent){
  const rows = idpList(recent);
  if (!rows.length) return indNone();
  const groups = new Map();
  for (const r of rows){
    const key = r.check || r.label || "";
    if (!groups.has(key)) groups.set(key, {label: r.label || r.check, rows: []});
    groups.get(key).rows.push(r);
  }
  const all = [...groups.values()];
  const half = Math.ceil(all.length / 2);
  const limit = all.length > 1 ? idpSheetRows : idpSheetRows * 3;
  const col = list => `<div class="idp-sheet-col">${list.map(g => idpGroupTable(g, limit)).join("")}</div>`;
  return `<div class="idp-sheet-cols${all.length > 1 ? "" : " idp-sheet-one"}" role="region" aria-label="Charge sheet">`
    + col(all.slice(0, half)) + (all.length > 1 ? col(all.slice(half)) : "") + `</div>`;
}

function idpDidDraw(v){
  return `<div class="idp-did">${idpTimeline(v)}</div>`
    + idpHead("Charge sheet") + idpSheet(v.recent);
}

// ---- over_time -------------------------------------------------------------

function idpDutyRow(d, total){
  const name = total ? "All duties" : idpText(d.label || d.check);
  return `<tr${total ? ` class="idp-total"` : ""}><th scope="row">${name}</th>`
    + [d.runs, d.verdicts, d.pass, d.fail, d.cannot_tell].map(n => `<td class="idp-n">${idpNum(n)}</td>`).join("")
    + `<td class="idp-n">${idpPct(d.cannot_tell_rate)}</td><td class="idp-n">${idpPct(d.by_code)}</td></tr>`;
}

function idpDuties(v){
  const duties = idpList(v.duties);
  if (!duties.length && !v.total) return indNone();
  return `<div class="idp-scroll" tabindex="0" role="region" aria-label="Duties"><table class="idp-table idp-duties"><thead><tr>`
    + `<th scope="col">Duty</th><th scope="col">Runs</th><th scope="col">Verdicts</th><th scope="col">Pass</th>`
    + `<th scope="col">Fail</th><th scope="col">C/T</th><th scope="col">C/T rate</th><th scope="col">By code</th>`
    + `</tr></thead><tbody>${duties.map(d => idpDutyRow(d, false)).join("")}</tbody>`
    + (v.total ? `<tfoot>${idpDutyRow(v.total, true)}</tfoot>` : "")
    + `</table></div>`;
}

function idpCount(n){
  const x = Number(n);
  return Number.isFinite(x) && x > 0 ? x : 0;
}

function idpNights(nights){
  const days = idpList(nights);
  if (!days.length) return indNone();
  const top = Math.max(...days.map(d => idpCount(d.pass) + idpCount(d.fail) + idpCount(d.cannot_tell)), 1);
  const part = (d, key, cls) => {
    const n = idpCount(d[key]);
    return n ? `<span class="idp-seg ${cls}" style="height:${n / top * 100}%"></span>` : "";
  };
  const cols = days.map(d => {
    const label = `${esc(d.day)}: ${idpCount(d.pass)} pass, ${idpCount(d.fail)} fail, ${idpCount(d.cannot_tell)} cannot tell`;
    return `<div class="idp-night" role="img" aria-label="${label}" title="${label}">`
      + `<span class="idp-stack">${part(d, "pass", "idp-seg-pass")}${part(d, "fail", "idp-seg-fail")}${part(d, "cannot_tell", "idp-seg-ct")}</span>`
      + `<span class="idp-night-day">${esc(String(d.day || "").slice(-2))}</span></div>`;
  }).join("");
  const key = Object.keys(idpShapes).map(k => `<span class="idp-verdict">${idpGlyph(k)}<span>${idpWord(k)}</span></span>`).join("");
  return `<div class="idp-strip">${cols}</div><div class="idp-legend">${key}</div>`;
}

function idpReasons(reasons){
  const rows = idpList(reasons).slice().sort((a, b) => idpCount(b.count) - idpCount(a.count));
  if (!rows.length) return indNone();
  const top = Math.max(...rows.map(r => idpCount(r.count)), 1);
  return `<ol class="idp-reasons">` + rows.map(r =>
    `<li class="idp-reason-row"><span class="idp-reason-text">${idpText(r.reason)}</span>`
    + `<span class="idp-n">${idpNum(r.count)}</span>`
    + `<span class="idp-track" aria-hidden="true"><span class="idp-bar" style="width:${idpCount(r.count) / top * 100}%"></span></span></li>`
  ).join("") + `</ol>`;
}

function idpModel(m){
  if (!m) return indNone();
  const models = idpList(m.models);
  const names = models.length
    ? models.map(x => `${idpText(x.model)} <span class="idp-dim">${idpNum(x.calls)}</span>`).join("<br>")
    : indNone();
  const ms = v => (v == null ? indNone() : `${idpNum(v)} ms`);
  const hit = m.cache_hit == null ? indNone() : idpPct(Number(m.cache_hit) * 100);
  const cost = m.cost_usd == null || !Number.isFinite(Number(m.cost_usd))
    ? indNone() : `$${esc(Number(m.cost_usd).toFixed(2))}`;
  const rows = [["Model", names], ["Calls", idpNum(m.calls)], ["Tokens in", idpNum(m.tokens_in)],
    ["Tokens out", idpNum(m.tokens_out)], ["Cache hit", hit], ["Judge call p50", ms(m.p50_ms)],
    ["Judge call p95", ms(m.p95_ms)], ["At API rates", cost]];
  return `<dl class="idp-stats">${rows.map(([k, val]) => `<dt>${esc(k)}</dt><dd>${val}</dd>`).join("")}</dl>`;
}

function idpOverTime(v){
  const span = v.days == null ? "" : `<p class="idp-cap">last ${idpNum(v.days)} days</p>`;
  return `<div class="idp-over">`
    + `<div class="idp-over-main">${span}${idpDuties(v)}`
    + `<div class="idp-over-pair"><div>${idpHead("Nights")}${idpNights(v.nights)}</div>`
    + `<div>${idpHead("Why cannot tell")}${idpReasons(v.reasons)}</div></div></div>`
    + `<aside class="idp-over-side">${idpHead("The judge")}${idpModel(v.model)}</aside>`
    + `</div>`;
}

// ---- learned ---------------------------------------------------------------

function idpLearned(v){
  const changed = idpList(v.changed);
  const reports = idpList(v.reports);
  const cards = idpList(v.scorecards);
  const change = changed.length ? `<ul class="idp-list">` + changed.map(c =>
    `<li class="idp-change"><span>${idpText(c.subject)} <span class="idp-dim">${idpText(c.item)}</span></span>`
    + `<span class="idp-was">${idpGlyph(c.was)}<span class="idp-arrow" aria-hidden="true">-&gt;</span>${idpGlyph(c.now)}</span>`
    + `<span class="idp-mono idp-dim">${idpStamp(c.at)}</span></li>`).join("") + `</ul>` : indNone();
  const names = (rows, day) => (rows.length ? `<ul class="idp-list">` + rows.map(r =>
    `<li class="idp-name"><span class="idp-mono">${idpText(r.name)}</span>${day && r.day ? ` <span class="idp-dim">${esc(r.day)}</span>` : ""}</li>`
  ).join("") + `</ul>` : indNone());
  return idpHead("What changed") + change
    + idpHead("Reports filed") + names(reports, true)
    + idpHead("Scorecards") + names(cards, false);
}

// ---- handoffs --------------------------------------------------------------

function idpHandoffs(v){
  const flows = idpList(v.flows);
  const span = v.days == null ? "" : `<p class="idp-cap">last ${idpNum(v.days)} days</p>`;
  if (!flows.length) return span + indNone();
  return span + `<ul class="idp-flows">` + flows.map(f =>
    `<li class="idp-flow" data-key="${esc(f.key)}"><span>${idpText(f.label)}</span>`
    + `<svg class="idp-flow-arrow" viewBox="0 0 24 10" width="24" height="10" aria-hidden="true"><path class="idp-arrow-line" d="M0 5h22M17 1l5 4-5 4"/></svg>`
    + `<span>${idpText(f.to)}</span><span class="idp-n">${idpNum(f.count)}</span></li>`
  ).join("") + `</ul>`;
}

// ---- rules -----------------------------------------------------------------

function idpRules(v){
  const rules = idpList(v.rules);
  if (!rules.length) return indNone();
  return `<dl class="idp-rules">` + rules.map(r =>
    `<dt>${idpText(r.label)}</dt><dd>${idpText(Array.isArray(r.value) ? r.value.join(", ") : r.value)}</dd>`
  ).join("") + `</dl>`;
}

indDraw("precinct", "vitals", idpVitals);
indDraw("precinct", "did", idpDidDraw);
indDraw("precinct", "over_time", idpOverTime);
indDraw("precinct", "learned", idpLearned);
indDraw("precinct", "handoffs", idpHandoffs);
indDraw("precinct", "rules", idpRules);
