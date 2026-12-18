// estate dashboard: Interchange (#interchange). The harness as used: a route
// map drawn from the traces. A line is a route at least three turns share, a
// station is a harness component, and a charter is a line saved as a file
// that every turn is checked against. docs/interchange.md explains each part.
//
// The server computes everything, the layout included (estate/ops/interchange.py),
// so this file only draws. Data: GET /api/interchange. The one write is
// POST /api/charter, after a second click (writing, deleting and enforcing).
//
// Ghost lines are routes the trace says turns would have taken: the memory a
// shadow search found and the gate skipped, an ablation's rerun, and the
// lines of the window before this one when the comparison is on. They come
// with their own layout, so they never move a real line.
//
// Live: js/diagram.js hands every trace event to lgIcLive(), and a train rides
// the track to the station that event is evidence of.

const LGIC = {
  data: null, orient: "landscape", at: {}, junction: 0, train: null, last: "",
  live: {on: false, shown: false, turn: "", t0: 0, seen: [], rows: [], max: {a: 0, b: 0}, queue: [], riding: false, done: ""},
  draft: null, draftName: "", armed: "", enforceArmed: "", note: "",
  ghosts: true, compare: false,
};
const LGIC_GHOST = {shadow: "skipped memory", ablation: "ablation rerun", before: "gone since last window"};
const LGIC_WINDOWS = [["7d", "7 days"], ["30d", "30 days"], ["all", "All"]];
const LGIC_STATE = {off: "off", stub: "stub", unused: "unused", no_line: "no line", live: "live"};
const LGIC_ZONE = {code: "code", decision: "decide", small: "small", main: "main"};
const LGIC_LEG = {private_data: "private data", untrusted_content: "untrusted content", outbound_channel: "outbound channel"};

function lgIcRoute(){
  const p = location.hash.slice(1).split("/");
  const win = LGIC_WINDOWS.some(w => w[0] === p[1]) ? p[1] : "7d";
  return {win, kind: p[2] || "", id: p[3] ? decodeURIComponent(p[3]) : ""};
}
const lgIcHref = (win, kind, id) => `#interchange/${win}` + (kind ? `/${kind}/${encodeURIComponent(id)}` : "");
// A click on anything that carries data-kind and data-id selects it; a second
// click clears the selection. Ids come from the trace, so they travel as
// data attributes and never inside a handler's text.
function lgIcPick(el){
  const r = lgIcRoute(), kind = el.dataset.kind, id = el.dataset.id;
  LGIC.draft = null; LGIC.armed = ""; LGIC.enforceArmed = ""; LGIC.note = "";
  lgGo(r.kind === kind && r.id === id ? lgIcHref(r.win) : lgIcHref(r.win, kind, id));
}
const lgIcHue = n => `--c:var(--route-${n})`;
const lgIcRoundel = line => `<span class="ic-roundel${line.id === "other" ? " is-other" : ""}" style="${lgIcHue(line.colour)}">${esc(line.letter || "·")}</span>`;
const lgIcSecs = n => n == null ? "—" : `${Number(n).toFixed(1)}s`;
const lgIcStationName = (d, id) => (d.stations.find(s => s.id === id) || {label: id}).label;

// A route in words, for a panel title: "gate retrieve · no skill · no tool".
function lgIcWords(sig){
  if (!sig) return "every route below the line threshold";
  const bits = [];
  if (sig.triage === "quick") bits.push("quick reply");
  if (sig.gate) bits.push("gate " + sig.gate);
  bits.push(sig.skills && sig.skills.length ? sig.skills.join(" + ") : "no skill");
  bits.push(sig.tools && sig.tools.length ? sig.tools.join(" → ") : "no tool");
  return bits.join(" · ");
}

// ---- the map ------------------------------------------------------------------
function lgIcShape(decider, r, cls = "ic-shape"){
  const f = n => n.toFixed(1);
  if (decider === "main"){
    const pts = Array.from({length: 6}, (_, i) => `${f(r * 1.12 * Math.cos(Math.PI / 3 * i))},${f(r * 1.12 * Math.sin(Math.PI / 3 * i))}`);
    return `<polygon class="${cls}" points="${pts.join(" ")}"/>`;
  }
  if (decider === "small") return `<rect class="${cls}" x="${f(-r)}" y="${f(-r)}" width="${f(2 * r)}" height="${f(2 * r)}"/>`;
  if (decider === "decision") return `<polygon class="${cls}" points="0,${f(-r * 1.25)} ${f(r * 1.25)},0 0,${f(r * 1.25)} ${f(-r * 1.25)},0"/>`;
  return `<circle class="${cls}" r="${f(r)}"/>`;
}

function lgIcSvg(d, L, sel){
  const land = L.orientation === "landscape";
  const byId = Object.fromEntries(d.stations.map(s => [s.id, s]));
  const lineOf = Object.fromEntries(d.lines.map(l => [l.id, l]));
  if (d.other) lineOf.other = d.other;
  const path = pts => pts.length ? "M" + pts.map(p => p.join(" ")).join(" L") : "";
  const selLine = sel.kind === "line" ? sel.id : "";
  const selSt = sel.kind === "station" ? sel.id : "";
  const charter = sel.kind === "charter" ? d.charters.find(c => c.slug === sel.id) : null;
  const lit = selSt && byId[selSt] ? new Set(byId[selSt].lines) : charter ? new Set(d.lines.filter(l => l.key === charter.signature).map(l => l.id)) : null;
  const dim = id => (selLine && selLine !== id) || (lit && !lit.has(id));

  const zones = L.zones.map(z => `<rect class="ic-zone z-${z.id}" data-zone="${z.id}" x="${z.x}" y="${z.y}" width="${z.w}" height="${z.h}"/>`).join("");
  // drawn over the track, on a ground-coloured halo, so a line never hides one
  const band = Math.min(...L.zones.map(z => z.h));
  const zoneNames = L.zones.map(z => {
    const [x, y] = land ? [13, z.y + band / 2] : [z.x + z.w / 2, 14];
    return `<text class="ic-zone-label" x="${x}" y="${y}" text-anchor="middle"${land ? ` transform="rotate(-90 ${x} ${y})" dy="3"` : ""}><title>Zone ${z.zone}: ${esc(z.label)} decides here</title>${esc(LGIC_ZONE[z.id] || z.id)}</text>`;
  }).join("");
  const leaders = Object.values(L.labels).filter(l => l.leader).map(l => `<path class="ic-leader" d="${path(l.leader)}"/>`).join("");
  const bed = `<path id="ic-rail-a" class="ic-bed" d="${path(L.rails.a)}"/><path id="ic-rail-b" class="ic-bed" d="${path(L.rails.b)}"/>`;

  const ghostOf = Object.fromEntries((d.ghosts || []).map(g => [g.id, g]));
  const ghostLines = !LGIC.ghosts ? "" : ((d.ghost_layout || {})[L.orientation] || []).map(gl => {
    const g = ghostOf[gl.id]; if (!g || gl.path.length < 2) return "";
    const on = sel.kind === "ghost" && sel.id === g.id;
    return `<path class="ic-ghostline k-${g.kind}${on ? " is-sel" : ""}${selLine && g.of !== selLine ? " is-dim" : ""}"${g.colour ? ` style="${lgIcHue(g.colour)}"` : ""} d="${path(gl.path)}"/>
      <path class="ic-hit" data-kind="ghost" data-id="${esc(g.id)}" onclick="lgIcPick(this)" d="${path(gl.path)}"><title>Ghost: ${esc(LGIC_GHOST[g.kind] || g.kind)}, ${lgPlural(g.turns, "turn")}</title></path>`;
  }).join("");
  const lines = L.lines.map(ll => {
    const line = lineOf[ll.id]; if (!line || ll.path.length < 2) return "";
    const cls = `${ll.id === "other" ? " is-other" : ""}${selLine === ll.id ? " is-sel" : ""}${dim(ll.id) ? " is-dim" : ""}`;
    return `<path class="ic-line${cls}" style="${lgIcHue(line.colour)}" stroke-width="${line.weight + (selLine === ll.id ? 1.4 : 0)}" d="${path(ll.path)}"/>
      ${selLine === ll.id ? `<path class="ic-flow" d="${path(ll.path)}"/>` : ""}
      <path class="ic-hit" data-kind="line" data-id="${esc(ll.id)}" onclick="lgIcPick(this)" d="${path(ll.path)}"><title>${esc(line.letter ? "Line " + line.letter : "Other")}: ${line.turns} turns</title></path>`;
  }).join("");
  const dots = L.lines.map(ll => { const line = lineOf[ll.id]; if (!line) return "";
    return Object.values(ll.dots).map(p => `<circle class="ic-dot${dim(ll.id) ? " is-dim" : ""}" style="${lgIcHue(line.colour)}" cx="${p[0]}" cy="${p[1]}" r="2.6"/>`).join(""); }).join("");

  const radius = s => s.ghost ? 6 : 7 + Math.min(s.size, 6) * 1.3;
  const links = L.lines.map(ll => Object.entries(ll.dots).map(([id, p]) => {
    const at = L.stations[id], st = byId[id];
    if (!at || !st || Math.hypot(p[0] - at[0], p[1] - at[1]) <= radius(st) - 1) return "";
    return `<path class="ic-link${dim(ll.id) ? " is-dim" : ""}" d="M${p[0]} ${p[1]} L${at[0]} ${at[1]}"/>`;
  }).join("")).join("");
  const stations = d.stations.filter(s => L.stations[s.id]).map(s => {
    const [x, y] = L.stations[s.id];
    const r = radius(s);
    const seen = LGIC.live.shown && LGIC.live.seen.includes(s.id);
    const why = s.state === "off" ? `off: set ${s.flag || ""}` : s.state === "no_line" ? `${s.turns} turns, on no line` : LGIC_STATE[s.state];
    return `<g class="ic-st d-${s.decider} s-${s.state}${selSt === s.id ? " is-sel" : ""}${s.drift ? " is-drift" : ""}${seen ? " is-seen" : ""}"
        data-st="${esc(s.id)}" data-kind="station" data-id="${esc(s.id)}" data-zone="${s.decider}" onclick="lgIcPick(this)" transform="translate(${x} ${y})">
      <title>${esc(s.label)}: ${esc(why)}</title>${lgIcShape(s.decider, r)}
      ${s.decider === "code" && !s.ghost ? `<line class="ic-bar" x1="${-r - 3}" y1="0" x2="${r + 3}" y2="0"/>` : ""}
      ${s.drift ? `<circle class="ic-ring" r="${r + 5}"/><text class="ic-driftn" x="${r + 7}" y="${-r - 2}">${s.drift}</text>` : ""}</g>`;
  }).join("");

  const labels = d.stations.filter(s => L.labels[s.id]).map(s => {
    const l = L.labels[s.id];
    const tag = s.state === "live" ? "" : s.state === "no_line" ? `${s.turns}×` : LGIC_STATE[s.state];
    const seen = LGIC.live.shown && LGIC.live.seen.includes(s.id);
    const cls = `ic-label s-${s.state}${s.part === "tools" ? " is-tool" : ""}${selSt === s.id ? " is-sel" : ""}${seen ? " is-seen" : ""}`;
    const name = esc(land ? s.label : lgClip(s.label, 17));
    const extra = !tag ? "" : land ? `<tspan class="ic-tag"> · ${esc(tag)}</tspan>` : `<tspan class="ic-tag" x="${l.x}" dy="12">${esc(tag)}</tspan>`;
    return `<text class="${cls}" data-label="${esc(s.id)}" data-kind="station" data-id="${esc(s.id)}" onclick="lgIcPick(this)" x="${l.x}" y="${l.y}" dy="${land ? 4 : tag ? -2 : 4}"
      text-anchor="${l.anchor}"${l.angle ? ` transform="rotate(${l.angle} ${l.x} ${l.y})"` : ""}>${name}${extra}</text>`;
  }).join("");

  // A roundel with the line's letter where the line ends.
  const ends = {};
  const badges = L.lines.map(ll => {
    const line = lineOf[ll.id]; if (!line || ll.path.length < 2) return "";
    const key = line.stops[line.stops.length - 1] || "", at = L.stations[key] || ll.path[ll.path.length - 1];
    const n = ends[key] = (ends[key] || 0) + 1;
    const [x, y] = land ? [at[0] - 60 + (n - 1) * 19, at[1] + 40] : [at[0] + 30 + (n - 1) * 19, at[1] + 18];
    const other = ll.id === "other";
    return `<g class="ic-badge${other ? " is-other" : ""}${dim(ll.id) ? " is-dim" : ""}" style="${lgIcHue(line.colour)}" data-kind="line" data-id="${esc(ll.id)}" onclick="lgIcPick(this)" transform="translate(${x.toFixed(1)} ${y.toFixed(1)})">
      <title>${other ? `${line.turns} turns on other routes` : `Line ${esc(line.letter)}: ${line.turns} turns`}</title><circle r="8"/><text y="3.4">${other ? "+" + line.turns : esc(line.letter)}</text></g>`;
  }).join("");

  return `<svg viewBox="0 0 ${L.width} ${L.height}" role="img" aria-label="Route map of the harness: ${d.lines.length} lines over ${d.stations.length} stations">
    ${zones}${leaders}${bed}${ghostLines}${lines}
    <path id="ic-trail-a" class="ic-trail" d="${path(L.rails.a)}"/><path id="ic-trail-b" class="ic-trail" d="${path(L.rails.b)}"/>
    ${links}${stations}${dots}${badges}${zoneNames}${labels}
    <g id="ic-train" class="ic-train"><circle class="ic-train-halo" r="6"/><circle class="ic-train-core" r="5.5"/></g></svg>`;
}

function lgIcLegend(d){
  const mini = (who, cls = "ic-shape") => `<svg viewBox="-9 -9 18 18">${lgIcShape(who, 5.5, cls)}</svg>`;
  return `<div class="ic-legend">${d.deciders.map(z => `<span>${mini(z.id)}${esc(z.label)} decides · zone ${z.zone}</span>`).join("")}
    <span>${mini("code", "ic-shape is-ghost")}no line stops here</span><span>${mini("code", "ic-shape is-drift")}a turn left its charter here</span>
    <span><svg viewBox="-9 -9 18 18"><path class="ic-key-line" d="M-9 0 L9 0"/><circle class="ic-key-dot" r="2.6"/></svg>a dot is a stop; a line with no dot passes</span>
    <span><svg viewBox="-9 -9 18 18"><path class="ic-key-other" d="M-9 0 L9 0"/></svg>other routes, with their turn count</span>
    ${(d.ghosts || []).length ? `<span><svg viewBox="-9 -9 18 18"><path class="ic-key-ghost" d="M-9 0 L9 0"/></svg>a ghost: a route turns would have taken</span>` : ""}
    <span>a line's weight is its turns</span></div>`;
}

// ---- panels -------------------------------------------------------------------
const lgIcLegs = (legs, unknown) => `<div class="ic-chips">${Object.entries(LGIC_LEG).map(([k, label]) =>
  `<span class="ic-leg ${legs.includes(k) ? "is-on" : "is-off"}">${legs.includes(k) ? "touches" : "no"} ${label}</span>`).join("")}${
  (unknown || []).length ? lgState("warn", "legs unknown", "No entry in the legs table for: " + unknown.join(", ")) : ""}</div>`;
const lgIcAudit = a => a.class === "on" ? lgState("ok", "on charter", a.charter)
  : a.class === "drifted" ? lgState("warn", "drifted", `Used ${a.tool}, which ${a.charter} does not allow`)
  : a.class === "blocked" ? lgState("bad", "blocked", `Reached for ${a.tool}; the enforced charter ${a.charter} refused it`)
  : lgState("blocked", "unchartered", "No charter covers a turn that starts this way.");

function lgIcTurnRows(d, ids, max = 12){
  const turns = d.turns.filter(t => ids.includes(t.turn_id));
  return `<div class="ic-rows">${turns.slice(0, max).map(t => `<a class="ic-row" href="${lgTurnHref(t.turn_id)}" title="Open this turn's context ledger">
      <span class="lg-cap">${lgWhen(t.ts)}</span><span>${esc(t.message || t.turn_id)}</span><span>${lgIcAudit(t.audit)}</span></a>`).join("")}
    ${turns.length > max ? `<span class="lg-cap">and ${turns.length - max} more</span>` : ""}</div>`;
}

function lgIcLinePanel(d, line, win){
  const f = line.fare, exits = Object.entries(f.exits || {}).map(([k, n]) => `${(LG_EXIT[k] || {word: k}).word} ${n}`).join(", ");
  const draft = LGIC.draft && LGIC.draft.key === line.key ? LGIC.draft : null;
  const stops = line.stops.map(s => `${lgIcStationName(d, s)}${line.stop_turns[s] < line.turns ? ` (${line.stop_turns[s]} of ${line.turns})` : ""}`).join(" → ");
  return `<section class="ic-panel is-on"><h3>${lgIcRoundel(line)}${line.letter ? "Line " + esc(line.letter) : "Other routes"}<span class="lg-cap">${lgPlural(line.turns, "turn")}</span></h3>
    <div class="ic-cols"><div class="ic-col">
    <div class="ic-sig">${esc(line.signature ? lgIcWords(line.signature) : "Turns whose route has fewer than " + d.line_min_turns + " turns, or is past the " + d.max_lines + " busiest.")}</div>
    ${line.signature && line.signature.tools.length > 1 ? `<span class="lg-cap">tools are listed in the order the turns first used them</span>` : ""}
    <div class="ic-fare"><div><span class="lg-cap">Median cost</span><b>${lgUsd(f.usd)}</b></div><div><span class="lg-cap">Median time</span><b>${lgIcSecs(f.seconds)}</b></div>
      <div><span class="lg-cap">Median tokens in</span><b>${lgTokShort(f.tokens_in)}</b></div><div><span class="lg-cap">Median tokens out</span><b>${lgTokShort(f.tokens_out)}</b></div></div>
    <p><span class="lg-cap">Ends by</span> ${esc(exits || "nothing recorded")}</p>
    ${lgIcDelta(d, line)}
    <p><span class="lg-cap">Stops, in map order</span> ${esc(stops)}</p>
    ${lgIcLegs(line.legs, line.legs_unknown)}
    ${line.three_legs ? uiNotice("warn", "This route touches private data, untrusted content and an outbound channel in one turn.") : ""}
    ${draft ? lgIcDraft(draft) : line.signature ? `<div class="ic-actions">${line.charter_ready
        ? uiButton("Propose charter", {level: "primary", onclick: "lgIcPropose(this)", attrs: `data-key="${esc(line.key)}"`})
        : `<span class="lg-cap">A charter needs ${d.charter_min_turns} turns. This line has ${line.turns}.</span>`}</div>` : ""}
    ${LGIC.note ? uiNotice("failed", esc(LGIC.note)) : ""}</div>
    <div class="ic-col"><span class="lg-cap">Turns · each opens its context ledger</span>${lgIcTurnRows(d, line.turn_ids)}</div></div></section>`;
}

// The draft a first click returns. Nothing is written until the second click.
function lgIcDraft(res){
  const c = res.draft;
  return `<div class="ic-panel"><span class="lg-cap">Draft charter · nothing is written yet</span>
    <div class="ic-actions"><input class="ic-name" id="ic-draft-name" value="${esc(LGIC.draftName)}" oninput="lgIcDraftName(this)" aria-label="Charter name"></div>
    ${lgKV([["Signature", esc(c.signature)], ["Allowed tools", esc(c.allowed_tools.join(", ") || "none")],
            ["Risk legs", esc(c.legs.map(l => LGIC_LEG[l]).join(", ") || "none")], ["Source turns", esc(c.source_turns.join(", "))]])}
    ${res.three_legs ? uiNotice("warn", "This charter would allow all three risk legs in one turn.") : ""}
    <div class="ic-actions">${uiButton("Write charter file", {level: "primary", onclick: "lgIcWrite()"})}${uiButton("Cancel", {level: "tertiary", onclick: "lgIcCancel()"})}
</div><p class="ic-foot">The second click writes charters/${esc(lgIcSlug(LGIC.draftName) || c.slug)}.md in the Alfred home.</p></div>`;
}
const lgIcSlug = name => (name || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);

function lgIcStationPanel(d, s){
  const lines = d.lines.filter(l => s.lines.includes(l.id));
  const state = s.state === "off" ? `Off. Turn it on with ${s.flag}.` : s.state === "stub" ? `A stub: it answers with one "coming soon" sentence.${s.flag ? " Registered with " + s.flag + "." : ""}`
    : s.state === "unused" ? "It exists and is on. No turn in this window reached it."
    : s.state === "no_line" ? `${lgPlural(s.turns, "turn")} reached it, and no line stops here yet.` : `${lgPlural(lines.length, "line")} stop${lines.length === 1 ? "s" : ""} here.`;
  return `<section class="ic-panel is-on"><h3>${esc(s.label)}<span class="lg-cap">${esc(LGIC_STATE[s.state])}</span></h3>
    <div class="ic-cols"><div class="ic-col">
    <p>${esc(state)}${s.census ? "" : " This station is not in the census: the map added it from the trace."}</p>
    ${lgKV([["Who decides", esc((d.deciders.find(z => z.id === s.decider) || {}).label || s.decider) + ` · zone ${s.zone}`],
            ["Visits", lgPlural(s.turns, "turn")], ["Calls", lgTok(s.calls)], ["Median duration", s.median_ms == null ? "not recorded" : lgSecs(s.median_ms)],
            ["Failures", lgTok(s.failures)], s.drift ? ["Drift", lgPlural(s.drift, "turn") + " left a charter here"] : null,
            s.blocked ? ["Blocked", lgPlural(s.blocked, "turn") + " stopped here by an enforced charter"] : null,
            s.tools.length ? ["Tools seen", esc(s.tools.join(", "))] : null])}
    ${lgIcLegs(s.legs, s.legs_unknown)}</div>
    <div class="ic-col"><span class="lg-cap">Lines that stop here</span>
    <div class="ic-rows">${lines.map(l => `<div class="ic-row" data-kind="line" data-id="${esc(l.id)}" onclick="lgIcPick(this)">${lgIcRoundel(l)}<span>${esc(lgIcWords(l.signature))}</span><span class="lg-num">${l.stop_turns[s.id]} of ${l.turns}</span></div>`).join("")
      || `<span class="lg-faint">No line stops here.</span>`}</div></div></div></section>`;
}

function lgIcCharterPanel(d, c){
  const armed = LGIC.armed === c.slug, enforceArmed = LGIC.enforceArmed === c.slug;
  const mine = d.turns.filter(t => t.audit.charter === c.slug);
  return `<section class="ic-panel is-on"><h3>${esc(c.name)}<span class="lg-cap">${c.enforced ? "enforced charter" : "charter · audit only"}</span></h3>
    <div class="ic-cols"><div class="ic-col">
    <div class="ic-sig">${esc(c.signature)}</div>
    ${lgKV([["File", `charters/${esc(c.slug)}.md`], ["Allowed tools", esc(c.allowed_tools.join(", ") || "none")], ["On charter", lgPlural(c.on, "turn")],
            ["Drifted", lgPlural(c.drifted, "turn")], ["Blocked", lgPlural(c.blocked || 0, "turn")],
            ["Drawn from", lgPlural(c.source_turns.length, "turn")], ["Created", lgWhen(c.created)]])}
    ${c.enforced ? uiNotice("note", "Enforced: on a turn that starts this way, Alfred refuses any tool outside the allowed list. The model reads the refusal and the turn goes on.")
      : enforceArmed ? uiNotice("warn", "Enforcing refuses every tool outside the allowed list on turns that start this way, including ones you may want. Press again to confirm.") : ""}
    ${lgIcLegs(c.legs_now, c.legs_unknown)}
    ${c.three_legs ? uiNotice("warn", "This charter allows private data, untrusted content and an outbound channel together.") : ""}
    <div class="ic-actions"><input class="ic-name" id="ic-rename" value="${esc(c.name)}" aria-label="New charter name">
      ${uiButton("Rename", {onclick: "lgIcRename(this)", attrs: `data-slug="${esc(c.slug)}"`})}
      ${c.enforced ? uiButton("Stop enforcing", {onclick: "lgIcEnforce(this)", attrs: `data-slug="${esc(c.slug)}" data-on="0"`})
        : uiButton(enforceArmed ? "Confirm enforce" : "Enforce", {level: enforceArmed ? "primary" : "secondary", onclick: "lgIcEnforce(this)", attrs: `data-slug="${esc(c.slug)}" data-on="1"`})}
      ${uiButton(armed ? "Confirm delete" : "Delete", {level: "tertiary", danger: true, onclick: "lgIcDelete(this)", attrs: `data-slug="${esc(c.slug)}"`})}</div>
    ${LGIC.note ? uiNotice("failed", esc(LGIC.note)) : ""}</div>
    <div class="ic-col"><span class="lg-cap">Turns checked against it</span>${lgIcTurnRows(d, mine.map(t => t.turn_id))}
    ${mine.filter(t => t.audit.class === "blocked").map(t => `<p>${lgTurnLink(t.turn_id)} reached for ${esc(t.audit.tool)} at <b>${esc(lgIcStationName(d, t.audit.station))}</b>, and the charter refused it.</p>`).join("")}
    ${mine.filter(t => t.audit.class === "drifted").map(t => `<p>${lgTurnLink(t.turn_id)} left the charter at <b>${esc(lgIcStationName(d, t.audit.station))}</b>: it called ${esc(t.audit.tool)}, which the charter does not allow. Its last stop on the charter was ${esc(lgIcStationName(d, t.audit.after))}.</p>`).join("")}</div></div></section>`;
}

function lgIcLinesPanel(d, sel){
  const rows = d.lines.concat(d.other && d.lines.length ? [d.other] : []).map(l =>
    `<div class="ic-row${sel.kind === "line" && sel.id === l.id ? " is-on" : ""}" data-kind="line" data-id="${esc(l.id)}" onclick="lgIcPick(this)">${lgIcRoundel(l)}
      <span>${esc(l.signature ? lgIcWords(l.signature) : "other routes")}</span><span class="lg-num">${l.turns}${l.three_legs ? " · 3 legs" : ""}</span></div>`).join("");
  return `<section class="ic-panel"><h3>Lines<span class="lg-cap">${d.lines.length} of ${d.accounting.routes} routes</span></h3>
    <div class="ic-rows">${rows || `<span class="lg-faint">No route has ${d.line_min_turns} turns in this window yet.</span>`}</div></section>`;
}

function lgIcChartersPanel(d, sel){
  const a = d.audit || {};
  const enforced = d.charters.filter(c => c.enforced).length;
  return `<section class="ic-panel"><h3>Charters<span class="lg-cap">${enforced ? `${enforced} enforced · the rest audit only` : "audit only · nothing is blocked"}</span></h3>
    <div class="ic-chips">${lgState("ok", `${a.on || 0} on charter`)}${lgState("warn", `${a.drifted || 0} drifted`)}${a.blocked ? lgState("bad", `${a.blocked} blocked`) : ""}${lgState("blocked", `${a.unchartered || 0} unchartered`)}</div>
    <div class="ic-rows">${d.charters.map(c => `<div class="ic-row${sel.kind === "charter" && sel.id === c.slug ? " is-on" : ""}" data-kind="charter" data-id="${esc(c.slug)}" onclick="lgIcPick(this)">
      <span class="lg-cap">${c.enforced ? "enforced" : c.three_legs ? "3 legs" : "charter"}</span><span>${esc(c.name)}</span><span class="lg-num">${c.on} on · ${c.drifted} drifted${c.blocked ? ` · ${c.blocked} blocked` : ""}</span></div>`).join("")
      || `<span class="lg-faint">No charter yet. Select a line with ${d.charter_min_turns} turns and press "Propose charter".</span>`}</div>
    ${(d.charter_files_unread || []).length ? uiNotice("warn", "Not a charter this version can read: " + esc(d.charter_files_unread.join(", "))) : ""}</section>`;
}

function lgIcBoardPanel(){
  const lv = LGIC.live;
  return `<section class="ic-panel"><h3>Departure board<span class="lg-cap">${lv.on ? "a turn is running" : lv.shown ? "last turn" : "waiting for a turn"}</span></h3>
    <div class="ic-board" id="ic-board">${lgIcBoardRows()}</div></section>`;
}
function lgIcBoardRows(){
  const lv = LGIC.live, d = LGIC.data;
  if (!lv.rows.length) return `<span class="lg-faint">Send a message from the chat dock. Each trace event appears here with the station it reached.</span>`;
  const done = lv.done && d ? d.turns.find(t => t.turn_id === lv.done) : null;
  const where = done ? (d.lines.find(l => l.id === done.line) ? `joined line ${done.line}` : "is on no line yet") : "";
  return lv.rows.slice(-16).map(r => `<div class="ic-board-row"><span class="ic-at">+${r.at.toFixed(1)}s</span><span class="ic-stop">${esc(r.stop)}</span><span class="ic-what">${esc(r.what)}</span></div>`).join("")
    + (done ? `<div class="ic-board-row is-end"><span class="ic-at"></span><span class="ic-stop">${esc(where)}</span><span class="ic-what">${esc(done.signature.key)}</span></div>` : "");
}

// ---- ghosts and the comparison --------------------------------------------------
const lgIcSigned = n => n > 0 ? `+${n}` : `${n}`;
function lgIcDelta(d, line){
  const c = d.compare; if (!c || c.error) return "";
  const row = (c.lines || []).find(r => r.id === line.id); if (!row) return "";
  return `<p><span class="lg-cap">Against the window before</span> ${lgPlural(row.before, "turn")} then, ${lgPlural(row.now, "turn")} now (${lgIcSigned(row.delta)})</p>`;
}
function lgIcGhostWords(d, g){
  if (g.kind === "shadow") return `${lgPlural(g.turns, "turn")} of line ${esc(g.of)} skipped memory, and the shadow search found ${g.found} item${g.found === 1 ? "" : "s"} at the median. This is the route with the memory search the gate left out.`;
  if (g.kind === "ablation") return `A rerun without ${esc((g.removed || []).join(", ") || "one block")} ${g.asked.length ? "asked for " + esc(g.asked.join(", ")) : "answered with no tool"}, where the recorded call ${g.recorded.length ? "asked for " + esc(g.recorded.join(", ")) : "answered with no tool"}. A rerun is one call, so the ghost stops one step past the fork.`;
  return `This route was a line in the window before (${lgPlural(g.turns, "turn")}) and is not one now.`;
}
function lgIcGhostPanel(d, g){
  const stops = g.stops.map(s => lgIcStationName(d, s)).join(" → ");
  return `<section class="ic-panel is-on"><h3><span class="ic-ghostmark k-${g.kind}"></span>Ghost line<span class="lg-cap">${esc(LGIC_GHOST[g.kind] || g.kind)}</span></h3>
    <div class="ic-cols"><div class="ic-col"><p>${lgIcGhostWords(d, g)}</p>
    ${g.signature ? `<div class="ic-sig">${esc(g.signature)}</div>` : ""}
    <p><span class="lg-cap">Would have stopped at</span> ${esc(stops)}</p></div>
    <div class="ic-col"><span class="lg-cap">Turns · each opens its context ledger</span>${g.kind === "before"
      ? `<div class="ic-rows">${g.turn_ids.slice(0, 12).map(t => `<span class="ic-row">${lgTurnLink(t)}</span>`).join("")}</div>`
      : lgIcTurnRows(d, g.turn_ids)}</div></div></section>`;
}
function lgIcGhostsPanel(d, sel){
  const ghosts = d.ghosts || [];
  const rows = ghosts.map(g => `<div class="ic-row${sel.kind === "ghost" && sel.id === g.id ? " is-on" : ""}" data-kind="ghost" data-id="${esc(g.id)}" onclick="lgIcPick(this)">
      <span class="ic-ghostmark k-${g.kind}"></span><span>${esc(LGIC_GHOST[g.kind] || g.kind)}${g.of ? " · line " + esc(g.of) : g.letter ? " · was line " + esc(g.letter) : ""}</span><span class="lg-num">${g.turns}</span></div>`).join("");
  return `<section class="ic-panel"><h3>Ghost lines<span class="lg-cap">${LGIC.ghosts ? "drawn hollow on the map" : "hidden"}</span></h3>
    <div class="ic-actions">${uiButton(LGIC.ghosts ? "Hide ghosts" : "Show ghosts", {size: "sm", level: "tertiary", onclick: "lgIcToggleGhosts()"})}</div>
    <div class="ic-rows">${rows || `<span class="lg-faint">No ghost in this window. One appears when the gate skips memory the shadow search would have used, when an ablation rerun takes another step, or, with the comparison on, when a line of the window before is gone.</span>`}</div></section>`;
}
function lgIcComparePanel(d, win){
  const c = d.compare;
  const head = `<h3>Compare<span class="lg-cap">${LGIC.compare ? "this window and the one before it" : "off"}</span></h3>
    <div class="ic-actions">${uiButton(LGIC.compare ? "Stop comparing" : "Compare with the window before", {size: "sm", level: LGIC.compare ? "tertiary" : "secondary", onclick: "lgIcToggleCompare()", attrs: win === "all" ? "disabled" : ""})}</div>`;
  if (win === "all") return `<section class="ic-panel">${head}<span class="lg-faint">The all-time window has no window before it. Pick 7 or 30 days.</span></section>`;
  if (!LGIC.compare || !c) return `<section class="ic-panel">${head}</section>`;
  if (c.error) return `<section class="ic-panel">${head}${uiNotice("note", esc(c.error))}</section>`;
  const lines = (c.lines || []).map(r => {
    const ln = d.lines.find(l => l.id === r.id);
    return `<div class="ic-row" data-kind="line" data-id="${esc(r.id)}" onclick="lgIcPick(this)">${ln ? lgIcRoundel(ln) : ""}<span>${r.before} then, ${r.now} now</span><span class="lg-num">${lgIcSigned(r.delta)}</span></div>`;
  }).join("");
  const moved = Object.entries(c.stations || {}).sort((a, b) => Math.abs(b[1].now - b[1].before) - Math.abs(a[1].now - a[1].before)).slice(0, 6)
    .map(([id, v]) => `${esc(lgIcStationName(d, id))} ${lgIcSigned(v.now - v.before)}`).join(", ");
  return `<section class="ic-panel">${head}
    ${lgKV([["Turns", `${c.turns_before} then, ${c.turns_now} now (${lgIcSigned(c.turns_now - c.turns_before)})`],
            ["Median cost", `${lgUsd(c.usd_before)} then, ${lgUsd(c.usd_now)} now`],
            ["New routes", lgTok((c.routes_new || []).length)], ["Routes gone", lgTok((c.routes_gone || []).length)],
            moved ? ["Stations that moved most", moved] : null])}
    <div class="ic-rows">${lines || `<span class="lg-faint">No line in this window.</span>`}</div>
    <p class="ic-foot">The window before runs from ${lgWhen(c.from)} to ${lgWhen(c.to)}. Its lines that are not lines now are drawn as ghosts.</p></section>`;
}
function lgIcToggleGhosts(){ LGIC.ghosts = !LGIC.ghosts; lgRedraw(); }
function lgIcToggleCompare(){ LGIC.compare = !LGIC.compare; lgRedraw(); }

// ---- the page -----------------------------------------------------------------
function lgIcOrient(d){
  const el = document.getElementById("view");
  return (el ? el.clientWidth : 1000) >= d.layout.landscape_min_width ? "landscape" : "portrait";
}

VIEWS.interchange = lgView(() => {
  const r = lgIcRoute();
  const cmp = LGIC.compare && r.win !== "all";
  const d = lgFetch("interchange:" + r.win + (cmp ? ":compare" : ""), "/api/interchange?window=" + r.win + (cmp ? "&compare=1" : ""), 5000);
  if (!d) return `<div class="lg">${lgLoading("the route map")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  LGIC.data = d; LGIC.orient = lgIcOrient(d);
  const L = d.layout[LGIC.orient], a = d.accounting, lv = LGIC.live;
  const ghosts = d.stations.filter(s => s.ghost).length, three = d.lines.filter(l => l.three_legs).length;
  const band = uiStatBand([
    {label: "Turns in window", value: lgTok(a.turns), sub: `${lgTok(a.turns_all_time)} recorded in all`},
    {label: "Lines", value: lgTok(d.lines.length), sub: `${lgTok(a.on_lines)} turns on a line, ${lgTok(a.other)} on other routes`},
    {label: "Stations", value: lgTok(d.stations.length - ghosts), sub: `${lgTok(ghosts)} more that no line stops at`},
    {label: "Charters", value: lgTok(d.charters.length), sub: `${(d.audit || {}).drifted || 0} turns drifted, ${(d.audit || {}).blocked || 0} blocked`, tone: (d.audit || {}).drifted ? "warn" : ""},
    {label: "Three-leg lines", value: lgTok(three), sub: "private data, untrusted content and outbound together", tone: three ? "warn" : ""}]);
  const tabs = uiTabs(LGIC_WINDOWS.map(([key, label]) => ({label, href: lgIcHref(key, r.kind, r.id), on: key === r.win})));
  const empty = d.lines.length ? "" : uiNotice("note", a.turns
    ? `${lgPlural(a.turns, "turn")} recorded in this window, on ${lgPlural(a.routes, "route")}. A route becomes a line at ${d.line_min_turns} turns, and the busiest route has ${a.largest_route}. The stations below are the ones those turns reached; the hollow ones are waiting.`
    : `No turn is recorded in this window yet (${lgTok(a.turns_all_time)} in all). The map shows every station the harness has. Send a message from the chat dock and a train will ride it.`);
  const line = r.kind === "line" ? (r.id === "other" ? d.other : d.lines.find(l => l.id === r.id)) : null;
  const station = r.kind === "station" ? d.stations.find(s => s.id === r.id) : null;
  const charter = r.kind === "charter" ? d.charters.find(c => c.slug === r.id) : null;
  const ghost = r.kind === "ghost" ? (d.ghosts || []).find(g => g.id === r.id) : null;
  const picked = line ? lgIcLinePanel(d, line, r.win) : station ? lgIcStationPanel(d, station) : charter ? lgIcCharterPanel(d, charter)
    : ghost ? lgIcGhostPanel(d, ghost) : "";
  const routes = d.routes.map(rt => {
    const ln = d.lines.find(l => l.key === rt.key);
    return `<div class="ic-route"><span>${ln ? lgIcRoundel(ln) : `<span class="lg-faint">—</span>`}</span><span class="ic-sig">${esc(rt.key)}</span>
      <span class="lg-num">${rt.turns}</span><span>${ln ? uiButton("Show", {size: "sm", level: "tertiary", onclick: "lgIcPick(this)", attrs: `data-kind="line" data-id="${esc(ln.id)}"`})
        : rt.turn_ids.slice(0, 2).map(t => lgTurnLink(t)).join(" ")}</span></div>`;
  }).join("");
  const unplaced = Object.entries(a.no_station).map(([k, n]) => `${k} ${n}`).join(", ");
  const nowhere = Object.values(a.no_station).reduce((n, v) => n + v, 0);
  const unknown = Object.entries(a.unknown).map(([k, n]) => `${n} ${k}`).join(", ");
  const outside = Object.entries(a.outside_turns).map(([k, n]) => `${k} ${n}`).join(", ");
  requestAnimationFrame(lgIcMount);
  return `<div class="lg ic">${band}${tabs}${empty}
    <div class="ic-stage"><div class="ic-map is-${LGIC.orient}${picked ? " has-pick" : ""}${lv.on ? " is-running" : ""}" id="ic-map">
        <div class="ic-now${lv.on ? " is-live" : ""}" id="ic-now"><i class="ic-pip"></i><b id="ic-now-stop">${lv.on ? "live" : "idle"}</b><span class="ic-now-msg" id="ic-now-msg">${lv.on ? "" : "The map is drawn from the trace. A train rides it while a turn runs."}</span></div>
        ${lgIcSvg(d, L, r)}${lgIcLegend(d)}</div>
      <aside class="ic-side">${picked}<div class="ic-stack">${lgIcBoardPanel()}${lgIcChartersPanel(d, r)}</div><div class="ic-stack">${lgIcLinesPanel(d, r)}${lgIcGhostsPanel(d, r)}${lgIcComparePanel(d, r.win)}</div></aside></div>
    ${lgSec("Every route in this window", `${a.routes} routes · signature: triage | gate | skills | tools | exit`)}
    <div><div class="ic-route is-head"><span class="lg-cap">Line</span><span class="lg-cap">Signature</span><span class="lg-cap lg-num">Turns</span><span class="lg-cap">Open</span></div>${routes}</div>
    <p class="ic-foot">${lgTok(a.events)} trace lines in ${lgPlural(a.turns, "turn")}: ${lgTok(a.placed)} placed at a station, ${lgTok(nowhere)} deliberately at none${unplaced ? ` (${esc(unplaced)})` : ""}${
      unknown ? `, ${esc(unknown)} of a kind the census does not know` : ""}.
      ${outside ? `Outside any turn: ${esc(outside)}.` : "Nothing was written outside a turn."}
      ${a.not_in_census.length ? `Not in the census, added from the trace: ${esc(a.not_in_census.join(", "))}.` : "Every station is in the census."}</p></div>`;
});

window.addEventListener("resize", () => {
  if (LGIC.data && location.hash.startsWith("#interchange") && lgIcOrient(LGIC.data) !== LGIC.orient) lgRedraw();
});

// ---- charter actions ----------------------------------------------------------
async function lgIcPropose(el){
  const res = await postJSON("/api/charter", {action: "propose", signature: el.dataset.key, window: lgIcRoute().win});
  LGIC.note = res.error || "";
  LGIC.draft = res.draft ? {...res, key: el.dataset.key} : null;
  LGIC.draftName = res.draft ? res.draft.name : "";
  lgRedraw();
}
function lgIcDraftName(el){ LGIC.draftName = el.value; }
function lgIcCancel(){ LGIC.draft = null; LGIC.note = ""; lgRedraw(); }
async function lgIcWrite(){
  if (!LGIC.draft) return;
  const win = lgIcRoute().win;
  const res = await postJSON("/api/charter", {action: "write", confirm: true, signature: LGIC.draft.key, window: win, name: LGIC.draftName});
  if (res.error){ LGIC.note = res.error; lgRedraw(); return; }
  LGIC.draft = null; LGIC.note = "";
  lgStale("interchange");
  lgGo(lgIcHref(win, "charter", res.charter.slug));
}
async function lgIcRename(el){
  const input = document.getElementById("ic-rename"), win = lgIcRoute().win;
  const res = await postJSON("/api/charter", {action: "rename", slug: el.dataset.slug, name: input ? input.value : ""});
  if (res.error){ LGIC.note = res.error; lgRedraw(); return; }
  LGIC.note = ""; lgStale("interchange");
  lgGo(lgIcHref(win, "charter", res.charter.slug));
}
async function lgIcEnforce(el){
  const slug = el.dataset.slug, on = el.dataset.on === "1";
  if (on && LGIC.enforceArmed !== slug){ LGIC.enforceArmed = slug; lgRedraw(); return; }   // the first click only arms it
  const res = await postJSON("/api/charter", {action: "enforce", slug, on, confirm: on});
  LGIC.enforceArmed = "";
  LGIC.note = res.error || "";
  lgStale("interchange");
  lgRedraw();
}
async function lgIcDelete(el){
  const slug = el.dataset.slug, win = lgIcRoute().win;
  if (LGIC.armed !== slug){ LGIC.armed = slug; lgRedraw(); return; }   // the first click only arms it
  const res = await postJSON("/api/charter", {action: "delete", confirm: true, slug});
  LGIC.armed = "";
  if (res.error){ LGIC.note = res.error; lgRedraw(); return; }
  lgStale("interchange");
  lgGo(lgIcHref(win));
}

// ---- live: a train rides the track as the trace arrives -------------------------
// Runs after every draw: measures the two rails, finds each station's place
// along them, and puts back the train and its trail.
function lgIcMount(){
  const d = LGIC.data, railA = document.getElementById("ic-rail-a"), railB = document.getElementById("ic-rail-b");
  if (!d || !railA) return;
  const L = d.layout[LGIC.orient], onB = new Set(L.rails.on_b);
  const nearest = (el, x, y) => {
    const total = el.getTotalLength(); let best = 0, bestD = Infinity;
    for (let len = 0; len <= total; len += 3){ const p = el.getPointAtLength(len), dd = (p.x - x) ** 2 + (p.y - y) ** 2; if (dd < bestD){ bestD = dd; best = len; } }
    return best;
  };
  LGIC.at = {};
  for (const [id, [x, y]] of Object.entries(L.stations)){
    const rail = onB.has(id) && L.rails.b.length ? "b" : "a";
    LGIC.at[id] = {rail, len: nearest(rail === "a" ? railA : railB, x, y)};
  }
  LGIC.junction = L.rails.junction ? nearest(railA, L.rails.junction[0], L.rails.junction[1]) : 0;
  // The two layouts measure their rails differently, so the trail and the
  // train are put back from the stations the turn reached, not from lengths.
  const lv = LGIC.live;
  if (!lv.shown) return;
  lv.max = {a: 0, b: 0};
  for (const id of lv.seen){
    const at = LGIC.at[id]; if (!at) continue;
    lv.max[at.rail] = Math.max(lv.max[at.rail], at.len);
    if (at.rail === "b") lv.max.a = Math.max(lv.max.a, LGIC.junction);
  }
  const here = LGIC.at[LGIC.last];
  if (here && !lv.riding) LGIC.train = {rail: here.rail, len: here.len};
  if (LGIC.train) lgIcPlace(LGIC.train.rail, LGIC.train.len);
}

// Moves the train to a point on a rail and lengthens the trail behind it.
function lgIcPlace(rail, len){
  const lv = LGIC.live, el = document.getElementById("ic-rail-" + rail), train = document.getElementById("ic-train");
  lv.max[rail] = Math.max(lv.max[rail], len);
  if (rail === "b") lv.max.a = Math.max(lv.max.a, LGIC.junction);
  if (!el || !train || !el.getTotalLength()) return;
  const p = el.getPointAtLength(Math.min(len, el.getTotalLength()));
  train.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`);
  train.classList.add("is-on");
  for (const r of ["a", "b"]){
    const trail = document.getElementById("ic-trail-" + r), base = document.getElementById("ic-rail-" + r);
    if (!trail || !base) continue;
    trail.style.strokeDasharray = `${lv.max[r].toFixed(1)} ${(base.getTotalLength() + 10).toFixed(1)}`;
    trail.classList.toggle("is-on", lv.max[r] > 0);
  }
}

function lgIcArrive(station){
  const lv = LGIC.live;
  LGIC.last = station;
  if (!lv.seen.includes(station)) lv.seen.push(station);
  document.querySelectorAll(".ic-st,.ic-label").forEach(el => {
    if ((el.dataset.st || el.dataset.label) !== station) return;
    el.classList.add("is-seen");
    if (el.dataset.st){ el.classList.add("is-hot"); setTimeout(() => el.classList.remove("is-hot"), 700); }
    const zone = el.dataset.zone && document.querySelector(`.ic-zone[data-zone="${el.dataset.zone}"]`);
    if (zone){ zone.classList.add("is-on"); setTimeout(() => zone.classList.remove("is-on"), 700); }
  });
}

function lgIcNext(){
  const lv = LGIC.live, station = lv.queue.shift();
  if (station == null){ lv.riding = false; return; }
  lv.riding = true;
  const to = LGIC.at[station];
  if (!to){ lgIcArrive(station); lgIcNext(); return; }   // a station the map has not drawn yet
  const from = LGIC.train || {rail: "a", len: 0};
  const legs = from.rail === to.rail ? [[from.rail, from.len, to.len]]
    : from.rail === "a" ? [["a", from.len, LGIC.junction], ["b", 0, to.len]] : [["b", from.len, 0], ["a", LGIC.junction, to.len]];
  const total = legs.reduce((n, l) => n + Math.abs(l[2] - l[1]), 0);
  const still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ms = still || !total ? 0 : Math.max(160, Math.min(480, total * 1.8)), t0 = performance.now();
  const step = () => {
    const k = ms ? Math.min(1, (performance.now() - t0) / ms) : 1;
    let left = k * total, at = legs[legs.length - 1];
    for (const leg of legs){ const span = Math.abs(leg[2] - leg[1]); if (left <= span){ at = leg; break; } left -= span; }
    const span = Math.abs(at[2] - at[1]);
    lgIcPlace(at[0], at[1] + Math.sign(at[2] - at[1]) * Math.min(left, span));
    if (k < 1) return document.hidden ? setTimeout(step, 40) : requestAnimationFrame(step);
    LGIC.train = {rail: to.rail, len: to.len};
    lgIcArrive(station);
    lgIcNext();
  };
  step();
}

// Which stations one trace event is evidence of, from the server's own table.
function lgIcStops(ev, d){
  const live = d.live, t = ev.type, lv = LGIC.live;
  if (t === "llm"){
    const kind = ev.kind || "loop", stop = live.llm[kind] || "call:" + kind;
    return (kind === "loop" || kind === "final") && !lv.seen.includes("prompt_assembly") && !lv.queue.includes("prompt_assembly") ? ["prompt_assembly", stop] : [stop];
  }
  if (t === "tool") return [ev.source && ev.source !== "local" ? (ev.source.startsWith("mcp:") ? ev.source : "mcp:" + ev.source) : (ev.tool || "?")];
  if (t === "gate") return ev.decision === "retrieve" ? ["retrieval_gate", "memory_search"] : ["retrieval_gate"];
  if (t === "gate_retrieved") return [];
  if (live.events[t]) return [live.events[t]];
  return live.no_station.includes(t) ? [] : ["event:" + t];
}
function lgIcDetail(ev){
  const u = ev.usage || {};
  return ev.type === "llm" ? `${ev.kind || "loop"} call · ${lgTokShort(u.in || 0)} in, ${lgTokShort(u.out || 0)} out${ev.stop_reason ? " · " + ev.stop_reason : ""}`
    : ev.type === "tool" ? `${ev.tool}${ev.ok === false ? " failed" : ""}${ev.duration_ms != null ? " · " + lgSecs(ev.duration_ms) : ""}`
    : ev.type === "gate" ? `${ev.decision}${ev.reason ? " · " + lgClip(ev.reason, 60) : ""}`
    : ev.type === "triage" ? `route ${ev.route}`
    : ev.type === "skill_match" ? ((ev.skills || []).filter(s => s.loaded).map(s => s.name).join(", ") || "no skill loaded")
    : ev.type === "consolidation" ? `${ev.new_facts || 0} facts kept`
    : ev.type === "turn_end" ? `reply sent · ${ev.iterations || 0} loop steps` : ev.type;
}

// Called by js/diagram.js for every trace event, whichever gateway the turn
// came through. It works with the page closed too, so opening the map
// mid-turn shows the trail so far.
function lgIcLive(ev){
  if (!ev || !ev.type) return;
  const lv = LGIC.live, d = LGIC.data;
  const board = (stop, what) => {
    const at = Math.max(0, ((Date.parse(ev.ts) || Date.now()) - lv.t0) / 1000);
    lv.rows.push({at, stop: d ? lgIcStationName(d, stop) : stop, what});
    const el = document.getElementById("ic-board"), now = document.getElementById("ic-now");
    if (el) el.innerHTML = lgIcBoardRows();
    const map = document.getElementById("ic-map"); if (map) map.classList.toggle("is-running", lv.on);
    if (now){ now.classList.toggle("is-live", lv.on);
      document.getElementById("ic-now-stop").textContent = d ? lgIcStationName(d, stop) : stop;
      document.getElementById("ic-now-msg").textContent = what; }
  };
  const go = stop => { lv.queue.push(stop); if (!lv.riding) lgIcNext(); };
  if (ev.type === "turn_start"){
    Object.assign(lv, {on: true, shown: true, turn: ev.turn_id || "", t0: Date.parse(ev.ts) || Date.now(), seen: [], rows: [], max: {a: 0, b: 0}, queue: [], riding: false, done: ""});
    LGIC.train = null; LGIC.last = "";
    document.querySelectorAll(".ic-st.is-seen,.ic-label.is-seen").forEach(el => el.classList.remove("is-seen"));
    board("gateway", lgClip(ev.user_message || "a message arrived", 80));
    go("gateway");
    return;
  }
  if (!lv.on) return;
  if (!d){ if (ev.type === "turn_end") lv.on = false; return; }
  const stops = lgIcStops(ev, d);
  if (stops.length) board(stops[stops.length - 1], lgIcDetail(ev));
  stops.forEach(go);
  if (ev.type === "turn_end"){
    lv.on = false; lv.done = ev.turn_id || lv.turn;
    lgStale("interchange");   // the turn is in the trace now: fetch the map again
    const now = document.getElementById("ic-now"), map = document.getElementById("ic-map");
    if (now) now.classList.remove("is-live");
    if (map) map.classList.remove("is-running");
  }
}
