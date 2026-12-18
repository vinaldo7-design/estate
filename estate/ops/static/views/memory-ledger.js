// estate dashboard v2: the memory ledger (#ledger). It shows how chat becomes
// stored memory: how many exchanges wait for the next consolidation, and for
// each consolidation the turns it read, every fact the summariser proposed,
// the filter that dropped a fact or the note that it passed, the facts kept
// and the episode written. Data: /api/memory-ledger, built from the
// consolidation events and the chat log.

const LGM = {open: {}};
function lgFactToggle(key){ LGM.open[key] = !LGM.open[key]; lgRedraw(); }

function lgSource(s, hot, words){
  const cls = hot ? " is-hot" : "";
  return `<div class="lg-src${cls}">
    <span class="lg-cap">${s.turn_id ? lgTurnLink(s.turn_id) : "turn not recorded"} ${esc(s.at || "")}</span>
    <q><b>You:</b> ${esc(lgClip(s.user, 260))}</q><q><b>Alfred:</b> ${esc(lgClip(s.assistant, 260))}</q>
    ${words && words.length ? `<span class="lg-cap">shares: ${esc(words.join(", "))}</span>` : ""}</div>`;
}

// One chip per filter, in the order the filters run: passed, dropped, not
// reached (an earlier filter dropped the fact) or did not run on this batch.
const LG_NOT_RUN = {about_report: "This filter runs only on a turn that saved a report.",
                    report_cap: "This cap applies only on a turn that saved a report.",
                    restates: "This filter runs only when the turn read memory.",
                    slot_gate: "The slot gate is off unless ESTATE_SLOT_GATE is set, so it scored nothing."};
function lgFilterChain(c, f){
  const ran = c.filters_run;
  if (!Array.isArray(ran)) return "";
  let dead = false;
  return `<span class="lg-chain">${(LGM.filters || []).map(x => {
    const n = x.filter;
    let s = "ok", w = "passed", tip = "The filter ran and kept this fact.";
    if (dead){ s = "off"; w = "not reached"; tip = "An earlier filter had already dropped this fact."; }
    else if (f.filter === n){ s = "bad"; w = "dropped"; tip = x.reason; dead = true; }
    else if (!ran.includes(n)){ s = "off"; w = "did not run"; tip = LG_NOT_RUN[n] || "This filter did not run on this batch."; }
    else if (n === "slot_gate" && f.slot_score != null) w = `passed, score ${Number(f.slot_score).toFixed(2)}`;
    return `<span class="lg-flt s-${s}" title="${esc(tip)}">${esc(n)} <b>${w}</b></span>`;
  }).join("")}</span>`;
}

function lgFact(c, f, i, key){
  // Decision 0021: a fact held for the owner (quarantine or contradiction)
  if (f.verdict === "waiting") return `<div class="lg-fact">${lgState("warn", "waiting", "Held in pending_facts until you confirm it on the Memory page.")}
    <span>${esc(f.subject)}: ${esc(f.content)}</span><span class="lg-faint">${f.write === "contradiction"
      ? `would replace confirmed fact ${esc(f.replaced)}` : "only third-party text says it"}</span></div>`;
  const kept = f.verdict === "kept", open = kept && LGM.open[key];
  const stored = kept && f.fact_id != null && !(c.still_stored || []).includes(f.fact_id);
  const tag = kept ? lgState("ok", "kept", "Written to the semantic store.") : lgState("bad", "dropped", "Not stored.");
  // Decision 0020: the write decision, once the fact passed every filter
  const write = f.write === "skip" ? ` · skipped: fact ${f.fact_id} already says this`
    : f.write === "update" ? ` · stored as fact ${f.fact_id}, replacing fact ${f.replaced}`
    : f.fact_id != null ? ` · stored as fact ${f.fact_id}` : "";
  const why = kept ? `${esc(f.reason || "passed every filter")}${write}${stored && f.write !== "skip" ? " · since deleted or replaced" : ""}`
    : `dropped by ${esc(f.filter || "a filter")}: ${esc(f.reason || "")}`;
  const score = f.slot_score != null ? ` · slot gate score ${Number(f.slot_score).toFixed(2)}` : "";
  let src = "";
  if (open){
    const ranked = [...(f.overlap || [])].sort((a, b) => (b.words || []).length - (a.words || []).length);
    const byTurn = Object.fromEntries((c.sources || []).map(s => [s.turn_id, s]));
    src = `<div class="lg-fact-src"><span>The summariser read these ${lgPlural((c.sources || []).length, "turn")} together in one call. Here the turns are ranked by the words each shares with the fact. A fact kept since decision 0087 also stores the chat row and sentence it came from, shown on the Memory page.</span>
      ${ranked.map((o, n) => byTurn[o.turn_id] ? lgSource(byTurn[o.turn_id], n === 0 && (o.words || []).length > 0, o.words) : "").join("")
        || (c.sources || []).map(s => lgSource(s, false)).join("")}</div>`;
  }
  const text = `<span class="lg-fact-text"><b>${esc(f.subject || "")}</b> ${esc(f.content || "")}</span>`;
  return `<div class="lg-fact s-${kept ? "ok" : "bad"}">${text}${tag}
    <span class="lg-fact-why">${why}${score}</span>${lgFilterChain(c, f)}
    ${kept ? `<span class="lg-fact-why">${uiButton(open ? "Hide the source turns" : "Show the turns it came from",
      {level: "tertiary", size: "sm", onclick: `lgFactToggle('${key}')`})}</span>` : ""}${src}</div>`;
}

function lgConsolidation(c, n){
  const proposed = c.proposed || [], kept = c.kept || [];
  const counts = c.counts || {};
  const dropped = Object.entries(counts).filter(([k]) => k !== "kept").map(([k, v]) => `${v} by ${k}`).join(", ");
  const head = `<div class="lg-cons-head"><span class="lg-cons-title">Consolidation ${lgWhen(c.ts)}</span>
    <span class="lg-mono lg-dim">${lgPlural(c.exchanges != null ? c.exchanges : (c.sources || []).length, "exchange")} read · ${
      c.detailed ? `${lgTok(proposed.length)} proposed · ` : ""}${lgTok(c.new_facts != null ? c.new_facts : kept.length)} kept${dropped ? ` · dropped: ${esc(dropped)}` : ""}</span>
    ${c.turn_id ? `<span class="lg-cap">ran after ${lgTurnLink(c.turn_id)}</span>` : ""}</div>`;
  const facts = c.detailed
    ? ((proposed.length && !Array.isArray(c.filters_run) ? `<p class="lg-faint lg-note">Alfred recorded this consolidation before it logged each filter's verdict, so each fact shows its final verdict only.</p>` : "")
      + proposed.map((f, i) => lgFact(c, f, i, `${n}:${i}`)).join("") || uiNotice("note", "The summariser proposed no fact for these turns."))
    : uiNotice("note", "This consolidation ran before dashboard v2, so only the kept facts were recorded.")
      + kept.map(f => `<div class="lg-fact s-ok"><span class="lg-fact-text"><b>${esc(f.subject || "")}</b> ${esc(f.content || "")}</span>${lgState("ok", "kept")}</div>`).join("");
  const episode = c.episode ? `<div class="lg-episode"><span class="lg-cap">Episode written to the episodic store${c.episode_id != null ? `, id ${c.episode_id}` : ""}</span><br>${esc(c.episode)}</div>`
    : c.detailed ? `<span class="lg-faint">No episode was written.</span>` : "";
  return `<section class="lg-cons lg-plate">${head}
    <div class="lg-flow"><div><span class="lg-cap">Source turns</span>${(c.sources || []).map(s => lgSource(s, false)).join("")
        || `<p class="lg-faint">The source turns were not recorded.</p>`}</div>
      <div><span class="lg-cap">${c.detailed ? "Facts the summariser proposed, and each verdict" : "Facts kept"}</span>${facts}${episode}</div></div></section>`;
}

VIEWS.ledger = lgView(() => {
  const data = lgFetch("memory-ledger", "/api/memory-ledger", 5000);
  if (!data) return `<div class="lg">${lgLoading("the memory ledger")}</div>`;
  if (data.error) return `<div class="lg">${lgFailed(data)}</div>`;
  const p = data.pending || {}, cons = data.consolidations || [];
  const every = p.every || 0, have = Math.min(p.exchanges || 0, every || p.exchanges || 0);
  const pips = Array.from({length: every}, (_, i) => `<i class="lg-pip${i < have ? " is-on" : ""}"></i>`).join("");
  const gauge = `<div class="lg-gauge lg-plate"><div><span class="lg-cap">Exchanges waiting for the next consolidation</span>
      <div class="lg-gauge-n">${lgTok(p.exchanges || 0)} <small>of ${lgTok(every)}</small></div></div>
    <span class="lg-pips" style="--c:var(--accent)">${pips}</span>
    <p class="lg-lede">${p.left ? `Consolidation runs after ${lgPlural(p.left, "more exchange")}.` : "Consolidation runs at the end of the next turn."} An exchange is one message of yours and its reply. ESTATE_CONSOLIDATE_EVERY sets the ${lgTok(every)}.</p></div>`;
  const pending = (p.turns || []).length ? lgSec("Waiting", "these exchanges are in the chat log and not yet summarised")
    + (p.turns || []).map(s => lgSource(s, false)).join("") : "";
  const filters = `<div class="lg-filters">${(data.filters || []).map((f, i) =>
    `<span class="lg-mono">${i + 1}. ${esc(f.filter)}</span><span class="lg-dim">${esc(f.reason)}</span>`).join("")}</div>`;
  LGM.filters = data.filters || [];
  const filterNote = `<p class="lg-dim lg-note">Four filters do not run on every batch. about_report and report_cap run only on a turn that saved a report. restates runs only when the turn read memory. slot_gate scores a fact only when ESTATE_SLOT_GATE is set. Each fact below shows one chip per filter.</p>`;
  const kept = cons.reduce((n, c) => n + (c.new_facts || 0), 0);
  const prop = cons.filter(c => c.detailed).reduce((n, c) => n + (c.proposed || []).length, 0);
  return `<div class="lg">${gauge}${pending}
    ${lgSec("Filters, in the order they run", "a proposed fact is dropped by the first filter it fails")}${filters}${filterNote}
    ${lgSec("Consolidations", `${lgTok(cons.length)} run, ${lgTok(prop)} facts proposed, ${lgTok(kept)} kept`)}
    ${cons.map(lgConsolidation).join("") || uiNotice("note", "No consolidation has run yet. One runs when enough exchanges are waiting.")}</div>`;
});
