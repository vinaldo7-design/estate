// estate dashboard — subtab/db helpers, SQL console, Memory/Tools sub-views, VIEWS.
// Split out of app.js: classic <script>, shared global scope (no build
// step, no modules). Load order + rules: static/README.md.

// --- sub-tabs: keep long pages short by splitting them into hash-routed tabs
// (#memory/semantic, #database/facts). Each tab is a plain link, so it's
// bookmarkable and the architecture cards can deep-link straight to one.
function subtabBar(view, tabs, active){
  return uiTabs(tabs.map(([key,label,n]) =>
    ({label: esc(label), href: `#${view}/${key}`, on: key===active, count: n})));
}

// A raw SQLite table, scrollable, with the column names AS the sticky headers
// so the schema lines up over its data instead of floating above it.
function dbTable(t){
  if (!t.sample.length) return uiCard(`<span class="empty">empty — no rows yet</span>`);
  const cols = t.columns.map(c => `${esc(c)}${
    t.types&&t.types[c]?`<small>${esc(t.types[c].toLowerCase())}</small>`:""}`);
  const rows = t.sample.map(r => t.columns.map(c =>
    `<span class="dbcell">${esc(String(r[c]??"").slice(0,120))}</span>`));
  return `<div class="scrolly">${uiTable(cols, rows)}</div>
    <div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">showing ${t.sample.length} of ${t.count} row${t.count===1?"":"s"} (newest first)</div>`;
}
const DB_DESC = {
  calendar_events: "events the create_event tool wrote (the flagship task)",
  facts: "semantic memory — durable facts (Memory ▸ Your file)",
  episodes: "episodic memory — dated summaries (Memory ▸ Episodic)",
  chat_log: "every message, tagged by session_id — consolidation reads from here",
};
const QUERY_EXAMPLES = [
  "SELECT role, content FROM chat_log ORDER BY id DESC LIMIT 10",
  "SELECT subject, content FROM facts",
  "SELECT session_id, COUNT(*) FROM chat_log GROUP BY session_id",
];
function dbQueryView(){
  return `<div class="meta" style="margin-bottom:var(--space-2)">A read-only SQL console over <code>state.db</code>
      (the Supabase-editor idea, scoped down). Only <code>SELECT</code> runs — the file is opened read-only,
      so nothing here can change your data.</div>
    <textarea class="sqlbox" id="sqlbox" spellcheck="false" onfocus="markEditing()" oninput="markEditing()">${esc(QUERY_EXAMPLES[0])}</textarea>
    <div style="margin:var(--space-2) 0">${uiButton("Run", {level: "primary", onclick: "runQuery()"})}
      <span class="meta" style="margin-left:var(--space-3)">try: ${QUERY_EXAMPLES.map(q=>`<span class="qexample" onclick="qFill(this.textContent)">${esc(q)}</span>`).join(" &nbsp; ")}</span></div>
    <div id="qout"></div>`;
}

// --- read-only SQL console (item: "a simple query editor like Supabase")
function qFill(sql){ const b=document.getElementById("sqlbox"); if(b){ b.value=sql; runQuery(); } }
async function runQuery(){
  editing = true;   // keep the 5s refresh from wiping the query + results
  const sql = (document.getElementById("sqlbox")||{}).value || "";
  const out = document.getElementById("qout");
  out.innerHTML = `<div class="meta">running…</div>`;
  const r = await postJSON("/api/query", {sql});
  if (r.error){ out.innerHTML = uiCard(`<span class="empty" style="color:var(--bad)">${esc(r.error)}</span>`); return; }
  if (!r.rows.length){ out.innerHTML = uiCard(`<span class="empty">0 rows</span>`); return; }
  out.innerHTML = `<div class="scrolly">${uiTable(r.columns.map(esc),
    r.rows.map(row => row.map(v => `<span class="dbcell">${esc(String(v).slice(0,120))}</span>`)))}</div>
    <div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">${r.rows.length} row(s)</div>`;
}

// --- Memory sub-tabs. Memory is the friendly, per-pillar view of what persists;
// the Data tab shows the SAME rows as raw SQLite tables (see the explainer).
function memOverview(d){
  const s = d.stats;
  const pillars = [
    ["Semantic","semantic",d.facts.length+" facts","durable, distilled facts about you and your people"],
    ["Episodic","episodic",d.episodes.length+" episodes","one dated summary per consolidation — stays small on purpose"],
    ["Procedural","skills",d.skills.length+" skills","SKILL.md files loaded only when relevant — how to act"],
  ].map(([t,sub,n,desc]) => uiCard(`<span>${desc}</span>`,
      {title: t, action: uiLink(n, `#memory/${sub}`), cls: "box"})).join("");
  return uiNotice("note", `<b>Memory vs Database — two views of one file.</b>
      <div class="r">This tab is the curated, per-pillar view of what Alfred remembers. The
      ${uiLink("Database tab", "#database")} shows the exact same
      thing as raw SQLite tables (plus the FTS5 keyword index). Same
      <code>.estate/state.db</code> — different altitude.
      <br><br>Some assistants (Hermes) keep memory as a single <code>MEMORY.md</code> file. Alfred keeps
      the queryable source in <code>state.db</code> (facts + episodes, FTS5-searchable) <b>and</b> writes a
      human-readable ${reveal("MEMORY.md","MEMORY.md")} mirror after every turn — so you get both: a real file
      you can open, backed by a sturdy database.</div>`) + `
    <h2>The three pillars</h2>
    <div class="tiles" style="grid-template-columns:repeat(auto-fill,minmax(220px,1fr))">${pillars}</div>
    ${memSizes(d.memory_sizes)}
    <h2>Retrieval gate — does this turn even need memory?</h2>${gateSplit(s)}
    <div class="meta" style="margin-top:var(--space-2)">A cheap model decides <b>if</b> a turn needs memory at all, before any lookup —
      this is memory <i>retrieval</i>, the hero decision. (The Observability page charts the same skip/retrieve
      numbers as an operational metric; the decision itself is memory's.)</div>
    <div class="meta" style="margin-top:var(--space-3)">Files: ${reveal("state.db","state.db")} · ${reveal("MEMORY.md","MEMORY.md")} · ${reveal("SOUL.md","SOUL.md")} · ${reveal("skills","skills/")}</div>`;
}
// Decision 0020: rows and bytes per store, and the rows each gained in each
// of the last four weeks. Read only: nothing here deletes.
function memSizes(z){
  if (!z) return "";
  const kb = n => n >= 1024 ? `${(n / 1024).toFixed(1)} KB` : `${n} B`;
  const stores = uiTable(["store", "rows", "text"], (z.stores || []).map(s => [
    `<code>${esc(s.name)}</code>`,
    `${s.rows}${s.closed ? ` <span class="meta">(${s.closed} closed, kept as history)</span>` : ""}`,
    kb(s.bytes)]));
  const weeks = uiTable(["week", "facts", "episodes", "chat_log"], (z.weekly || []).map(w => [
    `<span class="meta">${esc(w.from)} to ${esc(w.until)}</span>`, `+${w.facts}`, `+${w.episodes}`, `+${w.chat_log}`]));
  return `<h2>Size</h2><div class="meta" style="margin-bottom:var(--space-2)">state.db is ${kb(z.file_bytes || 0)}.
    Nothing is deleted to keep it small.</div>${stores}<h2>Growth by week</h2>${weeks}`;
}
function memSemantic(d){
  let h = `<div class="meta" style="margin-bottom:var(--space-3)">Everything Alfred knows about you and your people, by topic,
    with where each fact came from. Confirm, correct or forget any of them; changes are live next turn.</div>`;
  // Decision 0021: facts that wait for you. Only third-party text said them,
  // or they contradict a fact you confirmed. None is used until you confirm.
  const waiting = d.pending_facts || [];
  if (waiting.length){
    h += `<h2>Waiting for you</h2><div class="meta" style="margin-bottom:var(--space-2)">
      Alfred does not use these until you confirm them. Reject keeps the row, marked rejected.</div>`;
    h += uiTable(["subject", "fact", "why it waits", ""], waiting.map(p => [
      `<code>${esc(p.subject)}</code>`, esc(p.content),
      `<span class="meta">${p.reason === "contradicts"
        ? `it would replace a fact you confirmed: ${esc(p.contradicts_content || "")}`
        : `only ${esc(p.origin || "third-party")} text says it`}</span>`,
      `<span style="white-space:nowrap">${uiButton("confirm", {level: "tertiary", size: "sm", onclick: `pendingFact('confirm',${p.id})`})} · ${uiButton("reject", {level: "tertiary", size: "sm", danger: true, onclick: `pendingFact('reject',${p.id})`})}</span>`]));
  }
  // Decision 0056: every open fact by topic, with where it came from. Confirm,
  // correct (a new fact replaces it) and forget (it is closed, never deleted).
  // correctFact (memory.js) finds the row #fact-N, swaps its .fc for a
  // textarea and its last cell for save/cancel, so the row carries the id.
  const topics = d.your_file || [];
  if (!topics.length) h += uiCard(`<span class="empty">no facts yet</span>`);
  for (const t of topics){
    h += `<h2><code>${esc(t.topic)}</code> <span class="meta">${t.facts.length}</span></h2>`;
    h += uiTable(["fact", "where it came from", ""], t.facts.map(f => ({id: `fact-${f.id}`, cells: [
      `<span class="fc">${esc(f.content)}</span>`,
      `<span class="meta">${factWhence(f)}</span>`,
      `<span style="white-space:nowrap">${f.confirmed ? "" : uiButton("confirm", {level: "tertiary", size: "sm", onclick: `confirmFact(${f.id})`}) + " · "}${uiButton("correct", {level: "tertiary", size: "sm", onclick: `correctFact(${f.id})`})} · ${uiButton("forget", {level: "tertiary", size: "sm", danger: true, onclick: `forgetFact(${f.id})`})}</span>`,
    ]})));
  }
  // Decision 0020: a fact that changed is closed, not deleted. Its old
  // versions are listed here, each with the dates it held and its successor.
  const past = d.fact_history || [];
  if (past.length){
    h += `<h2>History: facts that changed or were forgotten</h2><div class="meta" style="margin-bottom:var(--space-2)">
      Closed facts are kept and never searched. Each names the fact that replaced it, if any.</div>`;
    h += uiTable(["subject", "old fact", "held", "replaced by"], past.map(f => [
      `<code>${esc(f.subject)}</code>`, esc(f.content),
      `<span class="meta">${esc(f.valid_from || "?")} to ${esc(f.valid_to || "?")}</span>`,
      `<span class="meta">${f.superseded_by == null ? "forgotten" : `fact ${esc(String(f.superseded_by))}`}</span>`,
    ]));
  }
  return h;
}
// Decision 0056: who said a fact, someone else's text it came from, whether
// the owner confirmed it, when it was learnt, and its episodes by date and channel.
// Decision 0087: then the sentence it came from, when and where it was said,
// who said it, its known end and the versions it replaced. "His words" only
// when the owner said it: a quote from mail, the web or an unknown speaker
// is a source sentence, never his. Every part leaves through esc.
function factWhence(f){
  const who = {user: "you told Alfred", "owner-confirmed": "you confirmed it",
    "owner-corrected": "you corrected it", consolidation: "from a conversation"}[f.source] || f.source;
  const parts = [who];
  if (f.origin) parts.push(`from ${f.origin}`);
  if (f.confirmed) parts.push("confirmed");
  if (f.learnt) parts.push(String(f.learnt).slice(0, 10));
  for (const e of f.episodes || []) parts.push(`episode ${e.id}, ${e.happened_at}${e.channel ? ", " + e.channel : ""}`);
  const day = v => String(v || "").slice(0, 10);
  if (!f.quote) parts.push("No source sentence kept");
  else parts.push(`${f.said_by === "owner" ? "His words" : "Source sentence"}: "${f.quote}"`);
  if (f.said_at || f.said_where){
    const place = {chat: "in chat", mail: "in mail", call: "on a call", told: "told directly"}[f.said_where]
      || (f.said_where ? `from ${f.said_where}` : "");
    parts.push(["Said", day(f.said_at), place].filter(Boolean).join(" "));
  }
  if (f.said_by === "owner") parts.push("He said it");
  else if (f.said_by === "inferred") parts.push("Inferred");
  else if (f.quote) parts.push("Speaker not known");
  if (f.ends_at) parts.push(`${f.ended ? "Ended" : "Ends"} ${day(f.ends_at)}`);
  const older = f.history || [];
  if (older.length) parts.push("Replaced: " + older.map(o =>
    `"${o.content}"${o.valid_to ? ` (retired ${day(o.valid_to)})` : ""}`).join(", "));
  return parts.map(esc).join(" · ");
}
function memEpisodic(d){
  const src = d.episodes_source || "sqlite";
  let h = `<div class="meta" style="margin-bottom:var(--space-2)">backend: ${uiBadge(esc(src), "value")}</div>`;
  if (d.episodes_error) h += uiCard(`<span class="empty">Could not read episodes from Notion: ${esc(d.episodes_error)}</span>`);
  h += uiNotice("note", `<b>Why is this small?</b> <span class="r">Episodic memory holds one <i>distilled</i> summary per
    consolidation, not every message. The raw, blow-by-blow conversation lives in the
    ${uiLink("<code>chat_log</code> table", "#database/chat_log")}
    (the big one) on the Database tab — episodes are its highlights.</span>`);
  h += uiTable(["date","episode",""], d.episodes.map(e => [
    `<span class="meta">${esc(e.happened_at)}</span>`, esc(e.summary),
    uiButton("delete", {level: "tertiary", size: "sm", danger: true, onclick: `delMem('delete_episode','${e.id}')`}),
  ]), {empty: "no episodes yet"});
  return h;
}
function memSkills(d){
  let h = `<div class="meta" style="margin-bottom:var(--space-3)">Procedural memory — markdown instructions loaded
    only when a message matches. Add your own three ways: teach Alfred in chat (it calls
    <code>create_skill</code>), edit a skill below, or drop a <code>SKILL.md</code> into ${reveal("skills","the skills folder")}.</div>`;
  h += d.skills.map((sk,i) => {
    const full = `---
name: ${sk.name}
description: ${sk.description}
---

${sk.body}`;
    return uiCard(`
      <div class="u"><code>${esc(sk.name)}</code> <span class="meta" style="font-weight:400">· ${esc(sk.description)}</span>
        <span style="margin-left:calc(var(--spacing) * 1.5)">${uiBadge(sk.editable?"home":"built-in")}</span></div>
      <textarea class="editor" id="sk-${i}" style="min-height:150px;margin-top:var(--space-2)" data-path="${esc(sk.path)}"
        oninput="dirty('sksave-${i}')" onfocus="markEditing()">${esc(full)}</textarea>
      <div style="margin-top:var(--space-2)">${uiButton("Save SKILL.md", {level: "primary", onclick: `saveSkill(${i})`, attrs: `id="sksave-${i}" disabled`})}
        <span class="meta" id="skmsg-${i}" style="margin-left:var(--space-2)">${esc(sk.rel)}</span></div>`);
  }).join("") || uiCard(`<span class="empty">no skills loaded</span>`);
  return h;
}
function memSoul(d){
  return `<div class="meta" style="margin-bottom:var(--space-3)">SOUL.md is Alfred's persona — the system prompt it
    loads every turn. Editing it changes who your Alfred is. Changes are live next turn.</div>
    ${uiCard(`<textarea id="soul" class="editor" style="min-height:260px"
      oninput="dirty('soul-save')" onfocus="markEditing()">${esc(d.soul||"")}</textarea>
    <div style="margin-top:var(--space-2)">${uiButton("Save SOUL.md", {level: "primary", onclick: "saveSoul()", attrs: 'id="soul-save" disabled'})}
      <span class="meta" id="soul-msg" style="margin-left:var(--space-2)"></span></div>`)}
    <div class="meta" style="margin-top:var(--space-2)">${reveal("SOUL.md","open SOUL.md in your editor")}</div>`;
}
function memConsolidation(d){
  const distilled = d.facts.filter(f => f.source==="consolidation");
  // decision 0021: the same consolidate_trigger the overview's Consolidation box reads
  const when = d.consolidate_trigger === "count"
    ? `Every ${d.consolidate_every} exchanges`
    : "When a conversation is worth keeping (by importance, after a quiet spell, or at the backstop)";
  let h = uiCard(`<b>How it works.</b> <span class="r prose">${when},
    a cheap model reads the unconsolidated ${"<code>chat_log</code>"} and distills it into durable
    <b>facts</b> (semantic) plus one <b>episode</b> (episodic). Batching keeps it cheap and gives the
    summarizer enough context to pick what's worth keeping.</span>`);
  h += `<div style="margin-top:var(--space-3)">${uiStatBand([
    {label:"messages queued", value:d.chat_pending},
    d.consolidate_trigger === "count"
      ? {label:"trigger threshold", value:d.consolidate_every*2}
      : {label:"importance to reach", value:d.importance_threshold},
    {label:"facts from consolidation", value:distilled.length},
    {label:"episodes total", value:d.episodes.length},
  ])}</div>`;
  h += `<h2>Facts it distilled</h2>`;
  h += table(["subject","fact","when"], distilled.map(f =>
    `<tr><td><code>${esc(f.subject)}</code></td><td>${esc(f.content)}</td><td class="meta">${esc((f.created_at||"").slice(0,10))}</td></tr>`));
  h += `<div class="meta" style="margin-top:var(--space-2)">This is a memory operation, shown here. Each run is also
    ${uiLink("traced", "#observability/turns")} (Observability) and can be scored by the judge evals.</div>`;
  return h;
}

// Tools ▸ Results: the artifacts tool calls produced (kept distinct from the
// tools themselves — the old tab conflated capability with output).
function toolsResults(d){
  let h = `<div class="meta" style="margin-bottom:var(--space-2)">What tool calls actually wrote. These are results, not the tools.</div>`;
  h += `<h2>Calendar events <span class="meta" style="font-weight:400">· from create_event</span></h2>`;
  h += table(["event","start","end","with"], d.calendar.map(e =>
    `<tr><td>${esc(e.title)}</td><td class="meta">${esc(e.start)}</td><td class="meta">${esc(e.end)}</td><td>${esc(e.attendees)}</td></tr>`));
  h += `<div class="meta" style="margin-bottom:var(--space-4)">also written to <code>calendar.ics</code> — ${reveal("calendar.ics","reveal calendar.ics in Finder")} (double-click to import into Calendar.app)</div>`;
  h += `<h2>Outbox — drafted messages <span style="font-weight:400;text-transform:none;letter-spacing:0">· ${reveal("outbox","open the outbox folder")}</span></h2>`;
  h += d.outbox.length ? d.outbox.map(o => uiCard(`<span class="u">${esc(o.name)}</span><div class="r">${esc(o.text)}</div>`)).join("")
                       : uiCard(`<span class="empty">no drafted messages</span>`);
  return h;
}
// Tools ▸ MCP: external connectors. Shows live status + a copy-paste config so
// anyone can plug in their own server (scalable, not a one-off).
function toolsMCP(t){
  const m = t.mcp;
  let h = uiNotice(m.live ? "ok" : "note", `<b>Model Context Protocol${m.live?" — connected":m.configured?" — configured":" — not set up"}.</b>
    <div class="r">MCP lets Alfred borrow tools from any external server (files, GitHub, a database, …),
    namespaced <code>&lt;server&gt;_&lt;tool&gt;</code>. ${m.configured
      ? `Configured servers: ${m.servers.map(s=>`<code>${esc(s)}</code>`).join(" ")}${m.live?"":" — start a chat to connect them."}`
      : "None configured yet."}</div>`);
  h += `<h2>Connect one (30 seconds)</h2>` + uiCard(`
    <div class="meta">1 — install the extra: <code>pip install -e '.[mcp]'</code></div>
    <div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">2 — create ${reveal("","the .estate folder")}<code>/mcp.json</code>:</div>
    <pre style="font-family:var(--face-mono);font-size:var(--text-xs);color:var(--text-muted);white-space:pre-wrap;margin-top:var(--space-2)">{"servers": [
  {"name": "fs", "command": "npx",
   "args": ["-y", "@modelcontextprotocol/server-filesystem", "${esc(D&&D.home||"")}"]}
]}</pre>
    <div class="meta" style="margin-top:var(--space-2)">3 — restart the dashboard. The server's tools appear above under
      ${uiLink("Available ▸ MCP servers", "#tools/available")}, callable in chat.</div>`);
  h += `<div class="meta" style="margin-top:var(--space-3)">The same pattern scales: any MCP server (yours or a vendor's)
    plugs in the same way — no code changes to Alfred. Skills work the same way — drop a <code>SKILL.md</code>
    in ${reveal("skills","skills/")}.</div>`;
  return h;
}

function connectionField(key, field, prefix="connection"){
  const id = `${prefix}-${key}-${field.name}`;
  const label = `${esc(field.label)}${field.required?" *":""}`;
  const help = field.help ? `<div class="conn-field-help">${esc(field.help)}</div>` : "";
  if (field.kind === "bool") return `<div class="conn-field">
    <label class="conn-check" for="${id}"><input id="${id}" data-field="${esc(field.name)}" type="checkbox" ${field.value?"checked":""}>
      <span>${label}</span></label>${help}</div>`;
  if (field.kind === "choice") return `<div class="conn-field"><label class="fld" for="${id}"><span>${label}</span>
    <select id="${id}" data-field="${esc(field.name)}">${field.options.map(o=>`<option value="${esc(o)}" ${o===field.value?"selected":""}>${esc(o)}</option>`).join("")}</select>
    </label>${help}</div>`;
  const configured = field.secret && field.configured
    ? ` ${uiBadge("set ····"+esc(field.last4), "ok")}` : "";
  const clear = field.secret && field.configured
    ? `<label class="conn-clear"><input type="checkbox" data-clear="${esc(field.name)}"> Clear saved value</label>` : "";
  return `<div class="conn-field"><label class="fld" for="${id}"><span>${label}${configured}</span>
    <input id="${id}" data-field="${esc(field.name)}" type="${field.secret?"password":"text"}"
      value="${field.secret?"":esc(field.value)}" placeholder="${field.secret?(field.configured?"Blank keeps the saved value":"Not configured"):""}">
    </label>${clear}${help}</div>`;
}
async function saveConnection(key, force){
  const modal = document.querySelector(`dialog [data-connection="${key}"]`), values = {}, clear = [];
  if (!modal) return;
  modal.querySelectorAll("[data-field]").forEach(el => values[el.dataset.field] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value);
  modal.querySelectorAll("[data-clear]").forEach(el => { if (el.checked) clear.push(el.dataset.clear); });
  const msg = document.getElementById(`connection-msg-${key}`);
  msg.textContent = force ? "saving without a successful test…" : "saving…";
  const r = await postJSON("/api/connections", {key, values, clear, force:!!force});
  if (!r.ok && r.can_force) {
    msg.innerHTML = `${esc(r.error)} ${uiButton("Save anyway", {level: "secondary", cls: "conn-force", onclick: `saveConnection('${esc(key)}',true)`})}`;
  } else if (!r.ok) {
    msg.textContent = r.error || "failed";
  } else {
    closeConnectionModal();
    await refresh();
  }
}
async function testConnection(key){
  const msg = document.getElementById(`connection-msg-${key}`);
  if (msg) msg.textContent = "testing…";
  const r = await postJSON("/api/connections/test", {key});
  if (!r.status) {
    if (msg) msg.textContent = r.error || "failed";
    return;
  }
  const display = connectionStatusDisplay(r.status);
  const status = document.getElementById("connection-modal-status");
  if (status) {
    status.className = `connstatus ${display.className}`;
    status.innerHTML = `<span class="conndot"></span>${esc(display.label)}`;
  }
  const detail = document.getElementById("connection-modal-status-detail");
  if (detail) detail.textContent = r.status.message || "";
  const checked = document.getElementById("connection-modal-checked");
  if (checked) checked.textContent = r.status.checked_at ? `Last checked ${r.status.checked_at}` : "";
  if (msg) msg.textContent = r.status.message || display.label;
  await refresh();
}

const CONNECTION_GROUPS = ["Channels", "Productivity", "Memory", "Tools", "Safety"];
// "Memory", not "Storage". The registry already calls this group "Memory &
// Storage"; the display map was dropping the half that says what these
// actually are. Notion is the episodic store — not generic storage — and
// Memory is one of the four pillars the rest of the dashboard is organised
// around.
const CONNECTION_GROUP_MAP = {
  "Channels": "Channels",
  "Calendar & Productivity": "Productivity",
  "Memory & Storage": "Memory",
  "Search & Observability": "Tools",
  "Safety": "Safety",
};

function connectionDisplayGroup(item){
  if (item.key === "apple_tools") return "Tools";
  return CONNECTION_GROUP_MAP[item.group] || "Tools";
}

function connectionStatusDisplay(status){
  const state = (status && status.state) || "not_configured";
  if (state === "connected") return {label:"connected", className:"connected"};
  if (state === "error") return {label:"error", className:"error"};
  // "configured" means every required field is filled and the extra is
  // installed — it just hasn't been probed. That is not a warning, so it must
  // not wear the amber "needs setup" pill: this state covers most of a working
  // setup on first visit, and colouring it like a problem told every new user
  // their Discord, Notion and Tavily needed fixing when they were fine.
  if (state === "configured") return {label:"configured · not tested", className:"configured"};
  if (state === "installed_but_unconfigured") return {label:"needs setup", className:"needs-setup"};
  return {label:"not configured", className:"not-configured"};
}

function connectionCard(item){
  const display = connectionStatusDisplay(item.status);
  const action = item.status && item.status.state !== "not_configured" ? "Edit" : "Configure";
  // Say WHY on the card. "needs setup" covers two unrelated fixes — a missing
  // value ("missing NOTION_TOKEN") and a missing package ("missing notion
  // extra", which wants a pip install, not a key) — and the reason used to be
  // hidden until you opened the modal. The message repeats the label for
  // connected/configured, so only show it where it adds something.
  const why = (item.status && item.status.message
    && (item.status.state === "installed_but_unconfigured" || item.status.state === "error"))
    ? `<div class="connwhy">${esc(item.status.message)}</div>` : "";
  return uiCard(`
    <img class="provlogo connlogo" src="/static/logos/connections/${esc(item.key)}.svg" alt="">
    <div class="connstatus ${display.className}"><span class="conndot"></span>${esc(display.label)}</div>
    ${why}
    <div class="conndesc">${esc(item.what)}</div>
    <div class="provactions connactions">
      ${uiButton(action, {level: "secondary", onclick: `openConnectionModal('${esc(item.key)}')`})}
    </div>`, {title: esc(item.name), cls: "provcard conncard"});
}

// MCP servers that sign in on their own page (spec 007 E: treg). They are not
// .env fields, so they are not in the registry and have no modal: the card
// says where the server stands, and Connect sends `/connect <key>` through the
// chat dock, the same door as typing it. The reply lands in the dock.
const MCP_STATE_DISPLAY = {
  connected: {label:"connected", className:"connected"},
  not_signed_in: {label:"not signed in", className:"needs-setup"},
  not_added: {label:"not added", className:"not-configured"},
};

// Spec 014: a card that can take a key of the person's own (`configurable`:
// treg through the hosted relay, or with a key already set) offers Configure,
// which opens the registry row of the same key in the connection dialog. The
// detail line says who pays, and never names an environment variable on hosted.
function mcpConnectionCard(item){
  const display = MCP_STATE_DISPLAY[item.state] || MCP_STATE_DISPLAY.not_added;
  const why = item.detail ? `<div class="connwhy">${esc(item.detail)}</div>` : "";
  const button = item.configurable
    ? uiButton("Configure", {level: "secondary", onclick: `openConnectionModal('${esc(item.key)}')`})
    : item.state === "connected" ? ""
    : uiButton("Connect", {level: "secondary", onclick: `connectInChat('${esc(item.key)}')`});
  const action = button ? `<div class="provactions connactions">${button}</div>` : "";
  return uiCard(`
    <img class="provlogo connlogo" src="/static/logos/connections/${esc(item.key)}.svg" alt="">
    <div class="connstatus ${display.className}"><span class="conndot"></span>${esc(display.label)}</div>
    ${why}
    <div class="conndesc">${esc(item.what)}</div>
    ${action}`, {title: esc(item.name), cls: "provcard conncard"});
}

function connectInChat(key){
  const input = document.getElementById("dmsg");
  if (!input) return;
  document.body.classList.remove("dock-closed");
  input.value = `/connect ${key}`;
  sendChat(input);
}

function connectionsGrid(items, mcpItems = []){
  const grouped = Object.fromEntries(CONNECTION_GROUPS.map(group => [group, []]));
  // A registry row that an MCP card stands for (treg's key) is drawn once, as
  // that MCP card; its dialog is still the registry row's.
  const drawnAsMcp = new Set(mcpItems.map(item => item.key));
  items.filter(item => !drawnAsMcp.has(item.key))
    .forEach(item => grouped[connectionDisplayGroup(item)].push(connectionCard(item)));
  mcpItems.forEach(item => grouped[connectionDisplayGroup(item)].push(mcpConnectionCard(item)));
  return CONNECTION_GROUPS.map(group => `<section class="connsection">
    <h2>${group}</h2>
    <div class="provgrid conngrid">${grouped[group].join("")}</div>
  </section>`).join("");
}

// The connection dialog. openDialog (ui.js) owns the <dialog>: Escape and a
// click on the scrim close it natively, and onClose tidies up however it closed.
function openConnectionModal(key){
  const item = ((D && D.connections) || []).find(connection => connection.key === key);
  if (!item) return;
  markEditing();
  const display = connectionStatusDisplay(item.status);
  const status = item.status || {};
  const fields = item.fields.map(field => connectionField(item.key, field)).join("");
  const setup = (item.install_command || item.setup_url) ? uiNotice("note", `
        ${item.install_command?`<code>${esc(item.install_command)}</code>`:""}
        ${item.setup_url?`<a href="${esc(item.setup_url)}" target="_blank" rel="noopener noreferrer">Setup guide ↗</a>`:""}`) : "";
  const d = openDialog(`<div data-connection="${esc(item.key)}">
      <header class="connmodal-head">
        <img class="provlogo connlogo" src="/static/logos/connections/${esc(item.key)}.svg" alt="">
        <div class="connmodal-title">
          <h3 id="connection-modal-title">${esc(item.name)}</h3>
          <div class="connstatus ${display.className}" id="connection-modal-status"><span class="conndot"></span>${esc(display.label)}</div>
        </div>
        ${uiButton("Close", {level: "tertiary", size: "sm", cls: "connmodal-close", onclick: "closeConnectionModal()", attrs: 'aria-label="Close"'})}
      </header>
      <p class="conndesc connmodal-desc">${esc(item.what)}</p>
      <div class="connmodal-meta">
        <span id="connection-modal-status-detail">${esc(status.message || "")}</span>
        <span id="connection-modal-checked">${status.checked_at?`Last checked ${esc(status.checked_at)}`:""}</span>
      </div>
      ${setup}
      <div class="connection-fields">${fields}</div>
      <div class="dialog-foot">
        <span class="connmodal-message" id="connection-msg-${esc(item.key)}" aria-live="polite"></span>
        ${uiButton("Save", {level: "primary", onclick: `saveConnection('${esc(item.key)}')`})}
        ${uiButton("Test connection", {level: "secondary", onclick: `testConnection('${esc(item.key)}')`})}
      </div>
    </div>`, {label: item.name, onClose: () => {
      editing = false;
      if (activeView === "connections") render();
    }});
  // openDialog focuses the first control, which is Close; start on a field instead.
  d.querySelector(".connection-fields input, .connection-fields select")?.focus();
}

function closeConnectionModal(){
  closeDialog();
}

const VIEWS = {
  models(d){
    // Provider card grid (logo / status dot / edit / enable-disable). Editing
    // happens in a modal opened from a card; both live in js/models.js.
    return modelsGrid(d);
  },
  connections(d){
    const items = d.connections || [], mcpItems = d.mcp_connections || [];
    return items.length || mcpItems.length ? connectionsGrid(items, mcpItems)
      : uiCard(`<span class="empty">No integrations registered.</span>`);
  },
  // Gateway: ONE unified conversation across every channel (dashboard, discord,
  // whatsapp, voice, cli) — the same loop + memory answer all of them. Each message is
  // tagged with where it came in, Hermes-style. You type in the dock on the right.
  // Gateway = an INBOX of conversations (like Slack/Intercom): one row per
  // conversation, tagged with its channel(s). Click one to open it in the chat
  // dock (the active thread). No longer a flat stream that duplicates the dock.
  gateway(d){
    const sessions = d.sessions || [];
    let h = `<div class="meta" style="margin-bottom:var(--space-3)">Every conversation across every channel —
      web, Discord, WhatsApp, voice, terminal — answered by the same brain. Click one to open it in the
      chat dock &rarr;. This is the inbox; the dock is the open thread.</div>`;
    if (!sessions.length)
      return h + uiCard(`<span class="empty">no conversations yet — say something in the chat dock &rarr;</span>`);
    h += sessions.map(s => uiRow(gwTags(s),
      `${esc(s.title||s.id)} <span class="meta" style="font-weight:400;white-space:nowrap">· ${sessionMeta(s)}</span>`,
      esc(s.last||""),
      {onclick: `openConversation('${esc(s.id)}')`, cls: s.id === SESSION ? "on" : ""})).join("");
    return h;
  },
  // Decision 0091: this was the Overview page. The Estate's Overview
  // (views/rooms.js) took #overview, and this page is Harness, at #harness.
  harness(d){
    const s = d.stats;
    const u = d.usage || {total_cost:0};
    // Decision 0022: today's tokens (in + out + cached) against ESTATE_DAILY_TOKENS
    const p = d.plan_usage || {used:0};
    // compact in the tile so it never runs into the next one; the full figure on hover
    const today = {label:"today", value:lgTokShort(p.used || 0) + " tokens",
      title:lgTok(p.used || 0) + " tokens today",
      sub: p.limit ? `of ${lgTok(p.limit)} a day${p.over ? ", passed" : ""}` : "no daily limit set",
      tone: p.over ? "bad" : ""};
    // Decision 0026: what today's plan turns would have cost on the API, each turn on hover
    const eqTurns = p.api_turns || [];
    const apiEq = {label:"API-eq. today", value:money(p.api_usd || 0),
      title:eqTurns.length ? "API-equivalent, est.\n" + eqTurns.map(x => `${String(x.ts || "").slice(11, 16)}  ${money(x.usd)}`).join("\n")
        : "No plan turns today",
      sub:`est., ${eqTurns.length} plan turn${eqTurns.length === 1 ? "" : "s"}`};
    return `${uiStatBand([
        {label:"spent", value:money(u.total_cost), sub:"all-time", tone:"ok"}, today, apiEq,
        {label:"avg turn", value:secs(s.latency_avg)},
        {label:"turns", value:s.turns}, {label:"tool calls", value:s.tool_calls},
        {label:"facts", value:d.facts.length}, {label:"events", value:d.calendar.length},
      ])}
    <h2>Retrieval gate — the hero decision</h2>${gateSplit(s)}
    <h2 style="margin-top:var(--space-6)">Architecture — click any box <span class="arch-status"></span></h2>
    ${archSVG(d)}
    <h2>Graph workflows — when a turn needs shape</h2>
    ${graphPanel(d)}
    <h2>Latest turn</h2>${d.turns.length?turnCard(d.turns[0]):uiCard('<span class="empty">no turns yet — talk to Alfred first</span>')}`;
  },
  loop(d){
    return d.turns.length ? d.turns.map(turnCard).join("") : uiCard(`<span class="empty">no turns yet</span>`);
  },
  // Graph workflows: the loop's sibling. The chart is rendered from the
  // engine's own describe() (served in d.graph.workflows) so it can never
  // show a shape the engine doesn't run. Nothing here is a mode switch —
  // the harness routes every message itself; this tab just tells the story.
  // Decision 0091: this was the Graph page. The Estate's Graph (views/wiring.js)
  // took #graph, and this page is Workflows, at #workflows.
  workflows(d){
    const g = d.graph || {enabled:false, workflows:[], stats:{quick:0, full:0}};
    let h = `<div class="meta" style="margin-bottom:var(--space-3)">The loop is one agent turn: the model picks tools until
      it stops. Some work has <b>shape</b> — steps that can run at the same time, and explicit "if this, go
      there" routing. A <b>graph workflow</b> makes that shape first-class: nodes (each does one job) connected
      by edges (what happens next). The loop did not change one line — the <code>full_agent</code> node below
      IS the same loop, running as one step. The harness routes every message itself — and workflows you
      can also call BY NAME from the chat box: type <code>/graphs</code> to see them.</div>`;
    if (!g.enabled)
      h += uiCard(`<b>Off</b> — every turn currently runs the classic loop.
        <div class="meta" style="margin-top:calc(var(--spacing) * 1.5)">Switch on <b>graph workflows</b> in
        ${uiLink("Behaviour", "#settings")}, or set
        <code>ESTATE_GRAPH_WORKFLOWS=1</code> in <code>.env</code>. Any failure anywhere fails open to the
        plain loop — this can never lose a reply, only save time and tokens.</div>`);
    // The two workflows are two different JOBS with different triggers, which is
    // the thing the page has to make obvious — otherwise two stacked charts read
    // like two options you pick between.
    const NOTE = {
      triage: `<b>Runs itself, on every message.</b> Gated by the graph-workflows flag.
        Solid arrows = always, dashed = the router's choice. <code>full_agent</code> is the
        ordinary loop running as one node — a graph does not replace the loop, it arranges calls to it.`,
      gather: `<b>Runs when you start it</b> — <code>make gather</code> or the button below — and
        ignores the flag entirely. The four scans have no dependencies on each other, so the engine
        runs them in ONE WAVE: together, not in turn. It proposes and never acts; the digest lands
        in the outbox for you to read.`,
    };
    (g.workflows || []).forEach(w => {
      if (!w) return;
      h += `<h2>${esc(w.name)} — live topology <span class="arch-status"></span></h2>`;
      const tot = g.stats.quick + g.stats.full;
      const extra = w.name === "triage" && tot
        ? ` · ${g.stats.quick} quick / ${g.stats.full} full so far` : "";
      h += uiCard(`${graphSVG(w)}
        <div class="meta" style="margin-top:var(--space-2)">${NOTE[w.name] || ""}${extra} ·
        drawn from the engine's own <code>describe()</code>, so this picture cannot drift from the code</div>`);
      if (w.name === "gather") h += graphRunPanel();
    });
    // Alfred's self-memory as its own cluster, drawn by views/alfred.js.
    h += lgSelfGraph();
    const gturns = (d.turns||[]).filter(t => t.graph && t.graph.route);
    h += `<h2>Graph turns</h2>`;
    h += gturns.length
      ? gturns.slice(0,20).map(t => uiCard(`
          <div class="u">${esc(t.user_message)}</div>
          <div class="meta" style="margin-top:var(--spacing)">${uiBadge(`graph · ${esc(t.graph.route)}`, t.graph.route==="quick" ? "neutral" : "value")}
            <span class="meta" style="margin:0">${esc(t.graph.reason||"")}</span></div>
          <div class="r">${renderMarkdown(t.reply||"")}</div>`)).join("")
      : uiCard(`<span class="empty">no graph turns yet — ${g.enabled
          ? 'say "thanks!" in the chat and watch it take the quick door'
          : "switch the flag on first"}</span>`);
    return h;
  },
  memory(d, sub){
    sub = sub || "overview";
    const tabs = [["overview","Overview"],["semantic","Your file",d.facts.length],
      ["episodic","Episodic",d.episodes.length],["skills","Skills",d.skills.length],
      ["soul","SOUL"],["consolidation","Consolidation",d.chat_pending]];
    let h = subtabBar("memory", tabs, sub);
    if (sub==="semantic") return h + memSemantic(d);
    if (sub==="episodic") return h + memEpisodic(d);
    if (sub==="skills") return h + memSkills(d);
    if (sub==="soul") return h + memSoul(d);
    if (sub==="consolidation") return h + memConsolidation(d);
    return h + memOverview(d);
  },
  settings(d){
    const st = d.settings || {providers:[]};
    return `<h2>Experimental tools</h2>${uiCard(`
      <div class="meta" style="margin-bottom:var(--space-2)">Opt in to local coding delegation for chat.</div>
      <label class="fld">Sub-agent delegation<select id="set-experimental" onfocus="markEditing()">
        <option value="" ${!st.experimental?"selected":""}>off</option>
        <option value="1" ${st.experimental?"selected":""}>on</option>
      </select></label>
      ${uiButton("Save", {level: "primary", onclick: "saveSettings()"})}<span class="meta" id="set-msg"></span>`)}
    <h2>Graph workflows</h2>${uiCard(`
      <div class="meta" style="margin-bottom:var(--space-2)">Off by default. When on, <b>every</b> message is triaged
        through a graph first: a small model classifies it while today's calendar loads in parallel — trivial
        messages get a fast small-model reply, real tasks run the exact same loop as a node. This flag governs
        the AUTOMATIC door only — workflows you call by name (<code>/gather</code>) run either way. Any
        failure fails open to the plain loop. Watch it live on the
        ${uiLink("Workflows", "#workflows")} page.</div>
      <label class="fld">Triage-first turns
        <select id="set-graph-workflows" onfocus="markEditing()">
          <option value="" ${!st.graph_workflows?"selected":""}>off — every turn runs the classic loop (default)</option>
          <option value="1" ${st.graph_workflows?"selected":""}>on — triage graph routes each message</option>
        </select></label>
      <div style="margin-top:var(--space-3)">${uiButton("Save &amp; switch", {level: "primary", onclick: "saveSettings()"})}
        <span class="meta" style="margin-left:var(--space-2)">rebuilds the agent in-process — no restart</span></div>
    `)}`;
  },
  tools(d, sub){
    const t = d.tools || {catalog:[], mcp:{configured:false,servers:[],live:false}, apple_on:false};
    sub = sub || "available";
    const tabs = [["available","Available",t.catalog.length],["results","Results"],
      ["mcp","MCP",t.mcp.servers.length||null]];
    let h = subtabBar("tools", tabs, sub);
    if (sub === "results") return h + toolsResults(d);
    if (sub === "mcp") return h + toolsMCP(t);
    // Available: what the agent CAN do (grouped by origin), not just what it did.
    h += `<div class="meta" style="margin-bottom:var(--space-3)">The capabilities the agent can call this turn.
      A tool is a name + description the model reads, a JSON schema, and a Python function — that's it.
      ${t.apple_on?"":"Apple tools are off (set <code>ESTATE_APPLE_TOOLS=1</code>). "}Connect more via
      ${uiLink("MCP", "#tools/mcp")}. Every tool's schema is sent on every model call:
      ${t.catalog.reduce((n, c) => n + (c.schema_tokens || 0), 0)} tokens in all, estimated.</div>`;
    const SRC = [["flagship","Flagship task — scheduling"],["web","Web search"],
      ["self-management","Self-management — it edits its own memory"],
      ["apple","Apple ecosystem"],["mcp","MCP servers"],["other","Other"]];
    SRC.forEach(([key,label]) => {
      const items = t.catalog.filter(c => c.source === key);
      if (!items.length) return;
      h += `<h2>${label}</h2>`;
      h += items.map(c => uiCard(`
        <div class="tn"><code>${esc(c.name)}</code> ${uiBadge(esc(key), key==="mcp" ? "ok" : "neutral")}</div>
        <div class="td">${esc(c.description)}</div>
        <div class="meta">schema ${Number(c.schema_tokens) || 0} tokens · description ${Number(c.description_chars) || 0} characters</div>`,
        {cls: "toolcard", size: "sm"})).join("");
    });
    // Roadmap: whiteboard boxes not wired in yet — set expectations, don't over-promise.
    if ((t.planned||[]).length){
      h += `<h2>Coming soon <span class="meta" style="font-weight:400">· on the architecture chart, not wired in yet (opt in with <code>ESTATE_EXPERIMENTAL=1</code>)</span></h2>`;
      h += t.planned.map(p => uiCard(`
        <div class="tn"><code>${esc(p.name)}</code> ${uiBadge(`soon · ${esc(p.box)}`)}</div>
        <div class="td">${esc(p.description)}</div>`, {cls: "toolcard toolcard-soon", size: "sm"})).join("");
    }
    return h;
  },
  database(d, sub){
    // The persistence layer itself — one SQLite file, real tables, FTS5 index.
    // "Data" in the nav (plainer than "state.db"), but we keep saying state.db
    // because that's literally the filename you can open.
    const db = d.db || {tables:[], all_tables:[], fts:[], size:0, path:""};
    const tables = db.tables || [];
    sub = sub || "overview";
    const tabs = [["overview","Overview"],
      ...tables.map(t => [t.name, t.name, t.count]),
      ["query","SQL console"]];
    let h = subtabBar("database", tabs, sub);
    if (sub === "query") return h + dbQueryView();
    if (sub !== "overview"){
      const t = tables.find(x => x.name === sub);
      if (!t) return h + uiCard(`<span class="empty">no such table</span>`);
      const notionNote = (t.name === "episodes" && d.episodes_source === "notion")
        ? `<div class="meta" style="margin-bottom:var(--space-2)">Episodes currently live in Notion — see
            ${uiLink("Memory ▸ Episodic", "#memory/episodic")}.
            The rows below are the old local copy in state.db.</div>` : "";
      return h + notionNote + `<div class="meta" style="margin-bottom:var(--space-2)">${DB_DESC[t.name]||""}</div>` + dbTable(t);
    }
    const kb = (db.size/1024).toFixed(1);
    h += uiNotice("note", `<b>Database vs Memory.</b> <span class="r">This is the raw persistence layer — the literal SQLite
      tables. The ${uiLink("Memory tab", "#memory")} is the friendly
      view of the same rows (facts, episodes, skills, persona). One file, two altitudes. Where Hermes
      uses a <code>MEMORY.md</code> file, Alfred uses these queryable tables — and mirrors them to a
      readable <code>MEMORY.md</code> too.</span>`);
    h += uiCard(`
      <div class="u" style="font-family:var(--face-mono);font-size:var(--text-xs);word-break:break-all">${esc(db.path)}</div>
      <div class="meta">${kb} KB on disk · SQLite + FTS5 · open it yourself: <code>sqlite3 .estate/state.db</code></div>
      <div class="meta" style="margin-top:var(--space-2)">${reveal("state.db","reveal state.db in Finder")} &nbsp;·&nbsp; ${reveal("","open the .estate folder")}</div>`);
    h += `<h2>Tables — click a tab above, or a row here</h2>`;
    h += table(["table","rows","what it holds"], tables.map(t =>
      `<tr><td>${uiLink(`<code>${esc(t.name)}</code>`, `#database/${esc(t.name)}`)}</td>
        <td><span class="lg-numcell">${t.count}</span></td><td class="meta">${DB_DESC[t.name]||""}</td></tr>`));
    h += `<h2>FTS5 — the keyword index</h2>` + uiCard(`The <code>*_fts</code> virtual tables (and their
      <code>*_fts_data</code>/<code>*_fts_idx</code> shadows) make memory searchable by keyword — no embeddings,
      no vector DB. This is the "keyword top-k" the retrieval gate queries.
      <div class="meta" style="margin-top:var(--space-2)">all ${db.all_tables.length} tables: ${db.all_tables.map(t=>`<code>${esc(t)}</code>`).join(" ")}</div>`);
    return h;
  },
};
