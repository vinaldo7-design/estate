// estate dashboard v2: ablation, inside the context ledger's readout. It reruns
// one recorded call with one block removed and shows how the output changed.
// The first press only asks the server for the cost (no model call); the rerun
// needs a second press. This is the only v2 feature that spends tokens.
// Data: POST /api/ablation.

const LGA = {};   // "<turn>:<call>:<block index>" -> {busy, est, res, error}

async function lgAblate(turnId, callIndex, index, confirm){
  const key = `${turnId}:${callIndex}:${index}`, a = LGA[key] || (LGA[key] = {});
  a.busy = true; a.error = null;
  lgRedraw();
  try {
    const out = await postJSON("/api/ablation", {turn_id: turnId, call_index: callIndex, block: index, confirm: !!confirm});
    if (out.error) a.error = out.error;
    else if (out.ran){ a.res = out; lgStale("cost"); }
    else a.est = out;
  } catch (e) { a.error = "The dashboard server did not answer."; }
  a.busy = false;
  lgRedraw();
}
function lgAblReset(turnId, callIndex, index){ delete LGA[`${turnId}:${callIndex}:${index}`]; lgRedraw(); }

function lgAblResult(res){
  const diff = (res.diff || []).map(p => p.op === "delete" ? `<del>${esc(p.text)}</del>`
    : p.op === "insert" ? `<ins>${esc(p.text)}</ins>` : esc(p.text)).join("");
  const verdict = res.same ? lgState("ok", "output unchanged", "The rerun returned the same text and tool calls.")
    : lgState("warn", "output changed", "The rerun returned different text or tool calls.");
  const stops = res.stop_reason === res.original_stop_reason ? `stop ${esc(res.stop_reason || "not recorded")}`
    : `stop ${esc(res.original_stop_reason || "not recorded")} became ${esc(res.stop_reason || "not recorded")}`;
  return `<div class="lg-abl-row">${verdict}<span class="lg-mono">${stops}</span>
      <span class="lg-mono lg-dim">spent ${lgTok((res.usage || {}).input_tokens)} in, ${lgTok((res.usage || {}).output_tokens)} out, ${lgUsd(res.usd)}</span></div>
    <span class="lg-dim">This is the output without the block. Struck text was only in the recorded output. Underlined text is only in the rerun.</span>
    <div class="lg-difftext">${diff || "The rerun returned no text and no tool call."}</div>
    ${res.tool_calls ? `<span class="lg-dim">The rerun asked for ${lgPlural(res.tool_calls, "tool call")}. No tool was run.</span>` : ""}`;
}

function lgAblation(ctx, call, bi){
  const key = `${ctx.turn_id}:${call.call_index}:${bi}`, a = LGA[key] || {};
  const args = `'${esc(ctx.turn_id)}',${call.call_index},${bi}`;
  const past = (ctx.ablations || []).filter(x => x.call_index === call.call_index && x.block === bi && x.ran).pop();
  const res = a.res || past;
  let body;
  if (a.busy) body = `<span class="lg-dim">${a.est ? "Rerunning the call without this block." : "Working out what the rerun would cost."}</span>`;
  else if (a.error) body = uiNotice("failed", esc(a.error), uiButton("Dismiss", {level: "tertiary", size: "sm", onclick: `lgAblReset(${args})`}));
  else if (a.est && !a.est.removable) body = uiNotice("note", esc(a.est.reason || "This block cannot be removed."),
    uiButton("Dismiss", {level: "tertiary", size: "sm", onclick: `lgAblReset(${args})`}));
  else if (a.est && !a.res){
    const e = a.est.estimate || {}, pair = (a.est.removed || []).length > 1;
    body = `<span>The rerun would send ${lgTok(e.input_tokens)} input tokens (${lgTok(e.removed_tokens)} fewer) to <code>${esc(a.est.model || "")}</code> and cost about <b class="lg-mono">${lgUsd(e.usd)}</b>, allowing ${lgTok(e.output_tokens)} output tokens.${
      pair ? ` A tool call and its result leave together, so ${a.est.removed.length} blocks are removed.` : ""}</span>
      <div class="lg-abl-row">${uiButton(`Run it for about ${lgUsd(e.usd)}`, {level: "primary", size: "sm", onclick: `lgAblate(${args},true)`})}${
        uiButton("Cancel", {level: "tertiary", size: "sm", onclick: `lgAblReset(${args})`})}</div>`;
  } else if (res) body = lgAblResult(res) + `<div class="lg-abl-row">${
    uiButton("Estimate another run", {level: "tertiary", size: "sm", onclick: `lgAblReset(${args});lgAblate(${args},false)`})}</div>`;
  else body = `<div class="lg-abl-row">${uiButton("Ablate this block", {level: "secondary", size: "sm", onclick: `lgAblate(${args},false)`,
      title: "Shows the cost first. Nothing is sent to the model until you press again."})}
    <span class="lg-dim">Reruns call ${call.call_index} once without this block and compares the output. You see the cost before anything runs.</span></div>`;
  return `<div class="lg-abl"><span class="lg-cap">Ablation</span>${body}</div>`;
}
