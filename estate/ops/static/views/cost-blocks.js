// estate dashboard v2: cost by block (#cost). Across every recorded call it
// shows which block types the input tokens went to, what that cost, and how
// much of each loop prompt was re-sent unchanged. Data: /api/cost-blocks,
// summed from the context manifests.

VIEWS.cost = lgView(() => {
  const win = lgWindow((location.hash.split("/")[1] || ""));
  const data = lgFetch("cost:" + win, "/api/cost-blocks?window=" + win, 5000);
  if (!data) return `<div class="lg">${lgLoading("the cost figures")}</div>`;
  if (data.error) return `<div class="lg">${lgFailed(data)}</div>`;
  const t = data.total || {}, loop = data.loop || {}, byType = data.by_type || [];
  if (!t.calls) return `<div class="lg">${lgWindowTabs("cost", win)}${uiNotice("note", "No model call is recorded in this window.")}</div>`;
  const band = uiStatBand([
    {label: "Input tokens", value: lgTok(t.input_tokens), sub: `${lgTok(t.calls)} calls in ${lgPlural(t.turns, "turn")}`},
    {label: "Input cost", value: lgUsd(t.usd_in), sub: `${lgUsd(t.usd_out)} more for output`},
    {label: "Stable prefix", value: lgPct(loop.stable_prefix_share), sub: "of loop input was re-sent unchanged"},
    {label: "Cache hit rate", value: lgPct(loop.cache_hit_rate, 0), sub: loop.caching_on ? "of loop input read from the cache" : "prompt caching is off"},
    {label: "Estimate error", value: data.residual_median == null ? "—" : lgPct(data.residual_median), sub: "median, before scaling"}]);
  const stack = `<div class="lg-stack" role="img" aria-label="Input tokens by block type">${byType.map(r =>
    `<i style="--t:${r.tokens};${lgHue(r.type)}" title="${esc(LG_LABEL[r.type] || r.type)}: ${lgPct(r.share)}"></i>`).join("")}</div>`;
  const top = Math.max(...byType.map(r => r.share || 0), 0.01);
  const axisMax = Math.min(1, Math.ceil(top * 10) / 10), ticks = Math.round(axisMax * 10);
  const tickRow = `<div class="lg-ticks">${Array.from({length: ticks + 1}, (_, i) =>
    `<span class="lg-tick${i === ticks ? " is-end" : ""}" style="--x:${(i / ticks * 100).toFixed(2)}">${Math.round(i * axisMax / ticks * 100)}%</span>`).join("")}</div>`;
  const bars = byType.map(r => `<div class="lg-hrow" style="--max:${axisMax};--ticks:${ticks}">${lgChip(r.type)}
    <div class="lg-htrack"><i class="lg-hbar" style="--t:${r.share};${lgHue(r.type)}"></i></div>
    <span class="lg-num lg-mono">${lgTok(r.tokens)}</span><span class="lg-num lg-mono">${lgUsd(r.usd)}</span>
    <span class="lg-num lg-mono">${lgPct(r.share)}</span></div>`).join("");
  const series = data.series || [];
  const peak = lgAxis(Math.max(...series.map(s => s.tokens || 0), 1));
  const yt = Array.from({length: peak.ticks + 1}, (_, i) =>
    `<span class="lg-ytick" style="--y:${(i / peak.ticks * 100).toFixed(2)}">${lgTokShort(i * peak.step)}</span>`).join("");
  const cols = series.map(s => `<a class="lg-col" href="${lgTurnHref(s.turn_id)}" style="--max:${peak.max}"
    title="${esc(lgWhen(s.ts))}: ${lgTok(s.tokens)} input tokens" aria-label="Turn ${esc(s.turn_id)}, ${lgTok(s.tokens)} input tokens">${
    LG_TYPES.filter(k => (s.by_type || {})[k]).map(k => `<i style="--t:${s.by_type[k]};${lgHue(k)}"></i>`).join("")}</a>`).join("");
  const chart = `<div class="lg-series"><div class="lg-yaxis">${yt}</div>
    <div class="lg-plot" style="--ticks:${peak.ticks}">${cols}</div>
    <span class="lg-cap lg-xcap">Input tokens per turn, all its calls, oldest turn on the left. ${lgPlural(series.length, "turn")}.</span></div>`;
  const ruleTable = uiTable(
    ["Rule", "Block types", "Blocks", "Tokens", "Cost", "Share"],
    (data.by_rule || []).map(r => [`<code title="${esc((LG_RULES[r.rule] || {}).why || "")}">${esc(r.rule)}</code>`, (r.types || [r.type]).map(k => lgChip(k)).join(" "),
      ...[lgTok(r.blocks), lgTok(r.tokens), lgUsd(r.usd), lgPct(r.share)].map(lgNumCell)]));
  const kindTable = uiTable(
    ["Call kind", "Calls", "Input tokens", "Output tokens", "Input cost", "Share"],
    (data.by_kind || []).map(r => [esc(LG_KIND[r.kind] || r.kind), ...[lgTok(r.calls), lgTok(r.tokens), lgTok(r.output_tokens), lgUsd(r.usd), lgPct(r.share)].map(lgNumCell)]));
  // decision 0018: each capped block's cap against what it asked for, a turn at a time
  const capTable = uiTable(
    ["Block", "Cap", "Largest", "Average", "Largest of cap", "Turns", "Turns cut"],
    (data.budgets || []).map(r => [esc(r.name), ...[lgTok(r.cap), lgTok(r.largest), lgTok(r.average),
      lgPct(r.cap ? r.largest / r.cap : 0), lgTok(r.turns), lgTok(r.turns_cut)].map(lgNumCell)]));
  return `<div class="lg">${band}${lgWindowTabs("cost", win)}
    ${lgSec("Where the input tokens went", "share of all input tokens, by block type")}${stack}
    <div><div class="lg-hrow is-head"><span class="lg-cap">Block type</span>${tickRow}
      <span class="lg-cap lg-num">Tokens</span><span class="lg-cap lg-num">Cost</span><span class="lg-cap lg-num">Share</span></div>${bars}</div>
    <p class="lg-lede">Each block's tokens are an estimate scaled to the input total the provider reported for its call, and its cost is those tokens at the call's input price. Before scaling, the estimate was off by ${data.residual_median == null ? "an unknown amount" : lgPct(data.residual_median)} at the median over ${lgPlural(data.residual_calls, "call")}.</p>
    ${lgSec("The stable prefix", "what prompt caching would save")}
    <p class="lg-lede">${lgTok(loop.stable_prefix_tokens)} of the ${lgTok(loop.input_tokens)} input tokens the loop sent (${lgPct(loop.stable_prefix_share)}) were blocks the call before had already sent unchanged, worth ${lgUsd(loop.stable_prefix_usd)} at the full input price. ${loop.caching_on
      ? `The provider read ${lgTok(loop.cache_read_tokens)} tokens from its cache.`
      : "Alfred does not turn prompt caching on, so the provider read 0 tokens from a cache and the cache hit rate is 0%."}</p>
    ${lgSec("Turn by turn", "input tokens of each turn, by block type")}${series.length ? chart : uiNotice("note", "No turn is recorded in this window.")}
    <div class="lg-legend">${LG_TYPES.filter(k => byType.some(r => r.type === k)).map(k => lgChip(k)).join("")}</div>
    ${lgSec("By rule", "the code path that inserted the blocks")}<div class="lg-tbl-rule">${ruleTable}</div>
    ${lgSec("By call kind", "the loop and the calls beside it")}<div class="lg-tbl-kind">${kindTable}</div>
    ${lgSec("Block caps", "each capped block's cap in tokens against what it asked for")}${(data.budgets || []).length
      ? `${capTable}<p class="lg-lede">A block over its cap is cut at the cap, and a marker in the prompt says how much was cut.</p>`
      : uiNotice("note", "No turn in this window recorded its block caps.")}</div>`;
});
