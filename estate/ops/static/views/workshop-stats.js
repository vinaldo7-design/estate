// estate dashboard: the Workshop stats page (#workshop). The `make
// workshop-stats` table as a page, newest turn first, and above it one line:
// steps per minute for each finished workshop turn, oldest on the left, so a
// change to the playbook shows as the line moving. Decision 0022.
//
// The server reads the trace (estate/ops/workshop_stats.py payload), so this
// file only draws. Data: GET /api/workshop-stats. Top-level names start with
// `wks`.

function wksTrend(rows){
  const pts = rows.filter(r => r.steps_per_minute != null);
  if (pts.length < 2) return `<p class="lg-lede">The trend line needs two workshop turns with measured minutes.</p>`;
  const W = 640, H = 160, pad = 28;
  const max = Math.max(...pts.map(r => r.steps_per_minute)) || 1;
  const x = i => pad + i * (W - 2 * pad) / (pts.length - 1);
  const y = v => H - pad - v / max * (H - 2 * pad);
  const line = pts.map((r, i) => `${x(i).toFixed(1)},${y(r.steps_per_minute).toFixed(1)}`).join(" ");
  const dots = pts.map((r, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(r.steps_per_minute).toFixed(1)}" r="3"><title>${esc((r.start || "").slice(0, 16).replace("T", " "))}: ${r.steps_per_minute} steps a minute, ${esc(r.task)}</title></circle>`).join("");
  const first = pts[0].steps_per_minute, last = pts[pts.length - 1].steps_per_minute;
  return `<svg class="wks-trend" viewBox="0 0 ${W} ${H}" role="img"
      aria-label="Steps per minute for ${pts.length} workshop turns, oldest first: from ${first} to ${last}">
    <line class="wks-axis" x1="${pad}" y1="${H - pad}" x2="${W - pad}" y2="${H - pad}"/>
    <text x="${pad}" y="${pad / 2}">${max.toFixed(1)} steps a minute</text>
    <text x="${pad}" y="${H - pad / 3}">oldest</text>
    <text x="${W - pad}" y="${H - pad / 3}" text-anchor="end">newest</text>
    <polyline points="${line}"/>${dots}</svg>`;
}

function wksRow(r){
  return [esc((r.start || "").slice(0, 16).replace("T", " ")), r.steps,
    r.minutes == null ? "" : r.minutes, r.steps_per_minute == null ? "" : r.steps_per_minute,
    r.full_evals, r.quick_evals, r.edits, r.reads, r.subagents, r.commits,
    r.api_usd == null ? "" : "$" + r.api_usd.toFixed(3),
    esc(r.task) + (r.finished ? "" : " (running)")];
}

// Decision 0079: the finished turns split by who built them and on which
// model, so Fox on Fable can be compared with Fox on Opus.
function wksSplit(groups, key, label){
  if (!(groups || []).length) return "";
  const name = v => ({"claude-fable-5-2": "Fable 5.2", "claude-opus-5-5": "Opus 5.5", "claude-sonnet-5-5": "Sonnet 5.5",
                      alfred: "Alfred", fox: "Fox"})[v] || v;
  return uiTable([label, "turns", "median min", "median steps/min"], groups.map(g => [esc(name(g[key])),
    esc(String(g.turns)), g.median_minutes == null ? "" : esc(String(g.median_minutes)),
    g.median_steps_per_minute == null ? "" : esc(String(g.median_steps_per_minute))]));
}

VIEWS.workshop = lgView(() => {
  const d = lgFetch("workshop-stats", "/api/workshop-stats", 30000);
  if (!d) return `<div class="lg">${lgLoading("the workshop stats")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const rows = d.rows || [];
  const table = uiTable(["started", "steps", "min", "steps/min", "full", "quick", "edits", "reads", "subs", "commits", "API-eq.", "task"],
    rows.slice().reverse().map(wksRow),
    {empty: "No workshop turns in the trace yet.",
     caption: "Times are UTC. full = whole-suite evals, quick = make eval-changed or pytest on named files. "
       + `API-eq. = what the turn would have cost on the API at list price, est., never spend. Today: $${(d.today_api_usd || 0).toFixed(3)}.`});
  return `<div class="lg">
    ${lgSec("Workshop stats", `${rows.length} workshop turn${rows.length === 1 ? "" : "s"}, read from the trace`)}
    ${wksTrend(rows)}
    ${lgSec("By agent", "finished turns")}${wksSplit(d.by_agent, "agent", "agent")}
    ${lgSec("By model", "finished turns")}${wksSplit(d.by_model, "model", "model")}
    ${table}</div>`;
});
