// estate dashboard v2: what every v2 view shares. Block types and their hues,
// the plain sentence behind each insertion rule, number formats, the cached
// fetch the views draw from, and the redraw guard main.js asks before it
// rebuilds a v2 page. Classic script, global scope; load order in index.html.

// Block types in prompt order. One hue each (--block-<type> in
// design/tokens.css), the same in every view.
const LG_TYPES = ["tools", "soul", "system_other", "fact", "episode", "skill", "brain",
                  "history", "user", "assistant_text", "tool_use", "tool_result"];
const LG_LABEL = {tools: "Tool schemas", soul: "Soul", system_other: "System text", fact: "Fact",
                  episode: "Episode", skill: "Skill", brain: "Brain page", history: "History",
                  user: "User message", assistant_text: "Assistant text", tool_use: "Tool call",
                  tool_result: "Tool result", thinking: "Thinking", text: "Text"};
const LG_SHORT = {tools: "tools", soul: "soul", system_other: "system", fact: "fact", episode: "episode",
                  skill: "skill", brain: "brain", history: "history", user: "user",
                  assistant_text: "assistant", tool_use: "call", tool_result: "result",
                  thinking: "thinking", text: "text"};
const LG_KIND = {loop: "Loop call", final: "Forced final answer", gate: "Retrieval gate",
                 consolidation: "Consolidation", triage: "Triage", quick: "Quick reply", report: "Report"};

// Why a block is in the prompt. Each entry names the code that inserted it
// (by) and says what that code does (why). These sentences were written from
// the code; nothing here is a model's account of itself.
const LG_RULES = {
  "tools.registered": {by: "ToolRegistry.schemas() in estate/tools/registry.py",
    why: "Every loop call sends the schema of every registered tool, so the model can ask for one."},
  "soul.always": {by: "Session.build_system in estate/runtime/session.py",
    why: "The soul file opens the system prompt on every turn. No condition decides it."},
  "system.clock": {by: "Session.build_system in estate/runtime/session.py",
    why: "The system prompt always carries the current date and time."},
  "system.estate": {by: "Session.build_system in estate/runtime/session.py",
    why: "The system prompt always carries the Estate note: who Alfred and Fox are and what they call each other (estate/runtime/roster.py)."},
  "system.model_line": {by: "Session.build_system in estate/runtime/session.py",
    why: "The system prompt always names the model and provider Alfred is running on."},
  "system.lookup_rule": {by: "Session.build_system in estate/runtime/session.py",
    why: "The system prompt always carries the rule that tells the model when to look something up."},
  "system.unavailable_tools": {by: "Session.build_system in estate/runtime/session.py",
    why: "Some tools are not set up on this machine, so the system prompt lists them and says never to call them."},
  "system.writing_style": {by: "Session.build_system in estate/runtime/session.py",
    why: "The message asks for a draft the owner will send, so how he writes, counted by estate style rebuild, was added (decision 0062)."},
  "gate.retrieve": {by: "Memory.gated_retrieve in estate/memory/__init__.py",
    why: "The retrieval gate answered yes for this message, so memory was searched and this hit was injected."},
  "skill.match": {by: "SkillLoader.match in estate/memory/procedural/loader.py",
    why: "The message shares enough words with this skill's name and description, so the skill's body was loaded."},
  "brain.read_first": {by: "_run_full_turn in estate/app.py",
    why: "A research skill matched, so the brain pages on the subject were put in front of the model first."},
  "history.window": {by: "session.history[-window:] in estate/app.py",
    why: "The last few messages of the conversation are re-sent on every turn."},
  "user.current": {by: "_run_full_turn in estate/app.py",
    why: "This is the message the turn answers."},
  "loop.assistant": {by: "run_loop in estate/loop/agent.py",
    why: "The model produced this on an earlier call of this turn, and the loop appended it to the conversation."},
  "loop.tool_result": {by: "run_loop in estate/loop/agent.py",
    why: "The loop ran the tool the model asked for and appended what the tool returned."},
  "trim.shrink_seen": {by: "shrink_seen in estate/loop/trim.py",
    why: "The model had already read this tool result and it was longer than 4,000 characters, so the trim step cut it to its first 2,000 characters and a note."},
  "trim.shrink_read": {by: "shrink_read in estate/memory/reports.py",
    why: "The model had already read this report, so the trim step replaced it with the report's digest."},
  "loop.limit_note": {by: "_final_answer in estate/loop/agent.py",
    why: "The turn reached the step limit, so one last call was made with tools off and this note told the model to answer now."},
  "side.prompt": {by: "metered() in estate/ops/tracing.py",
    why: "This is the fixed prompt of a side call (the gate, consolidation, triage, a quick reply or a report)."},
  "unattributed": {by: "no rule",
    why: "No rule claimed this text. That is a gap in the recorder, not a decision the harness made."},
};

// ---- formats ----------------------------------------------------------------
const lgTok = n => n == null ? "—" : Math.round(Number(n)).toLocaleString("en-US");
const lgTokShort = n => n == null ? "—" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M"
  : n >= 1e4 ? Math.round(n / 1e3) + "k" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(Math.round(n));
const lgUsd = n => n == null ? "—" : Number(n) === 0 ? "$0" : "$" + Number(n).toFixed(Number(n) < 0.1 ? 4 : 2);
const lgPct = (share, digits = 1) => share == null ? "—" : (Number(share) * 100).toFixed(digits) + "%";
const lgSecs = ms => ms == null ? "—" : (ms / 1000).toFixed(1) + "s";
const lgWhen = ts => esc((ts || "").replace("T", " ").slice(5, 16));
const lgClip = (s, n) => { s = (s ?? "").toString(); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
const lgPlural = (n, word) => `${lgTok(n)} ${word}${Number(n) === 1 ? "" : "s"}`;

// ---- small pieces -----------------------------------------------------------
const lgHue = type => `--c:var(--block-${LG_LABEL[type] && type !== "text" ? type : "assistant_text"})`;
const lgChip = (type, label) =>
  `<span class="lg-chip"><i class="lg-sw" style="${lgHue(type)}"></i>${esc(label || LG_LABEL[type] || type)}</span>`;
// A state tag. kind is ok | warn | bad | blocked; the word carries the meaning,
// the stripe repeats it.
const lgState = (kind, text, title) =>
  `<span class="lg-state s-${kind}"${title ? ` title="${esc(title)}"` : ""}>${esc(text)}</span>`;
// A number cell of a uiTable: mono, tabular, right-aligned.
const lgNumCell = v => `<span class="lg-numcell">${v}</span>`;
const lgSec = (title, cap) => `<h2 class="lg-sec">${esc(title)}${cap ? `<span class="lg-cap">${esc(cap)}</span>` : ""}</h2>`;
const lgKV = rows => `<dl class="lg-kv">${rows.filter(Boolean).map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>`;

const LG_EXIT = {
  no_tool_call: {word: "No tool call", state: "ok"},
  max_iterations_final_answer: {word: "Step limit, forced answer", state: "warn"},
  max_iterations_no_answer: {word: "Step limit, no answer", state: "bad"},
  quick_reply: {word: "Quick reply", state: "ok"},
  unfinished: {word: "Unfinished", state: "blocked"},
};
const lgExitChip = exit => {
  const e = LG_EXIT[(exit || {}).reason] || {word: (exit || {}).reason || "not recorded", state: "blocked"};
  return lgState(e.state, e.word, (exit || {}).detail);
};
const lgGateChip = gate => gate === "retrieve" ? lgState("ok", "gate yes", "The retrieval gate said this message needs memory.")
  : gate === "skip" ? lgState("blocked", "gate no", "The retrieval gate said this message does not need memory.")
  : `<span class="lg-cap">no gate</span>`;

// A round axis for a largest value: {max, step, ticks}. room leaves space
// past the largest bar (for a call's output, drawn after its input).
function lgAxis(largest, room = 1){
  const raw = Math.max(Number(largest) || 0, 1) * room;
  const rough = raw / 5, pow = Math.pow(10, Math.floor(Math.log10(rough))), f = rough / pow;
  const step = Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * pow);
  const ticks = Math.max(1, Math.ceil(raw / step));
  return {max: step * ticks, step, ticks};
}
// Tick labels for a horizontal axis: one per step, the last one right-aligned.
const lgTicks = (axis, fmt = lgTokShort) => Array.from({length: axis.ticks + 1}, (_, i) =>
  `<span class="lg-tick${i === axis.ticks ? " is-end" : ""}" style="--x:${(i / axis.ticks * 100).toFixed(3)}">${fmt(i * axis.step)}</span>`).join("");

// A small stacked bar of token counts by block type, on a shared scale.
function lgMini(byType, max){
  const total = LG_TYPES.reduce((n, t) => n + (byType[t] || 0), 0);
  if (!total) return `<div class="lg-minitrack"></div>`;
  const title = LG_TYPES.filter(t => byType[t]).map(t => `${LG_LABEL[t]} ${lgTok(byType[t])}`).join(", ");
  return `<div class="lg-minitrack" title="${esc(title)}"><div class="lg-mini" style="--t:${total};--max:${max || total}">${
    LG_TYPES.filter(t => byType[t]).map(t => `<i style="--t:${byType[t]};${lgHue(t)}"></i>`).join("")}</div></div>`;
}

const lgTurnHref = (turnId, callIndex, blockId, tab) => "#turn/" + encodeURIComponent(turnId || "")
  + (tab ? "/" + tab : "") + (callIndex != null ? "/call/" + callIndex : "") + (blockId ? "/block/" + blockId : "");
const lgTurnLink = (turnId, label) => `<a class="lg-link lg-mono" href="${lgTurnHref(turnId)}">${esc(label || turnId)}</a>`;

// Window tabs for the pages that sum over turns (#gate/7d, #search/7d, #cost/7d).
const LG_WINDOWS = [["all", "All"], ["7d", "7 days"], ["today", "Today"]];
const lgWindow = sub => LG_WINDOWS.some(w => w[0] === sub) ? sub : "all";
const lgWindowTabs = (view, win) => uiTabs(LG_WINDOWS.map(([key, label]) =>
  ({label, href: `#${view}/${key}`, on: key === win})));

// ---- data and redraw --------------------------------------------------------
// A v2 view returns its HTML from this cache at once. An empty cache starts a
// fetch, and its arrival redraws the page. main.js calls render() every 450 ms;
// lgWantsDraw() lets that call rebuild a v2 page only when something changed,
// so a selection, a scroll position and the replay all survive it.
const LG = {cache: {}, used: {}, dirty: false, hash: null};

function lgFetch(key, url, maxAge = null){
  const c = LG.cache[key] || (LG.cache[key] = {data: null, text: "", at: 0, busy: false});
  LG.used[key] = {url, maxAge};
  const stale = !c.at || (maxAge != null && Date.now() - c.at > maxAge);
  if (stale && !c.busy){
    c.busy = true;
    fetch(url, {headers: BG}).then(r => r.text().then(text => [r, text])).then(([r, text]) => {
      c.busy = false; c.at = Date.now();
      if (text === c.text) return;
      c.text = text;
      try { c.data = JSON.parse(text); } catch (e) {
        // An HTML reply to an /api/ request is the page itself: a server
        // older than this page answers a route it does not have that way.
        const page = (r.headers.get("Content-Type") || "").startsWith("text/html");
        c.data = {error: page
          ? `The dashboard server has no route ${url.split("?")[0]}. It is probably running older code than this page: restart it.`
          : `The server sent a reply that is not JSON (HTTP ${r.status}).`};
      }
      lgRedraw();
    }).catch(() => {
      c.busy = false; c.at = Date.now();
      if (!c.data){ c.data = {error: "The dashboard server did not answer."}; lgRedraw(); }
    });
  }
  return c.data;
}
// Marks cached data as old, so the next poll fetches it again.
function lgStale(prefix){
  for (const key of Object.keys(LG.cache)) if (!prefix || key.startsWith(prefix)) LG.cache[key].at = 0;
}
function lgRedraw(){ LG.dirty = true; if (typeof render === "function") render(); }
// The Timeline tab holds the Observability waterfall, whose own buttons expect a
// redraw on every tick, so it is left to the ordinary redraw.
const lgSelfDrawn = view => ["turns", "traces", "turn", "ledger", "gate", "search", "skills", "cost", "interchange", "alfred", "approvals", "command", "logbook", "estatelog", "builds", "graph", "overview", "memorybook", "switchboard", "indepth", "centre"].includes(view)
  && !/^#turn\/[^/]+\/timeline/.test(location.hash);
const lgWantsDraw = () => LG.dirty || location.hash !== LG.hash;
// Called on the 450 ms tick while a v2 page is up and nothing changed: fetch
// again whatever the last draw read, if it has gone stale.
function lgPoll(){
  for (const [key, u] of Object.entries(LG.used)) lgFetch(key, u.url, u.maxAge);
}
// Wraps a view so each draw starts a fresh list of what it read.
const lgView = draw => (D, sub) => { LG.used = {}; LG.dirty = false; LG.hash = location.hash; return draw(sub); };
// Changes the hash without a history entry, then redraws.
function lgGo(hash){ history.replaceState(null, "", hash); lgRedraw(); }

const lgLoading = what => uiNotice("note", `Loading ${esc(what)}.`);
const lgFailed = data => uiNotice("failed", esc((data || {}).error || "The request failed."));
