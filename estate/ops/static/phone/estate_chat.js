// The Estate page's group chat (decision 0161): the last lines collapsed, the
// whole chat open, plain "Waiting for you" cards, the composer and the call.
// A classic script; the page wiring calls in. It is the group chat of 0158
// (PR 147), not a second chat: lines are read from command.channel, which
// merges groupchat.py's agent-to-agent lines, through /phone/api/estate; a send
// goes to /phone/api/chat with the picked agent, the same agents.route pick
// the Command page's chat uses.

const PH_EST_CHAT_MS = 15000;
const PH_EST_NAMES = {alfred: "Alfred", fox: "Fox", donna: "Donna", gordon: "Gordon", all: "everyone"};

function phEstEsc(s){
  return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function phEstStatus(data){
  if (!data || data.waiting == null) return "";   // the in-tray could not be read: no claim either way
  const n = data.approvals ? data.approvals.length : 0;
  return n ? `${n} waiting for you` : "nothing waiting";
}

// The collapsed preview holds only what was said: the owner's lines and the agents' replies to him.
// An agent-to-agent line (a job report, a verdict, a hand-off) is an aside and stays in the open chat.
// Markup and markdown are stripped; a line that still names a file path is dropped.
const PH_EST_PATH = /(^|[\s(])(~|\.{1,2})?\/[\w.-]+\/|\b[\w-]+\.(py|js|md|json|html|css|txt|toml|yaml|yml)\b/;
function phEstPlainText(text){
  return String(text == null ? "" : text).replace(/<[^>]*>/g, " ").replace(/```[\s\S]*?```/g, " ")
    .replace(/[*_`#>~|]+/g, " ").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").trim();
}
function phEstPreview(lines){
  const out = [];
  for (const l of lines){
    if (!l || l.side) continue;
    const text = phEstPlainText(l.text);
    if (!text || PH_EST_PATH.test(text)) continue;
    out.push(Object.assign({}, l, {text}));
  }
  return out.slice(-2);
}

function phEstChatLines(data, open){
  const lines = data && Array.isArray(data.lines) ? data.lines : [];
  return open ? lines.slice() : phEstPreview(lines);
}

function phEstWords(tool){
  return String(tool || "").replace(/[_.\-:/]+/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
}

function phEstSummary(approval){
  const raw = String(approval.summary == null ? "" : approval.summary).trim();
  const words = phEstWords(approval.tool);
  if (!raw || /^[\[{]/.test(raw) || raw.includes("{")){
    return `Alfred wants to use ${words || "a tool"}`;
  }
  return raw;
}

function phEstCard(approval){
  const a = approval || {};
  const id = phEstEsc(a.id);
  return `<li class="ph-est-card"><p class="ph-est-wait">Waiting for you</p>`
    + `<p class="ph-est-what">${phEstEsc(phEstSummary(a))}</p>`
    + `<div class="ph-est-acts">`
    + `<button type="button" class="ph-b" data-est-verb="approve" data-est-id="${id}">Approve</button>`
    + `<button type="button" class="ph-b ph-line" data-est-verb="decline" data-est-id="${id}">Decline</button>`
    + `</div></li>`;
}

function phEstTime(ts){
  const d = new Date(ts);
  if (!ts || isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
}

// The open chat keeps the words as written, less markup: tags and bold marks go.
function phEstLight(text){
  return String(text == null ? "" : text).replace(/<[^>]*>/g, " ").replace(/\*\*|__|`/g, "").replace(/[ \t]+/g, " ").trim();
}

function phEstLine(l){
  // The Mac's own display name first (decision 0217): Donna is stored as "oracle".
  const key = String(l.from || "").toLowerCase() === "oracle" ? "donna" : String(l.from || "").toLowerCase();
  const from = key === "owner" || key === "you" || key === "vinay" ? "You"
    : l.name || PH_EST_NAMES[key] || String(l.from || "");
  const tag = l.model_tag || l.model || "";
  return `<li class="ph-est-line${l.side ? " ph-est-side" : ""}">`
    + `<div class="ph-est-head"><span class="ph-est-from" data-from="${phEstEsc(String(l.from || "").toLowerCase())}">${phEstEsc(from)}</span>`
    + (l.ts ? `<time class="ph-est-time">${phEstEsc(phEstTime(l.ts))}</time>` : "")
    + (tag ? `<span class="ph-est-tag">${phEstEsc(tag)}</span>` : "")
    + (l.side ? `<span class="ph-est-aside">aside</span>` : "")
    + `</div><p class="ph-est-text">${phEstEsc(phEstLight(l.text))}</p></li>`;
}

function phEstChatDraw(){
  const data = PH.estate || {};
  const open = !!PH.estOpen;
  if (!PH.estInit){ PH.estInit = true; phEstTo(PH.estTo || "all"); }
  const status = phEl("ph-est-status");
  if (status) status.textContent = phEstStatus(data);
  const log = phEl("ph-est-log");
  if (log){
    log.innerHTML = phEstChatLines(data, open).map(phEstLine).join("")
      + (data.approvals || []).map(phEstCard).join("");
    if (open) log.scrollTop = log.scrollHeight;
  }
  const sheet = phEl("ph-est-sheet");
  if (sheet) sheet.textContent = open ? "Show the Estate" : "Open the chat";
  const root = phEl("ph-est");
  if (root) root.classList.toggle("ph-est-open", open);
}

// A new agent line sends a light from that agent to the fountain (holo.js draws sim.ep).
function phEstPing(data){
  const lines = (data && data.lines) || [], last = lines.length ? lines[lines.length - 1].id : null;
  const sim = typeof PHV !== "undefined" && PHV.est && PHV.est.sim;
  if (sim && PH.estSeen !== undefined && last && last !== PH.estSeen){
    const at = lines.findIndex(l => l.id === PH.estSeen), fresh = at < 0 ? lines.slice(-1) : lines.slice(at + 1);
    for (const l of fresh){
      const k = l.from === "oracle" ? "donna" : l.from;
      if (!l.side && PH_EST_NAMES[k] && k !== "all") sim.ep.push({k, t0: performance.now()});
    }
  }
  PH.estSeen = last;
}

async function phEstChatLoad(){
  try {
    const data = await (await phApi("/phone/api/estate")).json();
    PH.estate = data;
    phEstPing(data);
    phEstChatDraw();
    return data;
  } catch (e){
    return PH.estate;
  }
}

function phEstSheet(open){
  PH.estOpen = !!open;
  phEstChatDraw();
}

function phEstTo(to){
  PH.estTo = PH_EST_NAMES[to] ? to : "all";
  const group = phEl("ph-est-to");
  if (group) group.querySelectorAll("[data-to]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.to === PH.estTo)));
  const one = PH.estTo !== "all";
  const call = phEl("ph-est-call");
  if (call){
    call.hidden = !one;     // the four-way call is not built: no button that looks broken
    call.textContent = one ? `Call ${PH_EST_NAMES[PH.estTo]}` : "Call";
  }
  const note = phEl("ph-est-callnote");
  if (note) note.textContent = one ? "" : "Pick one agent to call them.";
  phEstModelDraw();
}

// The model chip: Auto is the cheapest first (the server's own pick); only the build ladder's three are offered.
const PH_EST_MODELS = [["", "Auto"], ["claude-haiku-5-5", "Haiku 5.5"], ["claude-sonnet-5-5", "Sonnet 5.5"], ["claude-opus-5-5", "Opus 5.5"]];
const PH_EST_MODEL_STORE = "alfred-phone-est-models";
function phEstModels(){
  try { return JSON.parse(localStorage.getItem(PH_EST_MODEL_STORE) || "{}") || {}; } catch (e){ return {}; }
}
function phEstModelFor(to){
  const id = phEstModels()[to] || "";
  return PH_EST_MODELS.some(m => m[0] === id) ? id : "";
}
function phEstModelPick(id){
  const to = PH.estTo || "all", all = phEstModels();
  all[to] = PH_EST_MODELS.some(m => m[0] === id) ? id : "";
  try { localStorage.setItem(PH_EST_MODEL_STORE, JSON.stringify(all)); } catch (e){ /* private mode: the pick lasts until reload */ }
  phEstModelDraw();
}
function phEstModelDraw(){
  const box = phEl("ph-est-model");
  if (!box) return;
  const now = phEstModelFor(PH.estTo || "all");
  box.innerHTML = PH_EST_MODELS.map(m =>
    `<button type="button" data-est-model="${phEstEsc(m[0])}" aria-pressed="${m[0] === now}">${phEstEsc(m[1])}</button>`).join("");
}

function phEstPayload(text, to){
  const model = phEstModelFor(to);
  if (to === "fox") return {message: text, agent: "fox", model};
  if (to === "donna" || to === "gordon") return {message: text, agent: phPeerAgent(to), model};
  return {message: text, to: "all", model};
}

async function phEstSend(text){
  const msg = String(text || "").trim();
  if (!msg) return;
  const to = PH.estTo || "all";
  const data = PH.estate = PH.estate || {};
  data.lines = (data.lines || []).slice();
  data.lines.push({from: "you", to, text: msg, ts: new Date().toISOString()});
  const first = {from: to === "all" ? "alfred" : to, to: "you", text: "", ts: new Date().toISOString()};
  data.lines.push(first);
  let reply = first;
  const answering = new Set();
  // One turn can carry several agents (All four): a new line starts when the agent changes.
  // A done with more: true is one agent's turn ending, not the send: the next agent's line starts and the read goes on.
  let more = false;
  const asAgent = ev => {
    const who = ev.agent === "oracle" ? "donna" : ev.agent;
    if (!who || !PH_EST_NAMES[who] || (who === reply.from && !(more && reply.text))) return;
    more = false;
    if (reply.text){
      reply = {from: who, to: "you", text: "", ts: new Date().toISOString()};
      data.lines.push(reply);
    } else reply.from = who;
  };
  try {
    await phStream(phEstPayload(msg, to), ev => {
      asAgent(ev);
      if (ev.kind === "turn_start"){ const w = phEstAtWork(reply.from); if (w) answering.add(w); }
      if (ev.kind === "text" && typeof ev.delta === "string"){ reply.text += ev.delta; phEstChatDraw(); }
      else if (ev.kind === "done"){
        if (ev.error) reply.text = reply.text || ev.error;
        else if (!reply.text && typeof ev.reply === "string") reply.text = ev.reply;
        more = ev.more === true;
        phEstChatDraw();
      }
    });
  } catch (e){
    if (e.message !== "refused") phToast(`Could not reach the Mac: ${e.message}`);
  }
  for (const w of answering) delete PH.estAnswering[w];   // the turn is over
  await phEstChatLoad();
  if (typeof phEstateLoad === "function") phEstateLoad();   // the agent goes back to what the Mac says
}

// The agent answering this send walks to work at once, from the turn's own
// start event, rather than at the next 15 s read of /phone/api/estate (Gordon's
// review of PR 159, Done means line 5). It is kept in PH.estAnswering, apart
// from PH.estate, so a read that lands mid-turn does not wipe it; the painter
// lays it over the Mac's agents until the turn ends.
const PH_EST_ANSWERING = {alfred: "working", fox: "working", donna: "at work", gordon: "at work"};
function phEstAtWork(agent){
  const who = agent === "oracle" ? "donna" : agent;
  if (!(who in PH_EST_ANSWERING)) return null;
  PH.estAnswering = PH.estAnswering || {};
  PH.estAnswering[who] = {active: true, room: "", doing: PH_EST_ANSWERING[who]};
  return who;
}
function phEstAgents(data){
  return Object.assign({}, data && data.agents, PH.estAnswering || {});
}

function phEstClick(target){
  if (!target || !target.closest) return false;
  const verb = target.closest("[data-est-verb]");
  if (verb){
    Promise.resolve(phVerdict(verb.dataset.estId, verb.dataset.estVerb)).then(() => phEstChatLoad());
    return true;
  }
  if (target.closest("#ph-est-sheet")){ phEstSheet(!PH.estOpen); return true; }
  const pick = target.closest("[data-est-model]");
  if (pick){ phEstModelPick(pick.dataset.estModel); return true; }
  const chip = target.closest("[data-to]");
  if (chip){ phEstTo(chip.dataset.to); return true; }
  if (target.closest("#ph-est-call")){
    const to = PH.estTo || "all";
    if (to === "all") return true;   // the four-way call is not built
    const agent = to === "donna" || to === "gordon" ? phPeerAgent(to) : to;
    phCallStart(agent);
    return true;
  }
  return false;
}
