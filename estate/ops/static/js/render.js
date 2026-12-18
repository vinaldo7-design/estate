// estate dashboard — formatters + chat card renderers + chatlog + streaming + send.
// Split out of app.js: classic <script>, shared global scope (no build
// step, no modules). Load order + rules: static/README.md.

const money = n => "$" + (n < 0.01 ? n.toFixed(4) : n.toFixed(2));
const secs = ms => ms==null ? "—" : (ms/1000).toFixed(1)+"s";

const gateBadge = g => !g ? "" :
  uiBadge("gate · " + esc(g.decision), g.decision === "retrieve" ? "live" : "neutral")
  + `<span class="meta" style="margin:0">${esc(g.reason||"")}</span>`;

// Spec 009 C: what a tool call cost and who served it, when its result says
// so. treg's call answers with cost_usd and endpoint_id, through the hosted
// relay too; a named provider wins over the endpoint's first segment
// ("tomba.email.find" -> "tomba"). null for a call that names no cost.
function toolCost(x){
  if (!x) return null;
  if (typeof x.cost_usd === "number")
    return x.cost_usd >= 0 ? {usd: x.cost_usd, provider: x.provider || ""} : null;
  let out = null;
  try { out = JSON.parse(x.output); } catch(e){ return null; }
  if (!out || typeof out !== "object" || typeof out.cost_usd !== "number" || !(out.cost_usd >= 0))
    return null;
  const args = x.args || {};
  const endpoint = out.endpoint_id || out.endpoint || args.endpoint_id || args.endpoint || "";
  const provider = (typeof out.provider === "string" && out.provider)
    || String(endpoint).split(".")[0];
  return {usd: out.cost_usd, provider};
}
// What a turn's tools cost together, or 0.
const toolsCost = tools => (tools || []).reduce((sum, x) => sum + ((toolCost(x) || {}).usd || 0), 0);

// A Shared Memory search answers with JSON, whose first "sentence" is no
// summary; say how many memories it found instead.
function toolSummary(x){
  try {
    const out = JSON.parse(x.output);
    if (out && Array.isArray(out.entries))
      return `${out.entries.length} ${out.entries.length === 1 ? "memory" : "memories"} found`
        + (x.read_first ? ", read before the turn" : "");
  } catch(e){ /* not JSON: the first sentence below */ }
  return x.summary;
}

// A tool call renders as a status row (dot + one-line summary); the raw output
// hides behind a disclosure so an ugly osascript error never floods the page.
const toolRow = x => {
  const cost = toolCost(x), summary = toolSummary(x);
  return `<div class="tool ${x.status||"ok"}">
  <div class="tool-head"><span class="dot ${x.status||"ok"}"></span><code>${esc(x.tool)}</code>
    ${summary?`<span style="color:var(--text-muted)">${esc(summary)}</span>`:""}
    ${cost?`<span class="tool-cost">${money(cost.usd)}${cost.provider?` · ${esc(cost.provider)}`:""}</span>`:""}</div>
  ${x.output!==undefined?`<details><summary>args &amp; raw output</summary>
    <pre>${esc(x.tool)}(${esc(JSON.stringify(x.args,null,1))})\n\n${esc(x.output)}</pre>
  </details>`:""}
</div>`;
};

// A stored history row -> a CHAT item. Assistant rows with saved telemetry
// (meta: gate/latency/iterations/tools) render as the FULL turn card, so a
// reopened thread looks just like when it was live. Rows without meta (from
// before this was saved, or another gateway) fall back to a plain card.
//
// A stored assistant row is the model's history record: the reply, then an
// internal "[tools used: ...]" note so the model remembers it already acted
// (estate/memory/tool_note.py). Rows from before that note was compact carry a
// tool's FULL output, tens of kilobytes of search JSON drawn as a block
// thousands of lines tall. stripToolNote is the one place the note comes off,
// and histItem is the one door every stored row comes through (dock.js's
// loadThreadInto: switch, history, the "__all__" timeline, the embedded chat).
const stripToolNote = t => (t || "").replace(/\s*\[tools used: [\s\S]*$/, "").trim();
function histItem(m){
  if (m.role === "user") return {role:"user", text:m.content};
  const reply = stripToolNote(m.content);
  if (m.meta) return {role:"alfred", reply, gate:m.meta.gate, slot:m.meta.slot,
                      graph:m.meta.graph, report:m.meta.report, used:m.meta.used,
                      sources:m.meta.sources,
                      tools:m.meta.tools, iterations:m.meta.iterations,
                      latency_ms:m.meta.latency_ms, model:m.meta.model,
                      receipt:m.meta.receipt};
  return {role:"alfred", reply, historical:true};
}

const turnCard = t => uiCard(`
  <div class="u">${esc(t.user_message)}</div>
  <div class="meta" style="margin-top:var(--spacing)">${gateBadge(t.gate)}</div>
  ${(t.tools||[]).map(toolRow).join("")}
  <div class="r">${renderMarkdown(t.reply)}</div>
  <div class="meta">${esc((t.ts||"").replace("T"," ").slice(0,19))} · ${secs(t.latency_ms)} · ${t.iterations??"?"} iter · ${money(t.cost||0)}${t.consolidation?` · consolidated ${t.consolidation.new_facts} fact(s)`:""}</div>`);

// The reply's copy button. It sits inside the card, and CSS shows it only
// while the card is hovered (.card:hover .msg-copy).
const msgCopy = text => uiButton("Copy", {level: "tertiary", size: "sm", cls: "msg-copy",
  onclick: "copyMsg(this)", title: "Copy reply", attrs: `data-text="${esc(text)}"`});

// uiTable takes rows as arrays of cell HTML. A row may still arrive as a
// "<tr><td>…</td></tr>" string; parse it into its cells (a <td class> is kept
// as a span) so either shape renders the same table.
const rowCells = r => {
  if (typeof r !== "string") return r;
  const t = document.createElement("template");
  t.innerHTML = `<table><tbody>${r}</tbody></table>`;
  return [...t.content.querySelectorAll("td")].map(td =>
    td.className ? `<span class="${td.className}">${td.innerHTML}</span>` : td.innerHTML);
};
const table = (heads, rows) => uiTable(heads, rows.map(rowCells), {empty: "nothing here yet"});

// Two figures over a thin bar in the chart ramp. Shared by the retrieval gate
// (skip / retrieve) and the graph panel (quick / full); a and b are counts.
// With no turns yet the figures read "—" over an empty bar.
function splitFigures(aLabel, a, bLabel, b, ofText){
  const tot = a + b;
  const aPct = tot ? Math.round(a / tot * 100) : 0, bPct = tot ? 100 - aPct : 0;
  const fig = (label, pct) =>
    `<div><span class="stat-label">${label}</span><b class="gate-fig">${tot ? pct + "%" : "—"}</b></div>`;
  return `<div class="gate-figs">${fig(aLabel, aPct)}${fig(bLabel, bPct)}${
      tot && ofText ? `<span class="gate-of">${ofText}</span>` : ""}</div>`
    + `<div class="thinbar">${tot
      ? `<i style="flex:${aPct};background:var(--chart-1)"></i><i style="flex:${bPct};background:var(--chart-3)"></i>`
      : ""}</div>`;
}

const gateSplit = s => {
  const tot = s.gate_skips + s.gate_retrieves;
  const figs = splitFigures("Skip", s.gate_skips, "Retrieve", s.gate_retrieves, `of ${tot} turns`);
  if (!tot)
    return figs + `<div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">no turns yet — send a message and the gate starts deciding</div>`;
  const skipPct = Math.round(s.gate_skips/tot*100);
  return figs + `<div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">the retrieval gate skipped memory on ${skipPct}% of turns — that's latency and bias saved</div>`;
};

// --- Chat gateway: type here, watch the harness run (turns kept in memory)
const CHAT = [];
// The gate → tools → reply stage strip, shared by the live card and the
// completed/replayed card so the markup can't drift. `live` lights stages up
// (gate flips to done once decided, reply "on" once text streams); otherwise
// every stage is done and the strip carries the .tele class (hidden by the
// stats toggle). (.stages is flexbox, so inter-span whitespace is irrelevant.)
function stagesRow(t, live){
  // A stage that is running is "live", a finished one "ok", one not reached yet "neutral".
  const gateVariant = live && !t.gate ? "live" : "ok";
  const replyVariant = live ? (t.stream ? "live" : "neutral") : "ok";
  const tools = (t.tools||[]).map(x => toolChip(x.tool)).join("");
  // graph chip first — the front door. A quick graph turn has NO gate stage
  // (memory retrieval never ran), so the gate chip is honest and disappears.
  const graph = (t.graph && t.graph.route)
    ? uiBadge("graph · " + esc(t.graph.route), "ok") : "";
  const gate = (t.graph && t.graph.route === "quick") ? ""
    : uiBadge(`gate${t.gate?` · ${esc(t.gate.decision)}`:""}`, gateVariant);
  return `<div class="stages${live?"":" tele"}">`
    + graph + gate + tools + uiBadge("reply", replyVariant) + `</div>`;
}
// The per-turn telemetry footer: seconds · iterations · model · what the
// turn's tools cost (spec 009 C, when any said) · consolidation. A turn with
// a receipt (spec 011) keeps only seconds and iterations here: the receipt
// line below it says the model, the costs and what memory kept.
const teleFooter = t => {
  if (t.receipt) return `<div class="meta tele">${secs(t.latency_ms)} · ${t.iterations??"?"} iter</div>`;
  const spent = toolsCost(t.tools);
  return `<div class="meta tele">${secs(t.latency_ms)} · ${t.iterations??"?"} iter${
    t.model?` · ${esc(t.model)}`:""}${spent > 0 ? ` · tools ${money(spent)}` : ""}${
    t.consolidation?` · consolidated ${t.consolidation.new_facts} fact(s)`:""}</div>`;
};

// --- Spec 008 B: what a turn saved, drawn in the chat itself.
//
// Where "Open report" and a kept fact's link go. A report lives in Alfred
// Memory and shared-memory.example renders it at /memories/<id>. Framed inside shared-memory.example,
// the link goes to the site that framed us (embed.js knows which, and only
// answers an origin on its allowlist); everywhere else, to www.shared-memory.example.
const SHARED_MEMORY_WEB = "https://www.shared-memory.example";
function memoryUrl(id){
  const framed = typeof embedParentOrigin === "function" ? embedParentOrigin() : null;
  return (framed || SHARED_MEMORY_WEB) + "/memories/" + encodeURIComponent(id);
}
// The `report` event (spec 007 C): {title, memory_id, scope, summary}. The
// summary is the report's own bullets, three at most.
const reportCard = r => !r ? "" : `<div class="report-card">
  <div class="report-kicker">Report saved</div>
  <div class="report-title">${esc(r.title || "Research report")}</div>
  ${(r.summary||[]).length ? `<ul class="mdlist">${r.summary.slice(0, 3).map(b => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
  ${r.memory_id ? `<a class="btn btn-secondary btn-sm report-open" href="${esc(memoryUrl(r.memory_id))}" target="_blank" rel="noopener noreferrer"
     data-memory-id="${esc(r.memory_id)}" data-title="${esc(r.title || "")}" onclick="return openReport(this)">Open report</a>` : ""}
</div>`;
// Spec 040 M3 (shared-memory), the agent's half: framed inside shared-memory.example,
// "Open report" asks the page around us to open the report in place, with
// embed.js's tellParent, which posts only to the allowlisted origin that
// framed us (spec 008 F), never "*". Not framed, or framed by an origin off
// the list: the link opens a new tab, as before.
function openReport(link){
  const framed = typeof embedParentOrigin === "function" && embedParentOrigin();
  if (!framed || typeof tellParent !== "function") return true;
  tellParent({type: "open-report", memory_id: link.dataset.memoryId || "",
              title: link.dataset.title || ""});
  return false;
}
// Spec 009 A: what the company brain already knew, read before a research
// turn: each memory with the date it was saved, linked to shared-memory.example. A report
// reads as its title and first Summary line, a fact as its prose: brain.py
// builds both, never a raw window into a report's Sources block.
const usedLabel = u => u.report
  ? `Report${u.title ? ` "${u.title}"` : ""}${u.text ? `: ${u.text}` : ""}`
  : (u.text || "Memory");
// Decision 0019: the memory facts this turn's prompt held, one quiet line.
const sourcesLine = s => !(s || []).length ? "" : `<div class="meta sources">From memory: ${
  s.map(x => esc(x.length > 80 ? x.slice(0, 79) + "…" : x)).join(" · ")}</div>`;
const usedList = used =>!(used || []).length ? "" : `<div class="kept">
  <div class="report-kicker">Used from memory</div>
  <ul class="mdlist">${used.map(u => {
    const label = usedLabel(u);
    const short = label.length > 160 ? label.slice(0, 159) + "\u2026" : label;
    return `<li>${u.created_at ? `<span class="meta">${esc(u.created_at)}</span> ` : ""}${u.id
      ? `<a href="${esc(memoryUrl(u.id))}" target="_blank" rel="noopener noreferrer">${esc(short)}</a>`
      : esc(short)}</li>`;
  }).join("")}</ul>
</div>`;
// A `consolidation` event's `kept` (spec 006): each fact this turn put in
// memory, linked when Shared Memory gave it an id. A fact whose `sent` is false
// is on this agent only: Shared Memory did not take it, and the card says so
// rather than claiming it was kept there. The agent sends it again later.
function keptNote(missed, total){
  if (!missed) return "";
  const which = missed === total ? "these facts" : `${missed} of these ${total} facts`;
  return `<p class="kept-note">Shared Memory did not answer, so this agent keeps ${which} on its own `
    + `and sends them again the next time it saves memory.</p>`;
}
function keptList(c){
  const kept = (c && c.kept) || [];
  if (!kept.length) return "";
  const missed = kept.filter(k => k.sent === false).length;
  return `<div class="kept${missed ? " kept-failed" : ""}">
  <div class="report-kicker">${missed === kept.length ? "Kept on this agent only" : "Kept in memory"}</div>
  <ul class="mdlist">${kept.map(k => `<li>${k.memory_id
    ? `<a href="${esc(memoryUrl(k.memory_id))}" target="_blank" rel="noopener noreferrer">${esc(k.content)}</a>`
    : esc(k.content)}</li>`).join("")}</ul>
  ${keptNote(missed, kept.length)}
</div>`;
}
// The receipt's word for kept facts, with how many Shared Memory did not take.
function keptSaid(kept){
  const missed = kept.filter(k => k.sent === false).length;
  return missed ? `, ${missed} on this agent only` : "";
}

// --- Spec 011: the turn receipt, one quiet line under every reply.
//
// estate/ops/receipt.py builds it once; this only draws it. Collapsed, the
// line reads "claude-sonnet-5 · 12.4k in / 1.9k out · $0.066 | treg 2 ·
// $0.030 | memory 4 used · 2 kept | $0.096 · 2,400 credits". It is a button
// that opens a table of the same numbers, with each memory linked to its
// page on shared-memory.example. The stats toggle does not hide it: it is the turn's bill.
const receiptUsd = n => "$" + (n === 0 || n >= 0.001 ? n.toFixed(3) : n.toFixed(4));
const receiptK = n => n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n);
const receiptN = n => Number(n).toLocaleString("en-US");
// A search's match page on shared-memory.example, or the list of matches when the search
// result did not name its trace (shared-memory has not shipped M1 yet).
function matchesUrl(traceId){
  const framed = typeof embedParentOrigin === "function" ? embedParentOrigin() : null;
  return (framed || SHARED_MEMORY_WEB) + "/matches" + (traceId ? "/" + encodeURIComponent(traceId) : "");
}
const receiptLink = (label, href) =>
  `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
// The four parts of the collapsed line, as plain text. A part with nothing
// to say is left out rather than printed as zero.
function receiptParts(r){
  const m = r.model || {}, mem = r.memory || {}, tools = r.tools || [];
  const parts = [`${m.id || "model"} · ${receiptK(m.in || 0)} in / ${receiptK(m.out || 0)} out · ${
    receiptUsd(m.usd || 0)}${m.estimate ? " est" : ""}`];
  const priced = tools.filter(x => typeof x.usd === "number");
  if (priced.length){
    const label = priced.every(x => x.tool.startsWith("treg")) ? "treg" : "paid tools";
    parts.push(`${label} ${priced.length} · ${receiptUsd(priced.reduce((a, x) => a + x.usd, 0))}`);
  } else if (tools.length) parts.push(`tools ${tools.length}`);
  const said = [];
  if (mem.used) said.push(`${mem.used} used`);
  else if ((mem.searches || []).length) said.push(`searched ${mem.searches.length}`);
  if ((mem.kept || []).length) said.push(`${mem.kept.length} kept${keptSaid(mem.kept)}`);
  if (mem.report) said.push("report saved");
  if (said.length) parts.push("memory " + said.join(" · "));
  const rt = r.routing;
  // model_router.summary(): "would pick Opus 5.5 · deep · code"
  if (rt) parts.push(rt.summary || (rt.applied ? `routed ${rt.size}` : `would pick ${rt.size}`));
  // Decision 0015: the turn read untrusted text, so outbound tools asked first
  // Decision 0017: a turn that did not come from the owner at the Mac says where from
  if (r.channel && r.channel.trust !== "owner-mac") parts.push(`via ${esc(r.channel.name)} · ${esc(r.channel.trust)}`);
  if ((r.tainted || []).length) parts.push(`tainted by ${r.tainted.map(esc).join(", ")} · sends asked`);
  parts.push(receiptUsd(r.total_usd || 0)
    + (typeof r.credits === "number" ? ` · ${receiptN(r.credits)} credits` : ""));
  return parts;
}
// Model routing (estate/runtime/model_router.py): the size, the pick, why,
// and whether the pick answered or was only recorded (shadow mode).
function receiptRouting(rt){
  const how = rt.applied ? "answered this turn"
    : rt.manual ? `not used: you chose ${rt.used} by hand (/model auto hands it back)`
    : rt.mode === "shadow" ? `shadow mode: recorded only, ${rt.used} answered`
    : `not used, ${rt.used} answered`;
  return `${rt.size}${rt.kind ? ` (${rt.kind})` : ""} → ${rt.pick} · ${rt.reason}${
    rt.escalated ? " · escalated" : ""} · ${how}`;
}
// Decision 0026: what a plan turn would have cost on the API at list price,
// each part's tokens and dollars. An estimate, never spend.
function receiptApiEq(a){
  const part = (name, p) => `${name} ${receiptN((p || {}).tokens || 0)} tokens ${receiptUsd((p || {}).usd || 0)}`;
  return [part("in", a.in), part("out", a.out), part("cache read", a.cache_read),
    part("cache write", a.cache_write)].join(" · ") + ` · total ${receiptUsd(a.usd || 0)}`
    + (a.listed ? "" : " (model not in the list prices)");
}
// The expanded view: one row per lens and the total.
function receiptRows(r){
  const m = r.model || {}, mem = r.memory || {}, label = t => `<span class="receipt-label">${t}</span>`;
  const calls = m.calls || [], loop = calls.filter(c => c.kind === "loop").reduce((a, c) => a + c.n, 0);
  const small = calls.filter(c => c.kind !== "loop").reduce((a, c) => a + c.n, 0);
  const rows = [[label("Model"), esc(`${m.id || "model"} · ${loop} loop${small ? ` + ${small} small` : ""} call${
    loop + small === 1 ? "" : "s"} · ${receiptN(m.in || 0)} in / ${receiptN(m.out || 0)} out · ${
    receiptUsd(m.usd || 0)}${m.estimate ? " est" : ""}`)]];
  if (r.api_equivalent) rows.push([label("API-equivalent, est."), esc(receiptApiEq(r.api_equivalent))]);
  if ((r.tools || []).length)
    rows.push([label("Tools"), r.tools.map(x => esc(
      [x.tool, x.provider, typeof x.usd === "number" ? receiptUsd(x.usd) : ""].filter(Boolean).join(" ")
      + (x.status === "error" ? " (failed)" : ""))).join(" · ")]);
  const searches = mem.searches || [], kept = mem.kept || [], said = [];
  if (searches.length){
    const found = searches.reduce((a, x) => a + (x.found || 0), 0);
    const traced = searches.find(x => x.trace_id);
    said.push(`searched ${searches.length} (${found} found, ${
      receiptLink("Matches", matchesUrl(traced ? traced.trace_id : ""))})`);
  }
  if (mem.used) said.push(`used ${mem.used}`);
  if (kept.length){
    const ids = kept.filter(k => k.memory_id);
    said.push((ids.length ? `kept ${kept.length} (${ids.map((k, i) =>
      receiptLink(String(i + 1), memoryUrl(k.memory_id))).join(", ")})` : `kept ${kept.length}`)
      + esc(keptSaid(kept)));
  }
  if (mem.report) said.push(receiptLink("report saved", memoryUrl(mem.report)));
  if (said.length) rows.push([label("Memory"), said.join(" · ")]);
  if (r.routing) rows.push([label("Routing"), esc(receiptRouting(r.routing))]);
  rows.push([label("Total"), esc(receiptUsd(r.total_usd || 0)
    + (typeof r.credits === "number" ? ` · ${receiptN(r.credits)} credits` : ""))]);
  return rows;
}
const receiptBlock = r => !r ? "" : `<div class="receipt">
  ${uiButton(receiptParts(r).map(esc).join(`<span class="receipt-gap" aria-hidden="true">|</span>`),
    {level: "tertiary", size: "sm", cls: "receipt-line", onclick: "toggleReceipt(this)",
     title: "What this turn did and cost", attrs: 'aria-expanded="false"'})}
  <div class="receipt-detail" hidden>${uiTable(["", "This turn"], receiptRows(r))}</div>
</div>`;
// Open or close one card's receipt. Not remembered: the next redraw of the
// chat closes it again.
function toggleReceipt(btn){
  const open = btn.getAttribute("aria-expanded") !== "true";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
  if (btn.nextElementSibling) btn.nextElementSibling.hidden = !open;
}

// --- The owner's verdict on a reply: two buttons under it. A click is kept as
// a label on the turn's episode in the training record (estate/ops/corpus.py,
// POST /api/corpus/label). A reply with no turn id (a row from before
// receipts) gets no buttons, and neither does the embedded chat. The latest
// thumb per turn is read once, when the first card with a turn id is drawn.
const THUMBS = {};          // turn id -> "up" | "down"
let thumbsAsked = false;
async function loadThumbs(){
  try {
    const r = await (await fetch("/api/corpus/thumbs")).json();
    Object.assign(THUMBS, (r && r.thumbs) || {});
    syncChatLogs();
  } catch(e){}
}
async function giveThumb(turnId, way){
  const r = await postJSON("/api/corpus/label",
    {turn_id: turnId, verdict: way === "up" ? "thumbs_up" : "thumbs_down"});
  if (r && r.ok){ THUMBS[turnId] = way; syncChatLogs(); }
}
function thumbsBlock(r){
  const id = r && r.turn_id;
  if (!id || !/^t_[0-9a-f]+$/.test(id) || document.body.classList.contains("embed")) return "";
  if (!thumbsAsked){ thumbsAsked = true; loadThumbs(); }
  const one = (way, label, title) => uiButton(label, {level: "tertiary", size: "sm",
    onclick: `giveThumb('${id}','${way}')`, title,
    attrs: `aria-pressed="${THUMBS[id] === way ? "true" : "false"}"`});
  return `<div class="thumbs">${one("up", "Thumbs up", "This reply was right")}${
    one("down", "Thumbs down", "This reply was wrong")}</div>`;
}

// Decision 0035: a message that asks for code work is answered with an
// offer (estate/runtime/workshop_offer.py). Yes sends it to Fox as /fox
// (decision 0072), No sends it as an ordinary turn the server does not check
// again. Either way the buttons go, so the offer is answered once.
const offerButtons = t => !t.offer ? "" : `<div class="offer">${
  uiButton("Yes, pass it to Fox", {level: "primary", size: "sm", onclick: "offerSend(this, true)",
                             attrs: `data-i="${CHAT.indexOf(t)}"`})}${
  uiButton("No, answer here", {size: "sm", onclick: "offerSend(this, false)",
                               attrs: `data-i="${CHAT.indexOf(t)}"`})}</div>`;
// The next sendChat asks the server not to offer Fox again.
let chatPlainNext = false;
// The next sendChat goes to this agent: "fox" from Fox's page (decision 0074).
let chatAgentNext = "";
function offerSend(btn, fox){
  const t = CHAT[Number(btn.dataset.i)], input = document.getElementById("dmsg");
  if (!t || !t.offer || !input || chatRunning) return;
  input.value = fox ? t.offer.fox : t.offer.plain; autogrow(input);
  chatPlainNext = !fox;
  t.offer = null;
  sendChat(input);
}

const chatTurnCard = t => uiCard(`
  ${msgCopy(t.reply)}
  ${(t.gate||t.graph)?`${stagesRow(t, false)}
    <div class="meta tele" style="margin:0 0 calc(var(--spacing) * 1.5)">${esc((t.gate&&t.gate.reason)||(t.graph&&t.graph.reason)||"")}</div>`:""}
  ${t.slot?`<div class="meta tele" style="margin:0 0 calc(var(--spacing) * 1.5)">Jev kept ${esc(String(t.slot.kept))} of ${esc(String(t.slot.total))} memories</div>`:""}
  ${nodesRow(t)}
  ${hasNotes(t) ? stepLog(t, false)
    : (t.tools||[]).length?`<div class="tele">${(t.tools||[]).map(toolRow).join("")}</div>`:""}
  <div class="r" style="margin-top:var(--space-2)">${renderMarkdown(t.reply)}</div>
  ${offerButtons(t)}
  ${reportCard(t.report)}
  ${usedList(t.used)}
  ${sourcesLine(t.sources)}
  ${keptList(t.consolidation)}
  ${teleFooter(t)}
  ${receiptBlock(t.receipt)}
  ${thumbsBlock(t.receipt)}`, {cls: "reply"});

// While a turn runs we stream it live: stages light up as the harness reaches
// them, and the reply text appears token by token (with a blinking caret).
// Graph nodes as chips: lit while running, with their measured time once done.
// Several lit at once IS the fan-out, which no amount of "thinking…" conveys.
const nodesRow = m => {
  const names = Object.keys(m.nodes || {});
  if (!names.length) return "";
  return `<div class="cmp-stats" style="margin:0 0 calc(var(--spacing) * 1.5)">` + names.map(n => {
    const s = m.nodes[n];
    const variant = s.status === "running" ? "live" : s.status === "error" ? "bad" : "value";
    const suffix = s.status === "running" ? "" : s.ms != null ? ` ${s.ms}ms` : "";
    return uiBadge(esc(n) + suffix, variant);
  }).join("") + `</div>`;
};

// A running turn's log: every step in order, the text Alfred wrote between
// tools as well as the tools. That text used to be wiped when the next step
// began, so a long turn showed one sentence at a time and then lost it.
// m.log holds {note} and {tool} entries; a step that is still running is
// m.running. Open while the turn runs, folded once it is done; a click on
// the summary wins either way (STEP_LOG_OPEN, by turn).
const STEP_LOG_OPEN = {};
const hasNotes = m => (m.log || []).some(e => e.note);
const stepEntry = e => e.note
  ? `<div class="r step-note">${renderMarkdown(e.note)}</div>`
  : toolRow(e.tool);
function stepLog(m, live){
  const log = m.log || [];
  if (!log.length) return "";
  const tools = log.filter(e => e.tool).length, notes = log.length - tools;
  const open = m.id in STEP_LOG_OPEN ? STEP_LOG_OPEN[m.id] : live;
  return `<details class="step-log tele"${open ? " open" : ""}
      ontoggle="STEP_LOG_OPEN['${esc(m.id)}'] = this.open">
    <summary class="meta">${tools} tool${tools === 1 ? "" : "s"}${
      notes ? `, ${notes} note${notes === 1 ? "" : "s"}` : ""} along the way</summary>
    ${log.map(stepEntry).join("")}
  </details>`;
}

// What a running turn is doing now: which step out of its limit, the tool
// running and for how long, and how long since anything came back. A turn
// that is busy says so; the warning appears only after QUIET_MS with no event
// at all, which is the one time a person might think it hung.
const QUIET_MS = 60000;
const clock = ms => {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
};
const STEP_DETAIL_KEYS = ["command", "file_path", "path", "pattern", "query", "url", "description"];
function stepDetail(args){
  if (!args || typeof args !== "object") return "";
  const key = STEP_DETAIL_KEYS.find(k => typeof args[k] === "string" && args[k]);
  const text = key ? args[key].replace(/\s+/g, " ") : "";
  return text.length > 70 ? text.slice(0, 69) + "\u2026" : text;
}
function statusLine(m){
  const now = Date.now(), parts = [];
  if (m.step) parts.push(`Step ${m.step}${m.cap ? ` of ${m.cap}` : ""}`);
  if (m.running){
    const what = stepDetail(m.running.args);
    parts.push(`running ${esc(m.running.tool)}${what ? ` <code>${esc(what)}</code>` : ""} for ${clock(now - m.running.since)}`);
  } else parts.push(m.stream ? "writing" : "thinking");
  if (m.started) parts.push(`${clock(now - m.started)} in`);
  const quiet = now - (m.lastEvent || m.started || now);
  const warn = quiet > QUIET_MS
    ? `<br>Nothing back for ${clock(quiet)}. A long tool run, such as the evals or a build, can take this long. Press Stop if it looks stuck.`
    : "";
  return parts.join(" · ") + warn;
}

// Redraw only a running turn's status line, every second, for its clocks.
function tickStatus(m){
  if (!m.pending) return;
  document.querySelectorAll(`.chat-status[data-turn="${m.id}"]`)
    .forEach(el => { el.innerHTML = statusLine(m); });
}

const streamingCard = m => uiCard(`
  ${stagesRow(m, true)}
  ${nodesRow(m)}
  ${m.gate&&m.gate.reason?`<div class="meta" style="margin:0 0 calc(var(--spacing) * 1.5)">${esc(m.gate.reason)}</div>`:""}
  ${stepLog(m, true)}
  ${reportCard(m.report)}
  ${m.stream ? `<div class="r" style="margin-top:var(--space-2)">${renderMarkdown(m.stream)}<span class="caret"></span></div>` : ""}
  <div class="meta chat-status" data-turn="${esc(m.id || "")}" style="margin:var(--space-2) 0 0">${statusLine(m)}</div>`,
  {cls: "reply"});

// Messages loaded from history (a switched/opened conversation) have no live
// latency/iteration data.
const historicalCard = m => uiCard(`
  ${msgCopy(m.reply)}
  <div class="r">${renderMarkdown(m.reply)}</div>`, {cls: "reply"});

function renderChatLog(){
  if (!CHAT.length)
    return `<div class="empty" style="padding:calc(var(--spacing) * 1.5) calc(var(--spacing) * 0.5)">${
      document.body.classList.contains("embed")   // the embedded chat has no tabs to point at
      ? "Message Alfred here. Every tool call and reply shows as it runs."
      : "Message Alfred here from any tab. Open Harness to watch it flow through the harness, or the Gateway tab to see every channel's messages together."}</div>`;
  return CHAT.map(m => m.role==="user"
      ? `<div class="bubble">${esc(m.text)}</div>`
      : m.pending ? streamingCard(m)
      : m.historical ? historicalCard(m)
      : chatTurnCard(m)).join("");
}

// A log follows new text only while you are at its bottom. Scroll up to read
// what a running turn did and it stays where you put it; scroll back down
// (within this many pixels of the end) and it follows again.
const CHAT_STICK_PX = 48;
function syncChatLogs(){
  // one conversation, two surfaces: the Chat & watch tab and the side dock
  document.querySelectorAll(".chatlog").forEach(el => {
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= CHAT_STICK_PX;
    const y = el.scrollTop;
    el.innerHTML = renderChatLog();
    el.scrollTop = atBottom ? el.scrollHeight : y;   // dock scrolls its own container
  });
}
// Scroll the logs to their end, whatever they showed: a message you just sent.
function chatToBottom(){
  document.querySelectorAll(".chatlog").forEach(el => { el.scrollTop = el.scrollHeight; });
}

// The text a step wrote, moved from the live stream into the step log.
function keepNote(pending){
  const note = (pending.stream || "").trim();
  if (note) (pending.log = pending.log || []).push({note});
  pending.stream = "";
}

// One streamed harness event updates the live card in place.
function applyStreamEvent(pending, ev){
  // Decision 0075: Stop stops the agent whose turn this card shows.
  if (ev.kind === "turn_start") stopAgent = ev.agent === "fox" ? "fox" : "alfred";
  // The turn view (views/turn.js) follows a live turn from the same events.
  if (typeof ledgerLive === "function") ledgerLive(ev);
  // Graph events arrive here too when a workflow is called from the chat box.
  // The trace poller animates the chart either way, but it runs every 450ms
  // and stages play on a 620ms stagger — going straight to graphLive() means
  // the Overview panel swaps to the running workflow the moment you hit send.
  if (ev.kind === "graph_start" && typeof graphLive === "function") graphLive(ev.workflow);
  else if (ev.kind === "graph_end" && typeof graphLive === "function") graphLive(null);
  // Graph nodes are not ToolRegistry tools, so none of them ever reached the
  // tool chips — a /gather ran for thirteen seconds showing nothing but
  // "thinking…". Track them separately and render them the same way, because
  // "which four things are happening right now" is the entire point of a wave.
  if (ev.kind === "node_start"){
    (pending.nodes = pending.nodes || {})[ev.node] = {status: "running"};
  } else if (ev.kind === "node_end"){
    (pending.nodes = pending.nodes || {})[ev.node] =
      {status: ev.error ? "error" : "done", ms: ev.ms};
  }
  pending.lastEvent = Date.now();
  if (ev.kind === "step"){
    pending.step = ev.iteration; pending.cap = ev.max_iterations || pending.cap;
    pending.running = {tool: ev.tool, args: ev.args, since: Date.now()};
  } else if (ev.kind === "llm" && ev.iteration)
    pending.step = Math.max(pending.step || 0, ev.iteration);
  if (ev.kind === "report") pending.report = ev;
  else if (ev.kind === "consolidation") pending.consolidation = ev;
  else if (ev.kind === "gate") pending.gate = {decision: ev.decision, reason: ev.reason};
  else if (ev.kind === "route")
    pending.graph = {route: ev.target === "quick_reply" ? "quick" : "full",
                     reason: (pending.graph || {}).reason};
  else if (ev.kind === "triage") (pending.graph = pending.graph || {}).reason = ev.reason;
  else if (ev.kind === "text") pending.stream = (pending.stream || "") + (ev.delta || "");
  else if (ev.kind === "tool"){
    const row = {
      tool: ev.tool, args: ev.args, output: ev.output, read_first: ev.read_first,
      status: (ev.output||"").toLowerCase().startsWith("error") ? "error" : "ok",
      summary: (ev.output || "").split(". ")[0].slice(0,120)};
    (pending.tools = pending.tools || []).push(row);
    // A new assistant step begins after the tool result: keep what this one
    // wrote in the step log instead of wiping it.
    keepNote(pending);
    (pending.log = pending.log || []).push({tool: row});
    pending.running = null;
  } else if (ev.kind === "approval_queued"){
    // Decision 0250: a redraft in this chat may have withdrawn a card. Mark
    // the approvals list old so the next poll redraws it, and recount the
    // badge. A card queued from another channel drops on the event poll
    // (diagram.js apSeenQueued).
    if (typeof lgStale === "function") lgStale("approvals");
    if (typeof lgApprovalsBadge === "function") lgApprovalsBadge();
  } else if (ev.kind === "done"){
    pending.pending = false; pending.stream = ""; pending.running = null;
    if (ev.error) pending.reply = "Error: " + ev.error;
    else Object.assign(pending, ev, {report: ev.report || pending.report,
                                     consolidation: ev.consolidation || pending.consolidation});
    // reply, tools, gate, iterations, latency_ms, consolidation, report
  }
}

// The composer is a <textarea> (index.html) so a long message wraps instead of
// scrolling sideways. Size it to its content on every change, up to the
// max-height in style.css. Call this anywhere .value is set from code too -
// a textarea does not resize itself.
function autogrow(el){
  if (!el || el.tagName !== "TEXTAREA") return;
  el.style.height = "auto";
  // box-sizing is border-box globally (style.css:1) but scrollHeight excludes
  // the border, so height alone lands 2px short and grows a scrollbar on every
  // keystroke. Measure the border back on.
  const cs = getComputedStyle(el);
  const border = parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth);
  el.style.height = (el.scrollHeight + border) + "px";
}

// Who else hears a turn: every streamed event, then {kind: "turn_end"} once
// the stream is over, whatever way it ended. The dock's queued send (below),
// a room's queued send (views/centre.js), the call (call.js) and the embedded
// chat (embed.js) each add one.
const turnWatchers = [];
const tellWatchers = ev => turnWatchers.forEach(w => { try { w(ev); } catch(e){} });

// While newChat() (dock.js) waits for the server to open the new conversation,
// this holds that request. The server sends a message to whichever
// conversation is active, so sendChat waits for it to settle before posting.
let sessionChange = null;
// While a turn runs, the Send button is a Stop button (estate/runtime/stop.py).
let chatRunning = false;
function setChatRunning(on){
  chatRunning = on;
  const b = document.getElementById("dsend");
  if (!b) return;
  b.textContent = on ? "Stop" : "Send";
  b.classList.toggle("btn-primary", !on);
  b.classList.toggle("btn-secondary", on);
  b.setAttribute("aria-label", on ? "Stop the running turn" : "Send");
}
// Whose turn the Stop button stops: set by each turn_start (decision 0075).
let stopAgent = "alfred";
async function stopChat(){
  const b = document.getElementById("dsend");
  if (b){ b.textContent = "Stopping"; b.disabled = true; }
  try { await fetch("/api/chat/stop", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({agent: stopAgent})}); } catch(e){ /* the stream's end resets the button */ }
  if (b) b.disabled = false;
}
// How long a running turn's stream may say nothing before the chat also asks
// for the turn's answer the other way (sendChat). A quiet tool run is not cut
// short: the turn's own stream keeps going, and the first `done` wins.
const RESUME_QUIET_MS = 15000;
const chatKey = () => (typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID()
  : "k" + Date.now() + Math.random().toString(36).slice(2));
// The `data:` events of one /api/chat/stream response, each passed to onEvent.
// `signal` ends the read at once, also on a stream that has gone silent.
async function readEvents(res, onEvent, signal){
  const reader = res.body.getReader(), dec = new TextDecoder();
  if (signal) signal.addEventListener("abort", () => reader.cancel().catch(() => {}));
  let buf = "";
  for (;;){
    const {value, done} = await reader.read();
    if (done) return;
    buf += dec.decode(value, {stream:true});
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0){
      const line = buf.slice(0, i); buf = buf.slice(i + 2);
      if (!line.startsWith("data:")) continue;
      let ev = null;
      try { ev = JSON.parse(line.slice(5).trim()); } catch(e){ continue; }
      onEvent(ev);
    }
  }
}
async function sendChat(fromInput){
  const input = fromInput || document.getElementById("msg") || document.getElementById("dmsg");
  const text = (input && input.value || "").trim();
  if (!text || chatRunning) return;   // one turn at a time: Stop it first
  input.value = "";
  autogrow(input);          // an emptied box must shrink back to one row
  CHAT.push({role:"user", text});
  const pending = {role:"alfred", pending:true, stream:"", started: Date.now(),
                   id: "t" + Date.now(), log: []};
  CHAT.push(pending);
  setChatRunning(true);
  syncChatLogs();
  chatToBottom();
  // tick the status line's clocks; only that line, so the step log above it
  // keeps its scroll and any text you have selected
  const ticker = setInterval(() => tickStatus(pending), 1000);
  // Safari once stopped handing on a turn's stream partway through the reply
  // (2026-12-08): the card froze on "Master Nair, I haven" until a reload,
  // though the turn had finished. So every message carries a key, and when
  // the stream goes quiet or ends without a `done`, the chat asks again with
  // resume: the server runs nothing and sends that turn's `done` when it has
  // it (dashboard.chat_stream). Whichever `done` comes first is used.
  // Decision 0074: a call carries who it is with; Fox's page sends to him.
  const onCall = typeof callOn !== "undefined" && callOn;
  const agent = onCall ? callAgent : chatAgentNext;
  const body = {...(onCall ? {message:text, channel:"voice"} : {message:text}),
                ...(agent && agent !== "alfred" ? {agent} : {}),
                idempotency_key: chatKey(), ...(chatPlainNext ? {plain: true} : {})};
  chatPlainNext = false;
  chatAgentNext = "";
  const primary = new AbortController(), resumeCtl = new AbortController();
  let resuming = null, lost = null, asked = 0;
  const apply = ev => {
    if (!pending.pending) return;
    applyStreamEvent(pending, ev);
    tellWatchers(ev);
    syncChatLogs();
  };
  const resume = () => resuming || (asked = Date.now(), resuming = (async () => {
    const r = await fetch("/api/chat/stream", {method:"POST", signal: resumeCtl.signal,
      headers:{"Content-Type":"application/json"}, body:JSON.stringify({...body, resume:true})});
    await readEvents(r, ev => {
      if (ev.kind !== "done") return;
      if (ev.error) { lost = ev; return; }   // used only if the turn's own stream ends without one
      apply(ev);
      primary.abort();
    }, resumeCtl.signal);
  })().catch(() => {}).finally(() => { resuming = null; }));
  const watchdog = setInterval(() => {
    const now = Date.now();
    if (pending.pending && now - (pending.lastEvent || pending.started) > RESUME_QUIET_MS
        && now - asked > RESUME_QUIET_MS) resume();
  }, 1000);
  try {
    if (sessionChange) await sessionChange;   // a new chat is still opening
    const res = await fetch("/api/chat/stream", {method:"POST", signal: primary.signal,
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
    noteStatus(res.status);
    // A refusal that is not a stream (an ended session answers 401 with a
    // JSON body) has no data: frames, so read its sentence instead of
    // leaving an empty card.
    if (!res.ok && !(res.headers.get("Content-Type") || "").startsWith("text/event-stream")){
      let body = null;
      try { body = await res.json(); } catch(e){ /* not JSON */ }
      throw (body && body.error) || ("HTTP " + res.status);
    }
    await readEvents(res, apply, primary.signal);
    if (pending.pending){ await resume(); if (pending.pending && lost) apply(lost); }
  } catch(e){ if (pending.pending) Object.assign(pending, {pending:false, reply:"Error: "+e}); }
  clearInterval(watchdog);
  resumeCtl.abort();
  clearInterval(ticker);
  if (pending.pending) pending.pending = false;   // stream ended without a 'done'
  setChatRunning(false);
  syncChatLogs();
  tellWatchers({kind: "turn_end"});
  input.focus();
  // "Paused. Send a message to wake it." — this IS that message, and the turn
  // above already woke the container. Nothing else pulls /api/data again, so
  // without this the banner keeps saying "paused" while the reply sits in the
  // dock and every card on the page stays frozen on pre-pause data for the
  // life of the page. User-driven on purpose: no background header.
  if (paused) await refresh();
}
// The composer alone: Send, Enter, autogrow. Shared by the dashboard's dock
// (wireDock, below) and the embedded chat (embed.js), which has no dock to
// open or close.
function wireComposer(){
  const b = document.getElementById("dsend"), i = document.getElementById("dmsg");
  if (b) b.onclick = () => chatRunning ? stopChat() : sendChat(i);
  // Enter sends; Shift+Enter is a real newline now that this is a textarea.
  // preventDefault stops the sending keystroke also inserting that newline.
  // An Enter that commits a composition (dictation, IME) is the browser's.
  // An Enter while a reply is still coming waits for it (decision 0223).
  if (i) i.onkeydown = e => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Enter" && !e.shiftKey){ e.preventDefault(); chatRunning ? dockWait(i, true) : sendChat(i); }
  };
  if (i) i.oninput = () => { autogrow(i); if (dockQueued && !i.value.trim()) dockWait(i, false); };
}
const DOCK_WAITING = "Waiting: a reply is still coming. This sends when it ends.";
let dockQueued = false, dockPlaceholder = null;
function dockWait(i, on){
  if (dockPlaceholder === null) dockPlaceholder = i.placeholder || "";
  dockQueued = on;
  i.title = on ? DOCK_WAITING : "";
  i.placeholder = on ? DOCK_WAITING : dockPlaceholder;
}
// sendChat tells turn_end after setChatRunning(false), so this may send at once.
turnWatchers.push(ev => {
  const i = document.getElementById("dmsg");
  if (ev.kind !== "turn_end" || !dockQueued || !i || chatRunning) return;
  dockWait(i, false);
  if (i.value.trim()) sendChat(i);
});
function wireDock(){
  wireComposer();
  const close = document.getElementById("dock-close"), reopen = document.getElementById("dock-reopen");
  const setClosed = v => { document.body.classList.toggle("dock-closed", v); localStorage.setItem("dockClosed", v?"1":"0"); };
  if (close) close.onclick = () => setClosed(true);
  if (reopen) reopen.onclick = () => setClosed(false);
  const saved = localStorage.getItem("dockClosed");
  setClosed(saved === null ? window.innerWidth < 1180 : saved === "1");
  syncChatLogs();
}

