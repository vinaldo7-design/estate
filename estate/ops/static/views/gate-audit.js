// estate dashboard v2: the gate audit. The Gate tab of a turn shows the
// retrieval gate's yes or no, the reason the gate call returned, and what
// memory search found: injected on a yes, and on a no the shadow search, which
// is logged and never put in the prompt. #gate lists every turn.
// Data: the turn's gate, gate_retrieved and gate_shadow events, /api/gate-audit.

function lgGateMem(ctx, g, shadow){
  const blocks = (ctx.calls || []).flatMap(c => (c.blocks || []).map(b => ({c, b})));
  const row = (type, text) => {
    const at = shadow ? null : blocks.find(x => x.b.type === type && x.b.ref === text);
    const tail = shadow ? lgState("blocked", "never injected") : at
      ? `<a class="lg-link" href="${lgTurnHref(ctx.turn_id, at.c.call_index, at.b.block_id)}">Its block in the prompt</a>` : "";
    return `<div class="lg-mem${shadow ? " is-shadow" : ""}" style="${lgHue(type)}">${lgChip(type)}<span>${esc(text)}</span>${tail}</div>`;
  };
  return (g.facts || []).map(t => row("fact", t)).join("") + (g.episodes || []).map(t => row("episode", t)).join("");
}

function lgGateTab(ctx){
  const g = ctx.gate;
  if (!g || !g.decision) return uiNotice("note",
    "The retrieval gate did not run for this turn. A turn that triage answers with a quick reply skips the gate.");
  const yes = !!g.retrieve, found = (g.facts || []).length + (g.episodes || []).length;
  const verdict = `<div class="lg-verdict"><span class="lg-verdict-word">${yes ? "Yes" : "No"}</span>
    <div>${yes ? lgState("ok", "memory was searched and injected") : lgState("blocked", "memory was not injected")}
      <p class="lg-lede">${yes ? "The gate said this message needs memory. The search ran and its results went into the system prompt."
        : "The gate said this message does not need memory. Nothing from memory went into the prompt."}</p></div></div>`;
  const kv = lgKV([
    ["Decided by", g.by === "rule" ? "a rule, with no model call" : g.by === "cache" ? "the cache: the same message within the hour" : "the gate's model call"],
    ["The gate's reason", `${esc(g.reason || "not recorded")} <span class="lg-faint">The gate call returned this text with its yes or no. Nothing asked the model to explain itself afterwards.</span>`],
    g.window ? ["Date window", `<span class="lg-mono">${esc(g.window[0])} to ${esc(g.window[1])}</span> <span class="lg-faint">episodes outside it were not searched</span>`] : null,
    ["Search query", `<span class="lg-mono">${esc(g.query || "")}</span>${g.query_from === "message" ? ` <span class="lg-faint">the message itself, because a gate that says no writes no query</span>` : ""}`],
    ["Results asked for", `the best ${lgTok(g.top_k)}`],
    g.slot_gate ? ["Slot gate", esc(g.slot_gate)] : null]);
  let body;
  if (yes) body = lgSec("Injected into the prompt", `${lgPlural((g.facts || []).length, "fact")}, ${lgPlural((g.episodes || []).length, "episode")}`)
    + (found ? lgGateMem(ctx, g, false) : uiNotice("warn", "The gate said yes and the search found nothing, so the prompt gained no memory."));
  else if (g.shadow_ran) body = lgSec("What retrieval would have returned", "shadow search: logged, never injected")
    + (found ? lgGateMem(ctx, g, true) : uiNotice("ok", "The shadow search found nothing, so the gate's no cost this turn nothing."))
    + `<p class="lg-lede">The shadow is the same local search the gate runs on a yes. It makes no model call, and its results are only logged.</p>`;
  else body = uiNotice("note", esc(g.shadow_skipped || "This turn has no recorded shadow search. The shadow is recorded since dashboard v2."));
  return verdict + kv + body;
}

VIEWS.gate = lgView(() => {
  const win = lgWindow((location.hash.split("/")[1] || ""));
  const data = lgFetch("gate:" + win, "/api/gate-audit?window=" + win, 5000);
  if (!data) return `<div class="lg">${lgLoading("the gate audit")}</div>`;
  if (data.error) return `<div class="lg">${lgFailed(data)}</div>`;
  const s = data.summary || {}, turns = data.turns || [];
  const band = uiStatBand([
    {label: "Turns", value: lgTok(s.turns), sub: `${lgTok(s.gated)} ran the gate`},
    {label: "Gate said yes", value: lgTok(s.yes), sub: s.gated ? lgPct(s.yes / s.gated, 0) + " of gated turns" : ""},
    {label: "Gate said no", value: lgTok(s.no), sub: `${lgTok(s.no_with_shadow)} with a shadow search`},
    {label: "No, and memory had a match", value: lgTok(s.no_with_hits), sub: "the turns to check first", tone: s.no_with_hits ? "warn" : "ok"},
    {label: "Yes, and nothing found", value: lgTok(s.yes_empty), sub: "a gate call that bought nothing", tone: s.yes_empty ? "warn" : "ok"},
    {label: "Decided without a model call", value: lgTok((s.by_rule || 0) + (s.by_cache || 0)),
     sub: `${lgTok(s.by_rule || 0)} by rule, ${lgTok(s.by_cache || 0)} from the cache`}]);
  // Decision 0019: the gate against its labelled set
  const acc = data.accuracy || {}, ra = acc.rule || {}, ma = acc.model;
  const accuracy = lgKV([
    ["Rule path", `${lgTok(ra.right)} of ${lgTok(ra.ruled)} right, on ${lgTok(ra.cases)} labelled messages${
      (ra.wrong || []).length ? ` <span class="lg-faint">wrong: ${esc(ra.wrong.join("; "))}</span>` : ""}`],
    ["Model path", ma ? `${lgPct(ma.accuracy, 0)} (${lgTok(ma.right)} of ${lgTok(ma.cases)}), ${lgTok(ma.missed)} missed, ${esc(ma.model || "")}, ${esc(ma.ran_at || "")}`
      : `<span class="lg-faint">not measured yet: the judge eval for the gate saves it here</span>`]]);
  const rows = turns.map(t => {
    const g = t.gate || {}, n = (g.facts || []).length + (g.episodes || []).length;
    const tag = !g.decision ? lgState("blocked", "no gate") : g.retrieve ? lgState("ok", "yes")
      : n ? lgState("warn", "no, shadow matched") : lgState("blocked", "no");
    const what = !g.decision ? "" : g.retrieve ? `injected ${n}` : g.shadow_ran ? `shadow found ${n}` : "no shadow";
    return `<a class="lg-grow lg-grow-g" href="${lgTurnHref(t.turn_id, null, null, "gate")}">
      <span class="lg-cap">${lgWhen(t.ts)}</span><span class="lg-tmsg">${esc(t.user_message || "")}</span>${tag}
      <span class="lg-dim">${esc(lgClip(g.reason || "", 90))}</span><span class="lg-num lg-mono">${what}</span></a>`;
  }).join("");
  return `<div class="lg">${band}${lgSec("Accuracy", "on the labelled set")}${accuracy}${lgWindowTabs("gate", win)}
    <p class="lg-lede">Before each turn a small model call decides whether the message needs memory. On a no, Alfred still runs the local search and logs the result here without putting it in the prompt, so you can see what the gate left out.</p>
    <div><div class="lg-grow lg-grow-g is-head"><span class="lg-cap">When</span><span class="lg-cap">Message</span><span class="lg-cap">Gate</span>
      <span class="lg-cap">The gate's reason</span><span class="lg-cap lg-num">Memory</span></div>${rows}</div>
    ${turns.length ? "" : uiNotice("note", "No turn is recorded in this window.")}</div>`;
});
