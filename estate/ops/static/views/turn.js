// estate dashboard v2: one turn (#turn/<id>). The header says why the loop
// ended; the tabs are Context (the ledger, context-ledger.js), Skills
// (skill-trace.js), Gate (gate-audit.js) and Timeline (the Observability
// waterfall). #turns lists the turns. Data: /api/turns, /api/turn-context.

const LGT = {id: null, replay: false, bi: null, live: null, blobs: {}, orig: false, timer: null};
const LG_LOOP = ["loop", "final"];

// #turn/<id>[/skills|/gate|/timeline][/call/<n>[/block/<block_id>|/out/<i>]]
function lgRoute(){
  const p = (location.hash || "").slice(1).split("/");
  const r = {view: p[0], id: decodeURIComponent(p[1] || ""), tab: "context", call: null, block: null, out: null};
  for (let i = 2; i < p.length; i++){
    if (p[i] === "skills" || p[i] === "gate" || p[i] === "timeline") r.tab = p[i];
    else if (p[i] === "call") r.call = Number(p[++i]) || null;
    else if (p[i] === "block") r.block = p[++i] || null;
    else if (p[i] === "out") r.out = p[i + 1] != null ? Number(p[++i]) : null;
  }
  return r;
}

function lgTurnCtx(id){
  const key = "turn:" + id;
  const ctx = lgFetch(key, "/api/turn-context?turn=" + encodeURIComponent(id));
  // A turn that is still running is read again every second and a half.
  if (LGT.live === id || (ctx && ctx.found && (ctx.turn || {}).unfinished)) LG.used[key].maxAge = 1500;
  return ctx;
}

function lgTurnHead(ctx){
  const t = ctx.turn || {}, exit = ctx.exit || {}, calls = ctx.calls || [];
  const e = LG_EXIT[exit.reason] || {word: exit.reason || "Not recorded", state: "blocked"};
  const loops = calls.filter(c => LG_LOOP.includes(c.kind)).length;
  const tin = calls.length ? calls.reduce((n, c) => n + (c.input_total || 0), 0) : t.tokens_in;
  const tout = calls.length ? calls.reduce((n, c) => n + ((c.usage || {}).output_tokens || 0), 0) : t.tokens_out;
  const loaded = ((ctx.skill_match || {}).skills || []).filter(s => s.loaded);
  const detail = exit.detail ? exit.detail[0].toUpperCase() + exit.detail.slice(1) + "." : "";
  const fin = calls.filter(c => c.kind === "final").length;
  const ran = exit.iterations == null ? ""
    : fin ? ` The loop made ${lgPlural(exit.iterations, "call")} with tools on. Then ${lgPlural(fin, "more call")} with tools off wrote the answer.`
    : ` The loop made ${lgPlural(exit.iterations, "call")}.`;
  const stop = !exit.stop_reason ? "" : fin ? ` The last call with tools on stopped with ${exit.stop_reason}.` : ` The last call stopped with ${exit.stop_reason}.`;
  const figs = [["Model calls", lgTok(calls.length), `${loops - fin} in the loop, ${fin ? fin + " forced answer, " : ""}${calls.length - loops} beside it`],
                ["Input tokens", lgTok(tin), "summed over the calls"],
                ["Output tokens", lgTok(tout), ""],
                ["Cost", lgUsd(t.usd), t.has_receipt ? "from the receipt" : "estimated"],
                ["Time", lgSecs(t.latency_ms), ""]];
  return `<div class="lg-head">
    <div>
      <div class="lg-cap">The message this turn answered</div>
      <div class="lg-msg">${esc(t.user_message || "")}</div>
      <div class="lg-msg-meta">${lgGateChip((ctx.gate || {}).decision)}${
        loaded.map(s => `<a href="${lgTurnHref(ctx.turn_id, null, null, "skills")}" title="This skill loaded for the message.">${lgChip("skill", s.name)}</a>`).join("")}
        <span class="lg-cap">${lgWhen(t.ts)}</span><span class="lg-cap">${esc(ctx.turn_id)}</span>${
        LGT.live === ctx.turn_id ? uiBadge("running", "live") : ""}</div>
    </div>
    <div class="lg-exit s-${e.state}">
      <span class="lg-cap">Why the loop ended</span>
      <span class="lg-exit-word">${esc(e.word)}</span>
      <span class="lg-exit-why">${esc(detail + ran + stop)}</span>
    </div>
    <div class="lg-figs">${figs.map(([k, v, s]) =>
      `<div class="lg-fig"><span class="lg-cap">${k}</span><b>${v}</b>${s ? `<span class="lg-cap">${s}</span>` : ""}</div>`).join("")}</div>
  </div>`;
}

function lgTurnTabs(ctx, r){
  const id = ctx.turn_id, loaded = ((ctx.skill_match || {}).skills || []).filter(s => s.loaded).length;
  return uiTabs([
    {label: "Context", href: lgTurnHref(id), on: r.tab === "context", count: (ctx.calls || []).length},
    {label: "Skills", href: lgTurnHref(id, null, null, "skills"), on: r.tab === "skills", count: loaded},
    {label: "Gate", href: lgTurnHref(id, null, null, "gate"), on: r.tab === "gate"},
    {label: "Timeline", href: lgTurnHref(id, null, null, "timeline"), on: r.tab === "timeline"}]);
}

// The Observability waterfall for this turn, unchanged (js/observe.js).
function lgTimelineTab(ctx){
  const t = ctx.turn;
  if (!t || !t.steps) return uiNotice("note", "This turn has no recorded steps.");
  const key = obsTurnKey(t, 0);
  const total = Math.max(t.latency_ms || 0, ...t.steps.map(s => s.at_ms || 0)) || null;
  return uiCard(obsTurnHead(t, key) + obsWaterfall(t, key, total), {size: "sm", cls: "obs-wf"});
}

// Decision 0013: where the turn's time went, one bar under the header.
// Data: GET /api/turns/<id>/time.
const LG_TIME_PARTS = [["gate", "Gate"], ["model", "Model"], ["tools", "Tools"],
                       ["subagents", "Subagents"], ["waiting", "Waiting"]];
function lgTimeBar(id){
  const d = lgFetch("time:" + id, "/api/turns/" + encodeURIComponent(id) + "/time");
  if (!d || !d.found || !d.total_ms) return "";
  const p = d.parts || {};
  const segs = LG_TIME_PARTS.map(([k, label], i) => p[k] > 0
    ? `<span class="lg-time-seg" title="${label}: ${lgSecs(p[k])}" style="width:${(100 * p[k] / d.total_ms).toFixed(2)}%;background:var(--chart-${i + 1})"></span>` : "").join("");
  const legend = LG_TIME_PARTS.map(([k, label], i) =>
    `<span class="lg-cap"><span class="lg-time-key" style="background:var(--chart-${i + 1})"></span> ${label} ${lgSecs(p[k] || 0)}</span>`).join(" ");
  return `<div class="lg-timebar"><span class="lg-cap">Where the time went</span>
    <div class="lg-time-track">${segs}</div>${legend}</div>`;
}

// Decision 0013: keep this turn as a golden fixture candidate, in
// evals/deterministic/golden/pending/, for the owner to keep or delete.
async function lgPromote(id){
  LGT.promote = {id, busy: true, text: ""}; lgRedraw();
  let out;
  try { out = await postJSON("/api/turns/" + encodeURIComponent(id) + "/promote", {}); }
  catch (e) { out = {ok: false, error: String(e)}; }
  LGT.promote = {id, busy: false, ok: !!(out && out.ok),
                 text: out && out.ok ? "Saved as a candidate: " + out.path + ". Keep it by moving it up to golden/, or delete it."
                                     : (out && out.error) || "Not saved."};
  lgRedraw();
}
function lgPromoteBar(id){
  const p = LGT.promote && LGT.promote.id === id ? LGT.promote : null;
  const btn = uiButton("Promote to eval", {level: "secondary", size: "sm", onclick: `lgPromote('${esc(id)}')`,
    title: "Keep this turn's input, tool calls and reply as a golden fixture candidate",
    attrs: p && p.busy ? "disabled" : ""});
  return `<div class="lg-legend">${btn}${p && p.text ? uiNotice(p.ok ? "note" : "warn", esc(p.text)) : ""}</div>`;
}

VIEWS.turn = lgView(() => {
  const r = lgRoute();
  if (!r.id) return VIEWS.turns();
  const ctx = lgTurnCtx(r.id);
  if (!ctx) return `<div class="lg">${lgLoading("the turn")}</div>`;
  if (ctx.error) return `<div class="lg">${lgFailed(ctx)}</div>`;
  if (!ctx.found) return `<div class="lg">${uiNotice("warn",
    `No recorded turn has the id <code>${esc(r.id)}</code>.`, uiLink("All turns", "#turns"))}</div>`;
  if (LGT.id !== r.id){ LGT.id = r.id; LGT.replay = true; LGT.orig = false; LGT.bi = null; }
  const body = r.tab === "skills" ? lgSkillTab(ctx) : r.tab === "gate" ? lgGateTab(ctx)
    : r.tab === "timeline" ? lgTimelineTab(ctx) : lgContextTab(ctx, r);
  return `<div class="lg">${lgTurnHead(ctx)}${lgTimeBar(r.id)}${lgPromoteBar(r.id)}${lgTurnTabs(ctx, r)}${body}</div>`;
});

// ---- the list of turns (#turns) ----------------------------------------------
// Decision 0013: four failure signals per turn, each a filter.
const LG_FAILS = [["loop_guard", "Loop guard", t => t.loop_guard], ["tool_errors", "Tool errors", t => t.tool_errors],
                  ["declined", "Declined", t => t.declined], ["thumb", "Thumbs down", t => t.thumb === "down" ? 1 : 0]];
function lgFail(key){ LGT.fail = LGT.fail === key ? "" : key; lgRedraw(); }
function lgFailBar(all){
  return `<div class="lg-legend"><span class="lg-cap">Show only</span>${LG_FAILS.map(([k, label, n]) => {
    const count = all.filter(t => n(t)).length;
    return uiButton(`${label} ${count}`, {level: LGT.fail === k ? "primary" : "secondary", size: "sm",
      onclick: `lgFail('${k}')`, title: LGT.fail === k ? "Show every turn again" : `Only turns with ${label.toLowerCase()}`});
  }).join("")}</div>`;
}
// Decision 0079: whose turns to show, Alfred's, Fox's or both.
const LG_AGENTS = [["", "Both"], ["alfred", "Alfred"], ["fox", "Fox"]];
function lgAgentBar(all){
  return `<div class="lg-legend"><span class="lg-cap">Agent</span>${LG_AGENTS.map(([k, label]) => {
    const count = k ? all.filter(t => (t.agent || "alfred") === k).length : all.length;
    return uiButton(`${label} ${count}`, {level: (LGT.agent || "") === k ? "primary" : "secondary", size: "sm",
      onclick: `lgAgent('${k}')`, title: k ? `Only ${label}'s turns` : "Every turn"});
  }).join("")}</div>`;
}
function lgAgent(k){ LGT.agent = k; lgRedraw(); }
function lgSignals(t){
  const out = [];
  if (t.loop_guard) out.push(`${t.loop_guard} loop`);
  if (t.tool_errors) out.push(`${t.tool_errors} err`);
  if (t.declined) out.push(`${t.declined} declined`);
  if (t.thumb === "down") out.push("thumb down");
  return out.join(", ");
}

VIEWS.turns = lgView(() => {
  const data = lgFetch("turns", "/api/turns", 4000);
  if (!data) return `<div class="lg">${lgLoading("the turns")}</div>`;
  if (data.error) return `<div class="lg">${lgFailed(data)}</div>`;
  const every = data.turns || [];
  const pick = LG_FAILS.find(([k]) => k === LGT.fail);
  const mine = LGT.agent ? every.filter(t => (t.agent || "alfred") === LGT.agent) : every;
  const turns = pick ? mine.filter(t => pick[2](t)) : mine;
  if (!every.length) return `<div class="lg">${uiNotice("note",
    "No turn is recorded yet. Send a message in the chat dock, then open the turn here.")}</div>`;
  if (!turns.length) return `<div class="lg">${lgAgentBar(every)}${lgFailBar(every)}${uiNotice("note", "No turn in this list has that signal.")}</div>`;
  const max = lgAxis(Math.max(...turns.map(t => t.peak_total || 0))).max;
  const sum = k => turns.reduce((n, t) => n + (t[k] || 0), 0);
  const forced = turns.filter(t => (t.exit || {}).reason && (t.exit || {}).reason.startsWith("max_iterations")).length;
  const band = uiStatBand([
    {label: "Turns", value: lgTok(turns.length), sub: data.total > turns.length ? `the newest of ${lgTok(data.total)}` : "recorded"},
    {label: "Model calls", value: lgTok(sum("calls")), sub: `${lgTok(sum("loop_calls"))} in the loop, ablation reruns not counted`},
    {label: "Input tokens", value: lgTok(sum("tokens_in")), sub: "all calls"},
    {label: "Cost", value: lgUsd(sum("usd")), sub: "estimated, ablation reruns not counted"},
    {label: "Hit the step limit", value: lgTok(forced), sub: forced ? "the loop was cut off" : "no turn was cut off",
     tone: forced ? "" : "ok"}]);
  const head = `<div class="lg-trow is-head"><span class="lg-cap">When</span><span class="lg-cap">Message</span>
    <span class="lg-cap">Exit, gate, skills</span><span class="lg-cap">Signals</span><span class="lg-cap">Largest call, 0 to ${lgTokShort(max)} tokens</span>
    <span class="lg-cap lg-num">Tokens in</span><span class="lg-cap lg-num">Cost</span><span class="lg-cap lg-num">Time</span></div>`;
  const rows = turns.map(t => `<a class="lg-trow${LGT.live === t.turn_id ? " is-live" : ""}" href="${lgTurnHref(t.turn_id)}">
    <span class="lg-cap">${lgWhen(t.ts)}</span>
    <span class="lg-tmsg" title="${esc(t.user_message || "")}">${t.agent === "fox" ? lgChip("skill", "Fox") : ""}${esc(t.user_message || "")}</span>
    <span class="lg-tchips">${lgExitChip(t.exit)}${lgGateChip(t.gate)}${(t.skills || []).map(s => lgChip("skill", s)).join("")}</span>
    <span class="lg-cap lg-tsig">${esc(lgSignals(t))}</span>
    ${lgMini(t.peak || {}, max)}
    <span class="lg-num lg-mono">${lgTok(t.tokens_in)}</span>
    <span class="lg-num lg-mono">${lgUsd(t.usd)}</span>
    <span class="lg-num lg-mono">${lgSecs(t.latency_ms)}</span></a>`).join("");
  const used = LG_TYPES.filter(type => turns.some(t => (t.peak || {})[type]));
  return `<div class="lg">${band}${lgAgentBar(every)}${lgFailBar(every)}
    <p class="lg-lede">Each row is one turn. The bar is the largest prompt the turn sent, split by block type and drawn on one scale for every row. Open a turn to see each call.</p>
    <div class="lg-legend">${used.map(t => lgChip(t)).join("")}</div>
    <div>${head}${rows}</div></div>`;
});

// ---- live turns ---------------------------------------------------------------
// render.js hands every chat-stream event here. A manifest means a call just
// finished: the open turn is read again and its newest call pulses. The end of
// the stream reads everything again and replays the turn if it is open.
function ledgerLive(ev){
  if (!ev || !ev.kind) return;
  if (ev.kind === "context_manifest" && ev.turn_id){
    LGT.live = ev.turn_id;
    lgStale("turn:" + ev.turn_id); lgStale("turns");
  } else if (ev.kind === "done" || ev.kind === "error"){
    const was = LGT.live;
    LGT.live = null;
    lgStale("");
    if (was && lgRoute().view === "turn" && lgRoute().id === was){ LGT.replay = true; LG.dirty = true; }
    else if (was) LG.dirty = true;
  }
}

// ---- keys ---------------------------------------------------------------------
// Up and Down step through the calls, Left and Right through the blocks of the
// selected call, Escape closes the readout, R replays.
document.addEventListener("keydown", e => {
  const r = lgRoute();
  if (r.view !== "turn" || r.tab !== "context" || e.metaKey || e.ctrlKey || e.altKey) return;
  const el = e.target;
  if (el && el.matches && el.matches("input,textarea,select,[contenteditable]")) return;
  if (document.querySelector("dialog[open]")) return;
  const ctx = (LG.cache["turn:" + r.id] || {}).data, calls = (ctx || {}).calls || [];
  if (!calls.length) return;
  const ci = calls.findIndex(c => c.call_index === r.call);
  if (e.key === "ArrowDown" || e.key === "ArrowUp"){
    const next = calls[Math.max(0, Math.min(calls.length - 1, ci < 0 ? 0 : ci + (e.key === "ArrowDown" ? 1 : -1)))];
    const keep = r.block && (next.blocks || []).findIndex(b => b.block_id === r.block);
    LGT.bi = keep != null && keep >= 0 ? keep : null;
    lgGo(lgTurnHref(r.id, next.call_index, LGT.bi != null ? r.block : null));
  } else if (e.key === "ArrowRight" || e.key === "ArrowLeft"){
    const call = calls[ci < 0 ? 0 : ci], blocks = call.blocks || [], outs = call.outputs || [];
    const sel = lgSelected(ctx, r);
    const at = sel.oi >= 0 ? blocks.length + sel.oi : sel.bi;
    const to = Math.max(0, Math.min(blocks.length + outs.length - 1, at < 0 ? 0 : at + (e.key === "ArrowRight" ? 1 : -1)));
    if (to < blocks.length) lgSelBlock(call.call_index, to, true);
    else lgSelOut(call.call_index, to - blocks.length, true);
  } else if (e.key === "Escape" && (r.call != null)){
    lgGo(lgTurnHref(r.id));
  } else if (e.key === "r" || e.key === "R"){
    lgReplay();
  } else return;
  e.preventDefault();
});
