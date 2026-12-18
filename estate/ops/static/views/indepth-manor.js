// The Estate in depth, step 4 of 5: the Manor's six-section sheet (decision 0155).
//
// Six of the Manor's seven sections, each a draw function handed to the shell's
// indDraw: vitals, did, over_time, learned, handoffs and rules. The centrepiece,
// How it works, is another module's. The values are the ones
// estate/ops/indepth_manor.py returns. The shell calls a function only with a
// value that is there; a null field or an empty list inside it is drawn by
// indNone, so the missing mark's words stay typed once, in indepth.js. Every
// text from the payload goes through esc.
//
// What he did opens with his turns placed in true time across the window, then
// the turns by channel and by route as bars, the logbook and the inbox funnel.
// A turn with no time or no channel cannot be placed, so it is listed under the
// strip with the mark.
//
// Classic script, loaded after indepth.js, no read of its own: every top-level
// name starts with idm, every class with idm-. Its styles are
// views/indepth-manor.css, pinned by
// evals/deterministic/test_indepth_manor_page.py.

// The turns strip's frame, in viewBox units.
const idmStrip = {w: 1000, h: 28};

function idmList(a){
  return Array.isArray(a) ? a.filter(x => x) : [];
}

// A text from the payload, escaped, or the one missing mark.
function idmText(v){
  if (v == null || v === "") return indNone();
  return esc(String(v));
}

function idmNum(v){
  if (v == null || v === "" || !Number.isFinite(Number(v))) return indNone();
  return esc(Number(v).toLocaleString("en-GB", {maximumFractionDigits: 2}));
}

function idmPct(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idmNum(v)}%`;
}

function idmSeconds(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idmNum(v)} s`;
}

function idmMs(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idmNum(v)} ms`;
}

function idmMinutes(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idmNum(v)} min`;
}

function idmDollars(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `$${esc(Number(v).toFixed(2))}`;
}

function idmStamp(iso){
  if (iso == null || iso === "") return indNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(String(iso));
  return esc(d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}));
}

// A day as the store keeps it (YYYY-MM-DD, UTC) to "10 Dec".
function idmDay(v){
  if (v == null || v === "") return indNone();
  const d = new Date(`${v}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return esc(String(v));
  return esc(d.toLocaleDateString("en-GB", {day: "numeric", month: "short", timeZone: "UTC"}));
}

// A turn's tools: their names when the store lists them, else their count.
function idmTools(v){
  if (Array.isArray(v)) return v.length ? v.map(t => idmText(t)).join(", ") : "0";
  return idmNum(v);
}

function idmHead(text){
  return `<h3 class="idm-h">${esc(text)}</h3>`;
}

function idmSpan(days){
  return `<p class="idm-cap">last ${idmNum(days)} days</p>`;
}

// A ruled table: its name for a screen reader, its column heads and its rows,
// each row a list of cells already drawn. The columns in `figures` are numbers.
function idmTable(name, heads, rows, figures){
  if (!rows.length) return indNone();
  const cls = i => (figures.includes(i) ? ` class="idm-n"` : "");
  return `<div class="idm-scroll" tabindex="0" role="region" aria-label="${esc(name)}"><table class="idm-table"><thead><tr>`
    + heads.map((h, i) => `<th scope="col"${cls(i)}>${esc(h)}</th>`).join("")
    + `</tr></thead><tbody>`
    + rows.map(cells => `<tr>${cells.map((c, i) => `<td${cls(i)}>${c}</td>`).join("")}</tr>`).join("")
    + `</tbody></table></div>`;
}

// How far along a bar of `max` the value `n` reaches, as a whole percentage.
function idmShare(n, max){
  const v = Number(n);
  if (n == null || !Number.isFinite(v) || !(max > 0)) return 0;
  return Math.round(Math.min(Math.max(v / max, 0), 1) * 100);
}

function idmMax(values){
  const n = values.map(Number).filter(Number.isFinite);
  return n.length ? Math.max(...n) : 0;
}

// Horizontal bars: rows of {label, value, figure}, the label and figure already
// drawn, the value the raw number the bar is measured by.
function idmBars(name, rows, kind){
  if (!rows.length) return indNone();
  const max = idmMax(rows.map(r => r.value));
  return `<ul class="idm-bars ${kind}" aria-label="${esc(name)}">` + rows.map(r =>
    `<li class="idm-bar-row"><span class="idm-bar-label">${r.label}</span>`
    + `<span class="idm-bar-track" aria-hidden="true"><span class="idm-bar" style="width:${idmShare(r.value, max)}%"></span></span>`
    + `<span class="idm-n">${r.figure}</span></li>`
  ).join("") + `</ul>`;
}

// Columns by day: rows of {day, value, figure}, a bar each, tallest the most.
function idmColumns(name, rows, top){
  if (!rows.length) return indNone();
  const max = top == null ? idmMax(rows.map(r => r.value)) : top;
  return `<ol class="idm-cols" aria-label="${esc(name)}">` + rows.map(r =>
    `<li class="idm-col"><span class="idm-col-n">${r.figure}</span>`
    + `<span class="idm-col-track" aria-hidden="true"><span class="idm-col-bar" style="height:${idmShare(r.value, max)}%"></span></span>`
    + `<span class="idm-col-day">${idmDay(r.day)}</span></li>`
  ).join("") + `</ol>`;
}

// ---- vitals ----------------------------------------------------------------

function idmTile(t){
  return `<div class="idm-tile" data-key="${esc(t.key || "")}">`
    + `<span class="idm-tile-label">${idmText(t.label)}</span>`
    + `<span class="idm-tile-n">${indFigure(t.value, t.unit)}</span>`
    + `<span class="idm-tile-base">vs baseline ${indFigure(t.baseline, t.unit)}</span></div>`;
}

function idmVitals(v){
  const tiles = idmList(v.tiles);
  return tiles.length ? `<div class="idm-tiles">${tiles.map(idmTile).join("")}</div>` : indNone();
}

// ---- did -------------------------------------------------------------------

// The turns in true time between from and to, and those that cannot be placed.
function idmTurns(v){
  const turns = idmList(v.turns);
  if (!turns.length) return indNone();
  const lo = Date.parse(v.from);
  const hi = Date.parse(v.to);
  const framed = Number.isFinite(lo) && Number.isFinite(hi) && hi > lo;
  const placed = [];
  const loose = [];
  for (const t of turns){
    const at = Date.parse(t.at);
    const named = t.channel != null && t.channel !== "";
    if (framed && named && Number.isFinite(at)){
      if (at >= lo && at <= hi) placed.push({t: t, x: (at - lo) / (hi - lo) * idmStrip.w});
    } else {
      loose.push(t);
    }
  }
  if (!placed.length && !loose.length) return indNone();
  const g = idmStrip;
  // one lane a channel, as the mockup draws them, under an hour axis
  const lanes = new Map();
  for (const p of placed){
    const key = String(p.t.channel);
    if (!lanes.has(key)) lanes.set(key, []);
    lanes.get(key).push(p);
  }
  const strip = placed.length
    ? `<div class="idm-lanes" role="img" aria-label="${esc(String(placed.length))} turns in time">`
      + idmAxis(lo, hi)
      + [...lanes].map(([channel, ps]) => `<div class="idm-lane"><span class="idm-lane-name">${esc(channel)}</span>`
        + `<svg class="idm-strip" viewBox="0 0 ${g.w} ${g.h}" preserveAspectRatio="none">`
        + ps.map(p => idmTick(p, channel)).join("")
        + `</svg><span class="idm-lane-n">${esc(String(ps.length))}</span></div>`).join("")
      + `</div>`
    : "";
  const list = loose.length
    ? `<ul class="idm-loose">${loose.map(t => `<li>${idmStamp(t.at)} <span class="idm-dim">${idmText(t.channel)}</span></li>`).join("")}</ul>`
    : "";
  return strip + idmRouteLegend(placed) + list;
}

// A tick's height is its route: quick short, standard medium, deep full. A
// route the Estate did not record is drawn at standard height and not counted.
const idmRouteTop = {quick: 0.6, standard: 0.35, deep: 0};

function idmTick(p, channel){
  const g = idmStrip;
  const route = idmKnownRoute(p.t.route);
  const top = Math.round(g.h * idmRouteTop[route || "standard"]);
  const said = route ? `${idmText(p.t.route)}${p.t.escalated === true ? ", escalated" : ""}` : "";
  const line = `<line class="idm-tick" x1="${p.x}" y1="${top}" x2="${p.x}" y2="${g.h}" data-route="${route || ""}">`
    + `<title>${idmStamp(p.t.at)} ${esc(channel)}${said ? " " + said : ""}</title></line>`;
  // an escalated turn carries a small diamond over its tick
  const mark = p.t.escalated === true
    ? `<path class="idm-esc" d="M${p.x} ${Math.max(top - 8, 0)} l3 4 l-3 4 l-3 -4 z"/>`
    : "";
  return line + mark;
}

function idmKnownRoute(v){
  return v === "quick" || v === "standard" || v === "deep" ? v : "";
}

// Counts per route under the strip; a turn with no recorded route is not counted.
function idmRouteLegend(placed){
  const count = {quick: 0, standard: 0, deep: 0};
  let escalated = 0;
  let known = 0;
  for (const p of placed){
    const route = idmKnownRoute(p.t.route);
    if (!route) continue;
    known += 1;
    count[route] += 1;
    if (p.t.escalated === true) escalated += 1;
  }
  if (!known) return "";
  return `<p class="idm-legend" aria-label="Turns by route">`
    + ["quick", "standard", "deep"].map(r => `<span class="idm-legend-item"><i class="idm-key" data-route="${r}"></i>${r} ${idmNum(count[r])}</span>`).join("")
    + `<span class="idm-legend-item"><i class="idm-key idm-key-esc"></i>escalated ${idmNum(escalated)}</span></p>`;
}

// The hour labels over the lanes: every two hours up to a day and a half,
// else one a day, placed in true time.
function idmAxis(lo, hi){
  const hour = 3600000, long = hi - lo > 36 * hour, step = long ? 24 * hour : 2 * hour;
  const marks = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step){
    const d = new Date(t);
    const label = long ? d.toLocaleDateString("en-GB", {weekday: "short", day: "numeric"})
      : d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
    marks.push(`<span class="idm-hour" style="left:${((t - lo) / (hi - lo) * 100).toFixed(2)}%">${esc(label)}</span>`);
  }
  return `<div class="idm-lane idm-axis"><span></span><div class="idm-hours">${marks.join("")}</div><span></span></div>`;
}

function idmLogbook(rows){
  const cells = idmList(rows).map(r => [
    `${idmStamp(r.at)} <span class="idm-dim idm-mono">${idmText(r.turn)}</span>`,
    idmText(r.channel), idmText(r.route), idmTools(r.tools), idmNum(r.tokens), idmSeconds(r.seconds), idmText(r.outcome),
  ]);
  return idmTable("Logbook", ["TIME", "CHANNEL", "ROUTE", "TOOLS", "TOKENS", "TOOK", "WHAT CAME OF IT"], cells, [4, 5]);
}

function idmDid(v){
  const channels = idmList(v.channels).map(c => ({label: idmText(c.channel), value: c.count, figure: idmNum(c.count)}));
  const routes = idmList(v.routes).map(r => ({label: idmText(r.route), value: r.count, figure: idmNum(r.count)}));
  const inbox = idmList(v.inbox)
    .slice().sort((a, b) => (Number(b.count) || 0) - (Number(a.count) || 0))
    .map(c => ({label: `<span data-key="${esc(c.category || "")}">${idmText(c.label)}</span>`, value: c.count, figure: idmNum(c.count)}));
  return `<p class="idm-cap">${idmStamp(v.from)} to ${idmStamp(v.to)}</p>`
    + idmHead("Every turn, at true time") + idmTurns(v)
    + `<div class="idm-split idm-split-wide">`
    + `<div>${idmHead("Most recent, newest first")}${idmLogbook(v.logbook)}</div>`
    + `<div>${idmHead("Inbox sorter")}${idmBars("Inbox funnel", inbox, "idm-bars-funnel")}</div>`
    + `</div>`
    + `<div class="idm-split">`
    + `<div>${idmHead("By channel")}${idmBars("Turns by channel", channels, "idm-bars-left")}</div>`
    + `<div>${idmHead("By route")}${idmBars("Turns by route", routes, "idm-bars-left")}`
    + `<dl class="idm-pair"><dt>Escalated</dt><dd class="idm-n">${idmNum(v.escalated)}</dd>`
    + `<dt>Sticky</dt><dd class="idm-n">${idmNum(v.sticky)}</dd></dl></div>`
    + `</div>`;
}

// ---- over_time -------------------------------------------------------------

function idmMemory(rows){
  const days = idmList(rows);
  if (!days.length) return indNone();
  return `<ol class="idm-grid" aria-label="Memory checks by day">` + days.map(m => {
    const share = Number(m.checks) > 0 ? idmShare(m.hits, Number(m.checks)) : 0;
    return `<li class="idm-cell"><span class="idm-col-day">${idmDay(m.day)}</span>`
      + `<span class="idm-cell-n">${idmNum(m.hits)}<span class="idm-dim">/</span>${idmNum(m.checks)}</span>`
      + `<span class="idm-bar-track" aria-hidden="true"><span class="idm-bar" style="width:${share}%"></span></span></li>`;
  }).join("") + `</ol>`;
}

function idmOverTime(v){
  const tools = idmList(v.tools).map(t => [idmText(t.tool), idmNum(t.calls), idmNum(t.fail), idmMs(t.p50_ms), idmMs(t.p95_ms)]);
  const models = idmList(v.models).map(m => [idmText(m.model), idmNum(m.turns), idmNum(m.tokens), idmDollars(m.dollars)]);
  const cache = idmList(v.cache).map(c => ({day: c.day, value: c.pct, figure: idmPct(c.pct)}));
  const dollars = idmList(v.dollars).map(d => ({day: d.day, value: d.dollars, figure: idmDollars(d.dollars)}));
  return idmSpan(v.days)
    + `<div class="idm-split">`
    + `<div>${idmHead("Tools")}${idmTable("Tools", ["TOOL", "CALLS", "FAIL", "P50", "P95"], tools, [1, 2, 3, 4])}</div>`
    + `<div>${idmHead("Model split")}${idmTable("Model split", ["MODEL", "TURNS", "TOK", "$"], models, [1, 2, 3])}</div>`
    + `</div><div class="idm-split">`
    + `<div>${idmHead("Cache hit by day")}${idmColumns("Cache hit by day", cache, 100)}</div>`
    + `<div>${idmHead("Dollars by day")}${idmColumns("Dollars by day", dollars, null)}</div>`
    + `</div>`
    + idmHead("Memory checks") + idmMemory(v.memory);
}

// ---- learned ---------------------------------------------------------------

function idmCount(c){
  return `<div class="idm-tile" data-key="${esc(c.key || "")}">`
    + `<span class="idm-tile-label">${idmText(c.label)}</span>`
    + `<span class="idm-tile-n">${idmNum(c.value)}</span>`
    + `<span class="idm-tile-base">week ago ${idmNum(c.week_ago)}</span></div>`;
}

function idmLessons(rows){
  const lessons = idmList(rows);
  if (!lessons.length) return indNone();
  return `<ul class="idm-lessons">` + lessons.map(l =>
    `<li><span class="idm-lesson-status">${idmText(l.status)}</span><span>${idmText(l.text)}</span></li>`
  ).join("") + `</ul>`;
}

function idmLearned(v){
  const counts = idmList(v.counts);
  const superseded = idmList(v.superseded).map(s => [idmText(s.before), idmText(s.after), idmStamp(s.at)]);
  return (counts.length ? `<div class="idm-counts">${counts.map(idmCount).join("")}</div>` : indNone())
    + idmHead("Superseded") + idmTable("Superseded", ["BEFORE", "AFTER", "FROM"], superseded, [])
    + idmHead("Lessons") + idmLessons(v.lessons);
}

// ---- handoffs --------------------------------------------------------------

function idmFlows(rows){
  const flows = idmList(rows);
  if (!flows.length) return indNone();
  return `<ul class="idm-flows">` + flows.map(f =>
    `<li class="idm-flow" data-key="${esc(f.key || "")}"><span class="idm-flow-label">${idmText(f.label)}</span>`
    + `<span>${idmText(f.from)}</span>`
    + `<svg class="idm-flow-arrow" viewBox="0 0 24 10" role="img" aria-label="to"><path class="idm-arrow-line" d="M0 5h22M17 1l5 4-5 4"/></svg>`
    + `<span>${idmText(f.to)}</span><span class="idm-n">${idmNum(f.count)}</span></li>`
  ).join("") + `</ul>`;
}

function idmHandoffs(v){
  const approvals = idmList(v.approvals).map(a => [idmText(a.id), idmText(a.tool), idmText(a.verdict), idmMinutes(a.minutes)]);
  return idmSpan(v.days) + idmFlows(v.flows)
    + idmHead("Approvals") + idmTable("Approvals", ["NO.", "CLASS", "VERDICT", "TOOK"], approvals, [3]);
}

// ---- rules -----------------------------------------------------------------

function idmRules(v){
  const rules = idmList(v.rules);
  if (!rules.length) return indNone();
  return `<dl class="idm-rules">` + rules.map(r =>
    `<dt>${idmText(r.label)}</dt><dd>${idmText(r.value)}</dd>`
  ).join("") + `</dl>`;
}

indDraw("manor", "vitals", idmVitals);
indDraw("manor", "did", idmDid);
indDraw("manor", "over_time", idmOverTime);
indDraw("manor", "learned", idmLearned);
indDraw("manor", "handoffs", idmHandoffs);
indDraw("manor", "rules", idmRules);
