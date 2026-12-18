// estate dashboard v2: the context ledger, the Context tab of a turn. One row per
// model call on one token axis: the input as blocks sized by tokens, then the
// output. Between two loop calls, the diff. The readout at the foot explains
// the selected block or call. Data: /api/turn-context and /api/blob.

const LG_DETAIL = {terms: "Matched words", score: "Score", threshold: "Threshold", rank: "Rank",
  gate_reason: "The gate's recorded reason", query: "Search query", slot_score: "Slot gate score",
  tool: "Tool", tool_use_id: "Tool call id", iteration: "Loop call", before_chars: "Characters before the trim",
  after_chars: "Characters after the trim", window: "History window", position: "Position in the window",
  count: "Tools registered", names: "Tool names", prompt: "Prompt", pages: "Brain pages"};

// What the route selects: {call, bi (block index), oi (output index)}.
function lgSelected(ctx, r){
  const call = (ctx.calls || []).find(c => c.call_index === r.call) || null;
  let bi = -1, oi = -1;
  if (call && r.block){
    const blocks = call.blocks || [];
    bi = LGT.bi != null && blocks[LGT.bi] && blocks[LGT.bi].block_id === r.block ? LGT.bi
      : blocks.findIndex(b => b.block_id === r.block);
  } else if (call && r.out != null && (call.outputs || [])[r.out]) oi = r.out;
  return {call, bi, oi};
}
function lgSelCall(n){
  const r = lgRoute();
  lgGo(r.call === n && !r.block && r.out == null ? lgTurnHref(r.id) : lgTurnHref(r.id, n));
}
function lgSelBlock(n, i, keep){
  const r = lgRoute(), ctx = (LG.cache["turn:" + r.id] || {}).data;
  const call = ((ctx || {}).calls || []).find(c => c.call_index === n);
  const b = call && (call.blocks || [])[i];
  if (!b) return;
  const same = !keep && r.call === n && lgSelected(ctx, r).bi === i;
  LGT.bi = same ? null : i; LGT.orig = false;
  lgGo(same ? lgTurnHref(r.id, n) : lgTurnHref(r.id, n, b.block_id));
}
function lgSelOut(n, i, keep){
  const r = lgRoute();
  LGT.bi = null;
  lgGo(!keep && r.call === n && r.out === i ? lgTurnHref(r.id, n) : lgTurnHref(r.id, n) + "/out/" + i);
}
function lgReplay(){ LGT.replay = true; lgRedraw(); }
function lgShowOrig(on){ LGT.orig = !!on; lgRedraw(); }
function lgToggleList(){ LGT.list = LGT.list === false; lgRedraw(); }

// Under each bar, the same blocks as rows: the type, the rule that inserted
// the block, its tokens and its cache state can be read without selecting it.
// Blocks a call sent again unchanged fold into one row.
const LG_SINCE = {stable: "re-sent unchanged", appended: "new in this call", trimmed: "trimmed"};
function lgBlockList(call, on, sel, head){
  const blocks = call.blocks || [];
  if (!blocks.length || LGT.list === false) return "";
  const stable = blocks.filter(b => b.state === "stable");
  const fold = stable.length > 2;
  const rows = blocks.map((b, i) => fold && b.state === "stable" ? "" :
    `<button type="button" class="lg-brow${on && sel.bi === i ? " is-on" : ""}" style="${lgHue(b.type)}" onclick="lgSelBlock(${call.call_index},${i},true)">
      <span class="lg-brow-t"><i class="lg-sw"></i>${esc(LG_LABEL[b.type] || b.type)}${b.ref ? ` <span class="lg-faint">${esc(lgClip(String(b.ref), 22))}</span>` : ""}</span>
      <code>${esc(b.rule || "unattributed")}</code>
      <span>${LG_SINCE[b.state] || "first sent"}</span>
      <span>${b.in_cached_prefix ? "cached" : "not cached"}</span>
      <span class="lg-num">${lgTok(b.tokens)}</span></button>`).join("");
  const folded = fold ? `<div class="lg-brow is-fold"><span class="lg-brow-t">${lgPlural(stable.length, "block")} listed under an earlier call</span>
      <span></span><span>re-sent unchanged</span>
      <span>${stable.some(b => b.in_cached_prefix) ? "some cached" : "not cached"}</span>
      <span class="lg-num">${lgTok(stable.reduce((n, b) => n + (b.tokens || 0), 0))}</span></div>` : "";
  const top = head ? `<div class="lg-brow is-head"><span class="lg-cap">Block</span><span class="lg-cap">Rule</span>
      <span class="lg-cap">Since last call</span><span class="lg-cap">Cache</span><span class="lg-cap lg-num">Tokens</span></div>` : "";
  return `<div class="lg-blist">${top}${folded}${rows}</div>`;
}

// A call's outputs with the size each is drawn at. A provider can return a
// thinking block with no text; its tokens are then inside the reported output
// total and nowhere else, so the bar shows the reported total minus the
// estimate of the visible outputs, and the readout says so.
function lgOutputs(call){
  const outs = call.outputs || [], total = (call.usage || {}).output_tokens;
  const hidden = o => o.type === "thinking" && !o.chars;
  const n = outs.filter(hidden).length;
  if (!n || total == null) return outs.map((o, i) => ({...o, index: i, shown: o.tokens != null ? o.tokens : o.tokens_est || 0}));
  const visible = outs.filter(o => !hidden(o)).reduce((s, o) => s + (o.tokens_est || 0), 0);
  const rest = Math.max(total - visible, 0);
  return outs.map((o, i) => hidden(o) ? {...o, index: i, shown: Math.round(rest / n), derived: true}
    : {...o, index: i, shown: o.tokens_est || 0});
}
const lgOutName = o => o.type === "tool_use" ? (o.name || "tool call") : LG_SHORT[o.type] || o.type;
const lgKindShort = c => c.kind === "loop" ? `loop ${c.iteration != null ? c.iteration : ""}` : c.kind === "final" ? "final answer" : c.kind;

function lgBlockTitle(b){
  const bits = [LG_LABEL[b.type] || b.type, b.ref ? lgClip(b.ref, 60) : "", `${lgTok(b.tokens)} tokens`, b.rule,
                b.state === "trimmed" ? "trimmed" : b.state === "stable" ? "re-sent unchanged" : b.state === "appended" ? "new in this call" : ""];
  return bits.filter(Boolean).join(" · ");
}

function lgCallRow(ctx, call, sel, axis, step){
  const side = !LG_LOOP.includes(call.kind);
  const on = sel.call && sel.call.call_index === call.call_index;
  const trims = {};
  for (const row of ((call.diff || {}).trimmed || [])) trims[row.index] = row;
  const d = () => (step.n++ * step.k).toFixed(2);
  const gut = `<button type="button" class="lg-gut" style="--d:${d()}" onclick="lgSelCall(${call.call_index})"
      title="${esc(LG_KIND[call.kind] || call.kind)}: ${esc(call.model || "")}">
    <span class="lg-gut-top"><span class="lg-gut-n">${String(call.call_index).padStart(2, "0")}</span>
      <span class="lg-gut-k">${esc(lgKindShort(call))}</span></span>
    <span class="lg-gut-t">${lgTok(call.input_total)} in · ${lgTok((call.usage || {}).output_tokens)} out</span></button>`;
  const blocks = (call.blocks || []).map((b, i) => {
    const cls = [b.state ? "is-" + b.state : "", b.in_cached_prefix ? "is-cached" : "", on && sel.bi === i ? "is-on" : ""].filter(Boolean).join(" ");
    const t0 = trims[i] ? `--t0:${trims[i].before_tokens || b.tokens};` : "";
    const saved = trims[i] ? `<b>${LG_SHORT[b.type]} −${lgTokShort(Math.max((trims[i].before_tokens || 0) - b.tokens, 0))}</b>` : `<b>${LG_SHORT[b.type] || b.type}</b>`;
    return `<button type="button" class="lg-blk ${cls}" style="--t:${b.tokens || 0};${t0}${lgHue(b.type)};--d:${d()}"
      title="${esc(lgBlockTitle(b))}" aria-label="${esc(lgBlockTitle(b))}" onclick="lgSelBlock(${call.call_index},${i})"><span class="lg-blk-l">${saved}${lgTokShort(b.tokens)}</span></button>`;
  }).join("");
  const outs = lgOutputs(call);
  const dOut = d();
  const segs = outs.filter(o => o.shown > 0).map(o =>
    `<button type="button" class="lg-out${on && sel.oi === o.index ? " is-on" : ""}" style="--t:${o.shown};${lgHue(o.type)};--d:${dOut}"
      title="${esc(`Output: ${lgOutName(o)}, about ${lgTok(o.shown)} tokens`)}" aria-label="${esc(`Output: ${lgOutName(o)}`)}"
      onclick="lgSelOut(${call.call_index},${o.index})"></button>`).join("");
  const labels = outs.map(o =>
    `<button type="button" class="lg-outl${on && sel.oi === o.index ? " is-on" : ""}" style="${lgHue(o.type)}"
      onclick="lgSelOut(${call.call_index},${o.index})">${esc(lgOutName(o))} ${o.derived ? "≈" : ""}${lgTok(o.shown)}</button>`).join("");
  const live = LGT.live === ctx.turn_id && call === ctx.calls[ctx.calls.length - 1];
  return `<div class="lg-row${side ? " is-side" : ""}${on ? " is-on" : ""}${live ? " is-live" : ""}" style="--max:${axis.max};--ticks:${axis.ticks}">
    ${gut}<div class="lg-track">${blocks}<span class="lg-arrow" style="--d:${dOut}" title="What the call returned">→</span>${segs}
      <div class="lg-outs" style="--d:${dOut}">${labels}<span class="lg-stop">${call.stop_reason ? "stop " + esc(call.stop_reason) : ""}</span></div></div>
    ${lgBlockList(call, on, sel, call === ctx.calls[0])}</div>`;
}

// The line between two loop calls: what the second call's prompt gained and lost.
function lgDiffRow(call, step){
  const df = call.diff;
  if (!df) return "";
  const chip = row => `<button type="button" class="lg-dchip" style="${lgHue(row.type)}" title="${esc(row.rule || "")}"
    onclick="lgSelBlock(${call.call_index},${row.index})">${LG_SHORT[row.type] || row.type} ${lgTok(row.tokens)}</button>`;
  const parts = [];
  if ((df.appended || []).length) parts.push(`<span class="lg-dword">+${lgTok(df.appended_tokens)} appended</span>${df.appended.map(chip).join("")}`);
  for (const row of (df.trimmed || [])) parts.push(
    `<span class="lg-dword s-trim">−${lgTok(Math.max((row.before_tokens || 0) - (row.tokens || 0), 0))} trimmed by ${esc(row.rule)}</span>`
    + chip(row) + `<span>${lgTok(row.before_chars)} to ${lgTok(row.after_chars)} characters</span>`);
  if ((df.dropped || []).length) parts.push(`<span class="lg-dword s-trim">−${lgTok(df.dropped_tokens)} dropped</span>`
    + df.dropped.map(row => `<span>${LG_SHORT[row.type] || row.type} ${lgTok(row.tokens)}</span>`).join(""));
  if (!parts.length) parts.push(`<span>nothing appended or trimmed</span>`);
  return `<div class="lg-diff" style="--d:${(step.n * step.k).toFixed(2)}"><div class="lg-diff-g">call ${df.from_call} to ${df.to_call}</div>
    <div class="lg-diff-b">${parts.join("")}<span>${lgTok(df.stable_tokens)} re-sent unchanged</span>
      <span class="lg-faint" title="Each call's blocks are scaled to that call's own total, so a block sent again can count a few tokens more or less than before.">${lgTok(df.after_total)} tokens in this call, ${lgTok(df.before_total)} in the call before</span></div></div>`;
}

function lgLegend(calls){
  const blocks = calls.flatMap(c => c.blocks || []);
  const used = LG_TYPES.filter(t => blocks.some(b => b.type === t));
  const sw = (cls, text) => `<span class="lg-chip"><i class="lg-sw ${cls}" style="--c:var(--text-muted)"></i>${text}</span>`;
  const states = [];
  if (blocks.some(b => b.state === "stable")) states.push(sw("", "new in this call"), sw("is-stable", "re-sent unchanged"));
  if (blocks.some(b => b.state === "trimmed")) states.push(sw("is-trimmed", "trimmed"));
  if (blocks.some(b => b.in_cached_prefix)) states.push(sw("is-cached", "read from the cache"));
  return `<div class="lg-legend">${used.map(t => lgChip(t)).join("")}${states.join("")}</div>`;
}

function lgContextTab(ctx, r){
  const calls = ctx.calls || [];
  if (!calls.length) return uiNotice("note",
    "This turn has no recorded model calls. Calls are recorded since dashboard v2, and only while ESTATE_CONTEXT_MANIFEST is on. The Timeline tab still shows what the turn did.");
  const sel = lgSelected(ctx, r);
  const outTok = c => lgOutputs(c).reduce((n, o) => n + (o.shown || 0), 0);
  const axis = lgAxis(Math.max(...calls.map(c => (c.input_total || 0) + outTok(c))), 1.3);
  const steps = calls.reduce((n, c) => n + (c.blocks || []).length + 2, 0);
  const step = {n: 0, k: Math.min(1, 58 / Math.max(steps, 1))};
  const replay = LGT.replay;
  LGT.replay = false;
  if (replay){
    clearTimeout(LGT.timer);
    LGT.timer = setTimeout(() => document.querySelectorAll(".lg-replay").forEach(el => el.classList.remove("lg-replay")),
                           steps * step.k * 45 + 900);
  }
  const rows = calls.map(c => lgDiffRow(c, step) + lgCallRow(ctx, c, sel, axis, step)).join("");
  if (sel.call) setTimeout(() => { const el = document.querySelector(".lg-row.is-on"); if (el) el.scrollIntoView({block: "nearest"}); }, 0);
  const keys = `<div class="lg-keys"><span><span class="lg-key">↑</span> <span class="lg-key">↓</span> calls</span>
    <span><span class="lg-key">←</span> <span class="lg-key">→</span> blocks</span><span><span class="lg-key">Esc</span> close</span>
    ${uiButton(LGT.list === false ? "Show block lists" : "Hide block lists", {level: "tertiary", size: "sm", onclick: "lgToggleList()",
      title: "The rows under each bar: type, rule, tokens and cache state of every block"})}
    ${uiButton("Replay", {level: "tertiary", size: "sm", onclick: "lgReplay()", title: "Play the turn again, call by call (R)"})}</div>`;
  return `<div class="lg-tabrow">${lgLegend(calls)}${keys}</div>
    <div class="lg-ledger${replay ? " lg-replay" : ""}">
      <div class="lg-axis" style="--ticks:${axis.ticks}"><span class="lg-cap">Call · tokens</span><div class="lg-ticks">${lgTicks(axis)}</div></div>
      ${rows}</div>
    <p class="lg-lede">Each bar is the prompt one call sent, to scale. A block's width is its share of the call's input tokens: a count estimated at ${ctx.chars_per_token || 4} characters per token, then scaled so the blocks add up to the total the provider reported. Select a block to read it and the rule that put it there.</p>
    ${lgReadout(ctx, sel)}`;
}

// ---- readout --------------------------------------------------------------------
function lgBlob(id){
  if (!id) return null;
  const hit = LGT.blobs[id];
  if (hit) return hit.done ? hit : null;
  LGT.blobs[id] = {done: false};
  fetch("/api/blob?id=" + encodeURIComponent(id), {headers: BG}).then(res => res.json()).then(data => {
    LGT.blobs[id] = {done: true, ...data};
    document.querySelectorAll(`[data-blob="${id}"]`).forEach(el => { el.textContent = lgBlobText(LGT.blobs[id]); });
  }).catch(() => { delete LGT.blobs[id]; });
  return null;
}
const lgBlobText = b => !b ? "Loading the content." : b.found ? b.text
  : "The content of this block is no longer stored. Stored content is deleted after ESTATE_BLOB_RETENTION_DAYS days without use.";
const lgPre = (id, type) => `<pre class="lg-pre" style="${lgHue(type)}" data-blob="${esc(id)}">${esc(lgBlobText(lgBlob(id)))}</pre>`;

// The plain sentence for a block: the rule's sentence, then this block's numbers.
function lgWhy(b){
  const rule = LG_RULES[b.rule] || LG_RULES.unattributed, d = b.rule_detail || {};
  let more = "";
  if (b.rule === "skill.match") more = ` It shares ${lgPlural(d.score, "word")} with the message (${(d.terms || []).join(", ")}); the threshold is ${d.threshold}. It ranked ${d.rank} among the skills that matched.`;
  else if (b.rule === "gate.retrieve") more = ` It ranked ${d.rank} for the search “${d.query || ""}”.`;
  else if (b.rule === "history.window") more = ` It is message ${d.position} of the last ${d.window}.`;
  else if (b.rule === "loop.tool_result") more = ` The tool was ${d.tool || "not named"}, asked for in loop call ${d.iteration}.`;
  else if (b.rule === "loop.assistant") more = ` It came from loop call ${d.iteration}.`;
  else if (b.rule === "tools.registered") more = ` ${lgPlural(d.count, "tool")} are registered.`;
  else if (b.rule && b.rule.startsWith("trim.")) more = ` It was ${lgTok(d.before_chars)} characters and is now ${lgTok(d.after_chars)}.`;
  return rule.why + more;
}
function lgDetailRows(b){
  const d = b.rule_detail || {};
  return Object.keys(d).filter(k => k !== "original_block_id" && d[k] != null && d[k] !== "").map(k => {
    const v = d[k];
    return [LG_DETAIL[k] || k, esc(Array.isArray(v) ? v.join(", ") : typeof v === "number" ? lgTok(v) : String(v))];
  });
}

function lgReadoutBlock(ctx, call, bi){
  const b = call.blocks[bi], rule = LG_RULES[b.rule] || LG_RULES.unattributed, d = b.rule_detail || {};
  const cacheOn = ((call.usage || {}).cache_read_input_tokens || 0) + ((call.usage || {}).cache_creation_input_tokens || 0) > 0;
  const state = b.state === "stable" ? "re-sent unchanged from the call before" : b.state === "appended" ? "new in this call"
    : b.state === "trimmed" ? "trimmed since the call before" : "sent for the first time in this turn";
  const where = b.slot === "tools" ? "the tools parameter" : b.slot === "system" ? "the system prompt"
    : `message ${b.msg != null ? b.msg + 1 : ""} (${b.role || "no role"})`;
  const rows = [
    ["Rule", `<code>${esc(b.rule || "unattributed")}</code>`],
    ["Inserted by", esc(rule.by)],
    ["Tokens", `${lgTok(b.tokens)} <span class="lg-faint">scaled from an estimate of ${lgTok(b.tokens_est)} (${lgTok(b.chars)} characters)</span>`],
    ["Share of this call", lgPct((b.tokens || 0) / Math.max(call.input_total || 1, 1))],
    ["Sits in", esc(where)],
    ["Since the last call", esc(state)],
    ["Cached prefix", b.in_cached_prefix ? "yes, the provider read it from its cache" : cacheOn ? "no" : "no. Alfred does not turn prompt caching on, so no call has a cached prefix."],
    b.source ? ["Source", `<span title="${esc(b.source)}">${esc(lgClip(b.source, 90))}</span>`] : null,
    ...lgDetailRows(b)];
  const origId = d.original_block_id;
  const showing = LGT.orig && origId ? origId : b.block_id;
  const toggle = origId ? uiButton(LGT.orig ? "Show what the model was sent" : "Show it before the trim",
    {level: "tertiary", size: "sm", onclick: `lgShowOrig(${LGT.orig ? "false" : "true"})`}) : "";
  return {type: b.type, title: LG_LABEL[b.type] || b.type, ref: b.ref || "",
    left: `<p class="lg-why">${esc(lgWhy(b))}</p>${lgKV(rows)}`,
    right: `<div class="lg-abl-row"><span class="lg-cap">${LGT.orig && origId ? "Content before the trim" : "Content, as the model was sent it"}</span>${toggle}</div>
      ${lgPre(showing, b.type)}${lgAblation(ctx, call, bi)}`};
}

function lgReadoutOut(call, oi){
  const o = lgOutputs(call)[oi];
  const rows = [
    ["Kind", esc(LG_LABEL[o.type] || o.type)],
    o.name ? ["Tool", `<code>${esc(o.name)}</code>`] : null,
    ["Tokens", o.derived
      ? `about ${lgTok(o.shown)} <span class="lg-faint">The provider returned this thinking block without its text. This number is the ${lgTok((call.usage || {}).output_tokens)} output tokens it reported minus the estimate of the visible output.</span>`
      : `about ${lgTok(o.shown)} <span class="lg-faint">estimated from ${lgTok(o.chars)} characters</span>`],
    ["Call output in total", `${lgTok((call.usage || {}).output_tokens)} tokens, reported by the provider`],
    ["Stop reason", esc(call.stop_reason || "not recorded")]];
  const why = o.type === "tool_use" ? "The model asked for this tool. The loop ran it and appended the result to the next call."
    : o.type === "thinking" ? "The model thought before it answered. Thinking is billed as output."
    : "The model wrote this text. A call that asks for no tool ends the loop, and its text is the answer.";
  return {type: o.type, title: "Output: " + lgOutName(o), ref: "",
    left: `<p class="lg-why">${why}</p>${lgKV(rows)}`,
    right: o.chars ? `<span class="lg-cap">Content, as the model returned it</span>${lgPre(o.block_id, o.type)}` : `<p class="lg-lede">This output has no stored text.</p>`};
}

function lgReadoutCall(ctx, call){
  const u = call.usage || {}, p = call.params || {};
  const byType = {};
  for (const b of (call.blocks || [])) byType[b.type] = (byType[b.type] || 0) + (b.tokens || 0);
  const types = LG_TYPES.filter(t => byType[t]);
  const axis = {max: Math.max(call.input_total || 1, 1), ticks: 4};
  const rows = [
    ["Kind", esc(LG_KIND[call.kind] || call.kind) + (call.iteration != null ? `, loop call ${call.iteration}` : "")],
    ["Model", `<code>${esc(call.model || "")}</code> via ${esc(call.provider || "")}`],
    ["Parameters", esc(Object.entries(p).map(([k, v]) => `${k} ${v === null ? "not set" : v}`).join(", "))],
    ["Stop reason", esc(call.stop_reason || "not recorded")],
    ["Input tokens", `${lgTok(call.input_total)} <span class="lg-faint">reported by the provider</span>`],
    ["Output tokens", lgTok(u.output_tokens)],
    ["Cache", `${lgTok(u.cache_read_input_tokens || 0)} read, ${lgTok(u.cache_creation_input_tokens || 0)} written`],
    ["Cost", `${lgUsd(call.usd)} <span class="lg-faint">${lgUsd(call.usd_in)} in, ${lgUsd(call.usd_out)} out</span>`],
    ["Estimate before scaling", `${lgTok(call.tokens_est_total)} tokens, ${call.residual > 0 ? "+" : ""}${lgTok(call.residual)} against the reported total (scale ${Number(call.scale || 1).toFixed(3)})`],
    LG_LOOP.includes(call.kind) && call.stable_prefix_tokens != null
      ? ["Stable prefix", `${lgTok(call.stable_prefix_tokens)} tokens in ${lgPlural(call.stable_prefix_blocks, "block")} were sent unchanged by the call before. Prompt caching would bill them at the cache rate.`] : null];
  const bars = types.map(t => `<div class="lg-hrow" style="--max:${axis.max};--ticks:${axis.ticks}">${lgChip(t)}
    <div class="lg-htrack"><i class="lg-hbar" style="--t:${byType[t]};${lgHue(t)}"></i></div>
    <span class="lg-num lg-mono">${lgTok(byType[t])}</span><span class="lg-num lg-mono">${lgUsd(byType[t] / 1e6 * (call.price_in || 0))}</span>
    <span class="lg-num lg-mono">${lgPct(byType[t] / axis.max)}</span></div>`).join("");
  return {type: "system_other", title: `Call ${call.call_index}: ${LG_KIND[call.kind] || call.kind}`, ref: "",
    left: lgKV(rows),
    right: `<div class="lg-hrow is-head"><span class="lg-cap">Input by block type</span><span class="lg-cap">0 to ${lgTok(axis.max)} tokens</span>
      <span class="lg-cap lg-num">Tokens</span><span class="lg-cap lg-num">Cost</span><span class="lg-cap lg-num">Share</span></div>${bars}`};
}

function lgReadout(ctx, sel){
  if (!sel.call) return "";
  const call = sel.call;
  const ro = sel.bi >= 0 ? lgReadoutBlock(ctx, call, sel.bi) : sel.oi >= 0 ? lgReadoutOut(call, sel.oi) : lgReadoutCall(ctx, call);
  const back = sel.bi >= 0 || sel.oi >= 0
    ? uiButton(`Call ${call.call_index}`, {level: "tertiary", size: "sm", onclick: `lgSelCall(${call.call_index})`, title: "Show the whole call"}) : "";
  return `<section class="lg-readout" style="${lgHue(ro.type)}" aria-label="Readout">
    <div class="lg-ro-head"><i class="lg-sw" style="${lgHue(ro.type)}"></i><span class="lg-ro-title">${esc(ro.title)}</span>
      <span class="lg-ro-ref">${esc(lgClip(ro.ref, 140))}</span>
      <span class="lg-ro-x"><span class="lg-cap">call ${call.call_index} of ${ctx.calls.length}</span>${back}${
        uiButton("Close", {level: "tertiary", size: "sm", onclick: `lgGo(lgTurnHref(lgRoute().id))`, title: "Close the readout (Esc)"})}</span></div>
    <div class="lg-ro-grid"><div>${ro.left}</div><div>${ro.right}</div></div></section>`;
}
