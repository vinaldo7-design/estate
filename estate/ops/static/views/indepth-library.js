// The Estate in depth, step 5 of 5: the Library's six-section sheet (decision 0156).
//
// Six of the Library's seven sections, each a draw function handed to the shell's
// indDraw: vitals, did, over_time, learned, handoffs and rules. The centrepiece,
// How it works, is another module's. The values are the ones
// estate/ops/indepth_library.py returns. The shell calls a function only with a
// value that is there; a null field, a null part or an empty list inside it is
// drawn by indNone, so the missing mark's words stay typed once, in indepth.js.
// Every text from the payload goes through esc.
//
// What she did opens with the picked night run's own figures, then its stages,
// its desks and its log. Over time runs the night runs oldest first.
//
// Classic script, loaded after indepth.js, no read of its own: every top-level
// name starts with idl, every class with idl-. Its styles are
// views/indepth-library.css, pinned by
// evals/deterministic/test_indepth_library_page.py.

function idlList(a){
  return Array.isArray(a) ? a.filter(x => x) : [];
}

// A text from the payload, escaped, or the one missing mark.
function idlText(v){
  if (v == null || v === "") return indNone();
  return esc(String(v));
}

function idlNum(v){
  if (v == null || v === "" || !Number.isFinite(Number(v))) return indNone();
  return esc(Number(v).toLocaleString("en-GB", {maximumFractionDigits: 2}));
}

// A figure that may arrive as a yes or no.
function idlCount(v){
  if (typeof v === "boolean") return v ? "yes" : "no";
  return idlNum(v);
}

function idlPct(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idlNum(v)}%`;
}

function idlMs(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idlNum(v)} ms`;
}

function idlMinutes(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `${idlNum(v)} min`;
}

function idlDollars(v){
  if (v == null || !Number.isFinite(Number(v))) return indNone();
  return `$${esc(Number(v).toFixed(2))}`;
}

function idlStamp(iso){
  if (iso == null || iso === "") return indNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(String(iso));
  return esc(d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}));
}

// The time of day alone, for the tile that says when she finished.
function idlClock(iso){
  if (iso == null || iso === "") return indNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(String(iso));
  return esc(d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}));
}

// A day (YYYY-MM-DD, UTC) or a full time, to "10 Dec".
function idlDay(v){
  if (v == null || v === "") return indNone();
  const s = String(v);
  const d = new Date(s.length === 10 ? `${s}T00:00:00Z` : s);
  if (Number.isNaN(d.getTime())) return esc(s);
  return esc(d.toLocaleDateString("en-GB", {day: "numeric", month: "short", timeZone: "UTC"}));
}

// A panel as the mockups draw them: a hairline box with a bold heading and, at
// the right of it, a small mono caption already drawn.
function idlPanel(title, body, cap){
  return `<section class="idl-panel"><div class="idl-ph"><h3 class="idl-h">${esc(title)}</h3>`
    + (cap ? `<span class="idl-pcap">${cap}</span>` : "") + `</div>${body}</section>`;
}

// A ruled table: its name for a screen reader, its column heads and its rows,
// each row a list of cells already drawn. The columns in `figures` are numbers.
function idlTable(name, heads, rows, figures){
  if (!rows.length) return indNone();
  const cls = i => (figures.includes(i) ? ` class="idl-n"` : "");
  return `<div class="idl-scroll" tabindex="0" role="region" aria-label="${esc(name)}"><table class="idl-table"><thead><tr>`
    + heads.map((h, i) => `<th scope="col"${cls(i)}>${esc(h)}</th>`).join("")
    + `</tr></thead><tbody>`
    + rows.map(cells => `<tr>${cells.map((c, i) => `<td${cls(i)}>${c}</td>`).join("")}</tr>`).join("")
    + `</tbody></table></div>`;
}

// How far along a bar of `max` the value `n` reaches, as a whole percentage.
function idlShare(n, max){
  const v = Number(n);
  if (n == null || !Number.isFinite(v) || !(max > 0)) return 0;
  return Math.round(Math.min(Math.max(v / max, 0), 1) * 100);
}

function idlMax(values){
  const n = values.map(Number).filter(Number.isFinite);
  return n.length ? Math.max(...n) : 0;
}

function idlTrack(share){
  return `<span class="idl-bar-track" aria-hidden="true"><span class="idl-bar" style="width:${share}%"></span></span>`;
}

// Horizontal bars: rows of {label, value, figure}, the label and figure already
// drawn, the value the raw number the bar is measured by.
function idlBars(name, rows){
  if (!rows.length) return indNone();
  const max = idlMax(rows.map(r => r.value));
  return `<ul class="idl-bars" aria-label="${esc(name)}">` + rows.map(r =>
    `<li class="idl-bar-row"><span class="idl-bar-label">${r.label}</span>`
    + idlTrack(idlShare(r.value, max))
    + `<span class="idl-n">${r.figure}</span></li>`
  ).join("") + `</ul>`;
}

// Columns by night: rows of {day, value, figure}, a bar each, tallest the most.
function idlColumns(name, rows){
  if (!rows.length) return indNone();
  const max = idlMax(rows.map(r => r.value));
  return `<ol class="idl-cols" aria-label="${esc(name)}">` + rows.map(r =>
    `<li class="idl-col"><span class="idl-col-n">${r.figure}</span>`
    + `<span class="idl-col-track" aria-hidden="true"><span class="idl-col-bar" style="height:${idlShare(r.value, max)}%"></span></span>`
    + `<span class="idl-col-day">${idlDay(r.day)}</span></li>`
  ).join("") + `</ol>`;
}

// A short list of named figures: pairs of [name, value already drawn].
function idlFacts(pairs){
  return `<dl class="idl-facts">` + pairs.map(p =>
    `<div class="idl-fact"><dt>${esc(p[0])}</dt><dd>${p[1]}</dd></div>`
  ).join("") + `</dl>`;
}

// ---- vitals ----------------------------------------------------------------

// A tile whose unit is "clock" holds a time, not a count.
function idlTile(t){
  const clock = t.unit === "clock";
  return `<div class="idl-tile" data-key="${esc(t.key || "")}">`
    + `<span class="idl-tile-label">${idlText(t.label)}</span>`
    + `<span class="idl-tile-n">${clock ? idlClock(t.value) : indFigure(t.value, t.unit)}</span>`
    + `<span class="idl-tile-base">vs baseline ${clock ? idlClock(t.baseline) : indFigure(t.baseline, t.unit)}</span></div>`;
}

function idlVitals(v){
  const tiles = idlList(v.tiles);
  return tiles.length ? `<div class="idl-tiles">${tiles.map(idlTile).join("")}</div>` : indNone();
}

// ---- did -------------------------------------------------------------------

function idlRun(run){
  if (!run) return indNone();
  const win = Array.isArray(run.window) ? `${idlStamp(run.window[0])} to ${idlStamp(run.window[1])}` : indNone();
  return idlPanel("The night run", idlFacts([
      ["Day", idlDay(run.day)],
      ["Status", idlText(run.status)],
      ["Started", idlStamp(run.started)],
      ["Ended", idlStamp(run.ended)],
      ["Took", idlMinutes(run.minutes)],
      ["Tokens", idlNum(run.tokens)],
      ["Budget", idlNum(run.budget)],
      ["Of budget", idlPct(run.budget_pct) + idlTrack(idlShare(run.budget_pct, 100))],
      ["Window", win],
      ["Briefed", idlNum(run.briefed)],
    ])
    + `<p class="idl-note"><span class="idl-dim">Note</span> ${idlText(run.note)}</p>`,
    `night run ${idlText(run.id)}`);
}

// The night as one bar: a segment per stage with a measured time, as wide as its share of those minutes.
function idlStageBar(list){
  const timed = list.filter(s => Number.isFinite(Number(s.minutes)) && Number(s.minutes) > 0);
  const total = timed.reduce((n, s) => n + Number(s.minutes), 0);
  if (!total) return "";
  return `<span class="idl-bar-track idl-stagebar" aria-hidden="true">` + timed.map(s =>
    `<span class="idl-bar idl-seg" title="${esc(String(s.label || ""))}" style="width:${idlShare(Number(s.minutes), total)}%"></span>`
  ).join("") + `</span>`;
}

function idlDid(v){
  const stages = idlList(v.stages).map(s => [
    `<span data-key="${esc(s.key || "")}">${idlText(s.label)}</span>`,
    idlStamp(s.from), idlStamp(s.to), idlMinutes(s.minutes), idlNum(s.tokens),
  ]);
  const desks = idlList(v.desks).map(d => [
    `<span data-key="${esc(d.desk || "")}">${idlText(d.title)}</span>`,
    idlText(d.state), idlNum(d.found), idlNum(d.kept),
  ]);
  const log = idlList(v.log).map(e => [idlStamp(e.at), idlText(e.stage), idlText(e.what)]);
  return idlRun(v.run)
    + `<div class="idl-split">`
    + idlPanel("Stages", idlStageBar(idlList(v.stages)) + idlTable("Stages of the night", ["STAGE", "FROM", "TO", "TOOK", "TOKENS"], stages, [3, 4]))
    + idlPanel("Desks", idlTable("Desks", ["DESK", "STATE", "FOUND", "KEPT"], desks, [2, 3]))
    + `</div>`
    + idlPanel("Log", idlTable("Log, newest first", ["TIME", "STAGE", "WHAT"], log, []), "newest first");
}

// ---- over_time -------------------------------------------------------------

function idlOverTime(v){
  const nights = idlList(v.nights);
  const tokens = nights.map(n => ({day: n.day, value: n.tokens, figure: idlNum(n.tokens)}));
  const kept = nights.map(n => ({day: n.day, value: n.kept, figure: idlNum(n.kept)}));
  const rows = nights.map(n => [
    `<span data-key="${esc(n.id == null ? "" : String(n.id))}">${idlDay(n.day)}</span>`,
    idlText(n.status), idlMinutes(n.minutes), idlNum(n.tokens), idlPct(n.budget_pct),
    idlNum(n.findings), idlNum(n.kept), idlStamp(n.ended),
  ]);
  const stages = idlList(v.stages).map(s => [
    `<span data-key="${esc(s.key || "")}">${idlText(s.label)}</span>`,
    idlNum(s.calls), idlNum(s.failed), idlMs(s.p50), idlMs(s.p95), idlNum(s.tokens),
  ]);
  const tools = idlList(v.tools).map(t => [idlText(t.tool), idlNum(t.calls), idlNum(t.failed), idlMs(t.p50), idlMs(t.p95)]);
  const models = idlList(v.models).map(m => ({
    label: idlText(m.model), value: m.share,
    figure: `${idlNum(m.tokens)} <span class="idl-dim">${idlPct(m.share)}</span>`,
  }));
  return idlFacts([
      ["Cache hit", idlPct(v.cache_hit)],
      ["Dollars", idlDollars(v.dollars)],
      ["Share of the daily limit", idlPct(v.share_of_daily)],
    ])
    + `<div class="idl-split">`
    + idlPanel("Tokens by night", idlColumns("Tokens by night", tokens))
    + idlPanel("Kept by night", idlColumns("Findings kept by night", kept))
    + `</div>`
    + idlPanel("Night runs", idlTable("Night runs", ["DAY", "STATUS", "TOOK", "TOKENS", "OF BUDGET", "FOUND", "KEPT", "ENDED"], rows, [2, 3, 4, 5, 6]))
    + idlPanel("By stage", idlTable("By stage", ["STAGE", "CALLS", "FAILED", "P50", "P95", "TOKENS"], stages, [1, 2, 3, 4, 5]))
    + `<div class="idl-split">`
    + idlPanel("Tools", idlTable("Tools", ["TOOL", "CALLS", "FAILED", "P50", "P95"], tools, [1, 2, 3, 4]))
    + idlPanel("Model split", idlBars("Tokens by model", models))
    + `</div>`;
}

// ---- learned ---------------------------------------------------------------

function idlStore(s){
  return `<div class="idl-tile" data-key="${esc(s.key || "")}">`
    + `<span class="idl-tile-label">${idlText(s.label)}</span>`
    + `<span class="idl-tile-n">${idlNum(s.after)}</span>`
    + `<span class="idl-tile-base">before ${idlNum(s.before)}</span></div>`;
}

function idlThumbs(thumbs){
  if (!thumbs) return indNone();
  const rows = idlList(thumbs.desks).map(d => [
    `<span data-key="${esc(d.desk || "")}">${idlText(d.title)}</span>`, idlNum(d.up), idlNum(d.down),
  ]);
  return `<p class="idl-cap">since ${idlDay(thumbs.since)}</p>`
    + idlTable("Thumbs by desk", ["DESK", "UP", "DOWN"], rows, [1, 2]);
}

function idlLearned(v){
  const stores = idlList(v.stores);
  const patterns = idlList(v.patterns).map(p => [idlText(p.topic), idlNum(p.weeks), idlCount(p.this_week), idlText(p.label)]);
  const predictions = idlList(v.predictions).map(p => [
    idlText(p.prediction), idlDay(p.made), idlDay(p.check_by), idlText(p.outcome),
  ]);
  return (stores.length ? `<div class="idl-counts">${stores.map(idlStore).join("")}</div>` : indNone())
    + idlPanel("Patterns", idlTable("Patterns", ["TOPIC", "WEEKS", "THIS WEEK", "LABEL"], patterns, [1, 2]))
    + `<div class="idl-split idl-stack">`
    + idlPanel("Thumbs", idlThumbs(v.thumbs))
    + idlPanel("Sourcing", `<p class="idl-note">${idlText(v.sourcing)}</p>`)
    + `</div>`
    + idlPanel("Predictions", idlTable("Predictions", ["PREDICTION", "MADE", "CHECK BY", "OUTCOME"], predictions, []));
}

// ---- handoffs --------------------------------------------------------------

// What came in has no addressee; what went out says who it went to.
function idlFlows(rows, out){
  const flows = idlList(rows);
  if (!flows.length) return indNone();
  return `<ul class="idl-flows">` + flows.map(f =>
    `<li class="idl-flow" data-key="${esc(f.key || "")}"><span class="idl-flow-label">${idlText(f.label)}`
    + (out ? ` <span class="idl-dim">to ${idlText(f.to)}</span>` : "")
    + `</span><span class="idl-n">${idlNum(f.count)}</span></li>`
  ).join("") + `</ul>`;
}

function idlHandoffs(v){
  return `<div class="idl-split idl-stack">`
    + idlPanel("Came in", idlFlows(v.in, false), "as records")
    + idlPanel("Went out", idlFlows(v.out, true), "as data")
    + `</div>`;
}

// ---- rules -----------------------------------------------------------------

function idlRules(v){
  const rules = idlList(v.rules);
  if (!rules.length) return indNone();
  return `<dl class="idl-rules">` + rules.map(r =>
    `<div class="idl-rule"><dt data-key="${esc(r.key || "")}">${idlText(r.label)}</dt>`
    + `<dd>${idlText(r.value)}<span class="idl-source">${idlText(r.source)}</span></dd></div>`
  ).join("") + `</dl>`;
}

indDraw("library", "vitals", idlVitals);
indDraw("library", "did", idlDid);
indDraw("library", "over_time", idlOverTime);
indDraw("library", "learned", idlLearned);
indDraw("library", "handoffs", idlHandoffs);
indDraw("library", "rules", idlRules);
