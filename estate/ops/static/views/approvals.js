// estate dashboard: the Approvals page (#approvals). Alfred reads freely, and
// every write waits here for your verdict: Approve runs the call once, Decline
// keeps a reason and never runs it, Edit lets you change its arguments first.
// docs/decisions/0005-approval-queue-for-writes.md says why it is built this way.
// With ESTATE_LADDER on, the permission ladder panel below moves each class of
// write between rungs (decision 0006): drafts and earned runs are listed here too.
//
// The server holds the queue (estate/runtime/approvals.py), so this file only
// draws. Data: GET /api/approvals. The three writes are yours: POST
// /api/approvals/<id>/approve, /decline and /edit. The rail link's count is the
// number of requests still waiting.

const APV = {busy: 0, editing: 0, declining: 0, draft: "", reason: "", note: "", noteFor: 0};
// status: [state colour, why it reads that way]
const APV_STATUS = {
  pending: ["warn", "Waiting for your verdict. It has not run."],
  running: ["warn", "Your verdict was given and the call is running."],
  held: ["warn", "Approved, runs when Alfred's turn ends."],
  approved: ["ok", "You approved it, and it ran once."],
  edited: ["ok", "You changed its arguments, and it ran once with yours."],
  declined: ["blocked", "You declined it. It never ran."],
  draft: ["warn", "Alfred drafted it for you to send or do yourself. It will not run."],
  earned: ["ok", "It ran without asking: its class has earned that rung."],
  allowed: ["ok", "It ran without asking: one of your rules allows it."],
};

// Your rules (decision 0015): (tool, argument pattern) -> allow, ask or deny,
// consulted before the queue asks. Deny beats ask beats allow. POST
// /api/approval-rules {op: add, tool, pattern, action} or {op: remove, id}.
const APR = {tool: "", pattern: "", action: "deny", busy: false, note: ""};
// A merge card's number, small, as a link to the change on GitHub: the card's
// words say what it does (approvals.merge_sentence), the number is for looking.
function apPrLink(r){
  const a = r.args || {}, url = String(a.url || "");
  return /^https:\/\/github\.com\//.test(url) && a.pr != null
    ? ` <a class="ap-pr" href="${esc(url)}" target="_blank" rel="noopener">PR ${esc(String(a.pr))}</a>` : "";
}

async function lgRulePost(body){
  APR.busy = true; APR.note = ""; lgRedraw();
  let out;
  try { out = await postJSON("/api/approval-rules", body); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  APR.busy = false; APR.note = out.error || "";
  if (!out.error && body.op === "add"){ APR.tool = ""; APR.pattern = ""; }
  lgStale("approvals"); lgRedraw();
}
function lgRuleAdd(){ lgRulePost({op: "add", tool: APR.tool, pattern: APR.pattern, action: APR.action}); }
function lgRuleRemove(id){ lgRulePost({op: "remove", id: Number(id)}); }
function lgRules(rules){
  const busy = APR.busy ? "disabled" : "";
  const rows = (rules || []).map(r => `<div class="ap-req">
      <span class="ap-summary"><code>${esc(r.tool)}</code> ${esc(r.pattern || "*")}</span>${lgState(r.action === "deny" ? "blocked" : r.action === "ask" ? "warn" : "ok", r.action, "")}
      <span class="ap-meta">rule ${Number(r.id)} · added ${lgApprovalWhen(r.created_at)}</span>
      <span class="ap-actions">${uiButton("Remove", {level: "tertiary", size: "sm", onclick: `lgRuleRemove(${Number(r.id)})`, attrs: busy})}</span></div>`).join("");
  const opts = ["deny", "ask", "allow"].map(a => `<option value="${a}"${APR.action === a ? " selected" : ""}>${a}</option>`).join("");
  const note = APR.note ? uiNotice("failed", esc(APR.note)) : "";
  return `${lgSec("Your rules", `${lgTok((rules || []).length)} rules`)}
    <p class="lg-lede">Each rule matches a tool (a glob, such as <code>send_*</code>) and its arguments
      (<code>to=*@example.com</code>, clauses joined by <code>;</code>, or <code>*</code> for any).
      Deny beats ask beats allow. After a turn reads mail, the web or GitHub, anything that sends data out still asks.</p>
    <div class="ap-list">${rows || `<p class="lg-lede">No rules yet, so every write asks.</p>`}</div>
    <div class="ap-req"><label><span class="lg-cap">Tool</span>
        <input type="text" value="${esc(APR.tool)}" oninput="APR.tool = this.value"></label>
      <label><span class="lg-cap">Arguments</span>
        <input type="text" value="${esc(APR.pattern)}" oninput="APR.pattern = this.value"></label>
      <label><span class="lg-cap">Then</span><select onchange="APR.action = this.value">${opts}</select></label>
      <span class="ap-actions">${uiButton("Add rule", {level: "secondary", size: "sm", onclick: "lgRuleAdd()", attrs: busy})}</span>
      ${note ? `<span class="ap-wide">${note}</span>` : ""}</div>`;
}

// The permission ladder (decision 0006): each class of write on one rung.
// POST /api/ladder {klass, rung}. Earned is offered only once the server
// proposes it, and never for a capped class.
const LGL = {busy: "", note: "", noteFor: ""};
async function lgLadderMove(klass, rung){
  LGL.busy = klass; LGL.note = ""; lgRedraw();
  let out;
  try { out = await postJSON("/api/ladder", {klass, rung}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  LGL.busy = ""; LGL.note = out.error || ""; LGL.noteFor = klass;
  lgStale("approvals"); lgRedraw();
}
function lgLadder(l){
  if (!l) return "";
  if (!l.enabled) return `${lgSec("Permission ladder", "off")}
    <p class="lg-lede">The ladder is off (ESTATE_LADDER), so every write waits here for your verdict.</p>`;
  const rows = (l.classes || []).map(c => {
    const i = l.rungs.indexOf(c.rung), busy = LGL.busy === c.klass ? "disabled" : "";
    const k = esc(c.klass);
    const up = i < l.rungs.indexOf("ask") ? uiButton("Up to " + l.rungs[i + 1], {level: "tertiary", size: "sm",
      onclick: `lgLadderMove('${k}', '${l.rungs[i + 1]}')`, attrs: busy}) : "";
    const down = i > 0 ? uiButton("Down to " + l.rungs[i - 1], {level: "secondary", size: "sm",
      onclick: `lgLadderMove('${k}', '${l.rungs[i - 1]}')`, attrs: busy}) : "";
    const promote = c.proposed ? `<span class="ap-wide">${esc(l.proposal)} ${uiButton("Yes, let it", {level: "primary", size: "sm",
      onclick: `lgLadderMove('${k}', 'earned')`, attrs: busy})}</span>` : "";
    const cap = c.capped ? ` · capped: it ${esc(c.capped)}, so it always asks` : "";
    const note = LGL.note && LGL.noteFor === c.klass ? `<span class="ap-wide">${uiNotice("failed", esc(LGL.note))}</span>` : "";
    return `<div class="ap-req">
      <span class="ap-summary">${esc(c.label)}</span>${lgState(c.rung === "earned" ? "ok" : c.rung === "ask" ? "warn" : "blocked", c.rung, "")}
      <span class="ap-meta">${esc(c.covers)} · ${Number(c.count)} clean approvals over ${Number(c.days)} days (${l.after} over ${l.over_days} proposes Earned)${cap}</span>
      <span class="ap-actions">${up}${down}</span>${promote}${note}</div>`;
  }).join("");
  return `${lgSec("Permission ladder", `${lgTok((l.classes || []).length)} classes`)}<div class="ap-list">${rows}</div>`;
}

const lgApprovalWhen = ts => {
  const d = new Date(ts);
  return isNaN(d) ? esc(ts || "") : esc(d.toLocaleString("en-GB",
    {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"}));
};
const lgApprovalArgs = args => esc(JSON.stringify(args || {}, null, 2));

async function lgApprovalAct(id, verb){
  const body = {};
  if (verb === "edit"){
    try { body.args = JSON.parse(APV.draft); }
    catch (e) { APV.note = "The arguments are not valid JSON."; APV.noteFor = id; lgRedraw(); return; }
  }
  if (verb === "decline") body.reason = APV.reason;
  APV.busy = id; APV.note = ""; lgRedraw();
  let out;
  try { out = await postJSON("/api/approvals/" + id + "/" + verb, body); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  APV.busy = 0; APV.note = out.error || ""; APV.noteFor = id;
  if (!out.error){ APV.editing = 0; APV.declining = 0; APV.draft = ""; APV.reason = ""; }
  lgStale("approvals"); lgRedraw(); lgApprovalsBadge();
}
function lgApprovalEdit(id, args){ APV.editing = id; APV.declining = 0; APV.draft = JSON.stringify(args || {}, null, 2); lgRedraw(); }
function lgApprovalDecline(id){ APV.declining = id; APV.editing = 0; APV.reason = ""; lgRedraw(); }
function lgApprovalCancel(){ APV.editing = 0; APV.declining = 0; lgRedraw(); }

function lgApprovalRow(r, rows){
  const [state, why] = APV_STATUS[r.status] || ["blocked", ""];
  const id = Number(r.id), busy = APV.busy === id ? "disabled" : "";
  const open = r.status === "pending";
  let actions = "";
  if (open && APV.editing === id){
    actions = `<label class="ap-wide"><span class="lg-cap">Arguments</span>
        <textarea class="ap-args" rows="8" oninput="APV.draft = this.value">${esc(APV.draft)}</textarea></label>
      <span class="ap-actions">${uiButton("Run with these", {level: "secondary", size: "sm", onclick: `lgApprovalAct(${id}, 'edit')`, attrs: busy})}
        ${uiButton("Cancel", {level: "tertiary", size: "sm", onclick: "lgApprovalCancel()"})}</span>`;
  } else if (open && APV.declining === id){
    actions = `<label class="ap-wide"><span class="lg-cap">Reason (optional)</span>
        <input class="ap-reason" type="text" value="${esc(APV.reason)}" oninput="APV.reason = this.value"></label>
      <span class="ap-actions">${uiButton("Decline it", {level: "secondary", size: "sm", danger: true, onclick: `lgApprovalAct(${id}, 'decline')`, attrs: busy})}
        ${uiButton("Cancel", {level: "tertiary", size: "sm", onclick: "lgApprovalCancel()"})}</span>`;
  } else if (open){
    actions = `<span class="ap-actions">${uiButton("Approve", {level: "primary", size: "sm", cls: "ap-approve",onclick: `lgApprovalAct(${id}, 'approve')`,
        title: "Run this call once, exactly as shown.", attrs: busy})}
      ${uiButton("Decline", {level: "secondary", size: "sm", onclick: `lgApprovalDecline(${id})`, attrs: busy})}
      ${uiButton("Edit", {level: "tertiary", size: "sm", onclick: `lgApprovalEdit(${id}, APV_ROWS[${id}])`, attrs: busy})}</span>`;
  }
  const note = APV.note && APV.noteFor === id ? `<span class="ap-wide">${uiNotice("failed", esc(APV.note))}</span>` : "";
  const ran = r.run_args && r.status === "edited" ? `<span class="ap-wide"><span class="lg-cap">Ran with</span><pre class="ap-pre">${lgApprovalArgs(r.run_args)}</pre></span>` : "";
  // Decision 0273: the card opens with its headline (the listing's summary:
  // who asked and what approving does), then the reason, then the exact body.
  const h = r.headline || {};
  const hl = (h.reason ? `<span class="ap-wide ap-why">${esc(h.reason)}</span>` : "")
    + (h.quote ? `<span class="ap-wide"><pre class="ap-pre ap-quote">${esc(h.quote)}</pre></span>` : "");
  return `<div class="ap-req s-${esc(r.status)}">
    <span class="ap-summary">${esc(r.summary)}${apPrLink(r)}</span>${hl}${lgState(state, r.status, why)}
    <span class="ap-meta">request ${id} · ${esc(r.tool)} · queued ${lgApprovalWhen(r.created_at)}${
      r.turn_id ? ` · turn ${esc(r.turn_id)}` : ""}${r.labelled ? " · labelled in the training record" : ""}${
      r.taint ? ` · asked because the turn had read ${esc(r.taint)} content` : ""}</span>
    <span class="ap-wide"><span class="lg-cap">Arguments</span><pre class="ap-pre">${lgApprovalArgs(r.args)}</pre></span>
    ${r.diff ? `<span class="ap-wide"><span class="lg-cap">The change it would make</span><pre class="ap-pre">${esc(r.diff)}</pre></span>` : ""}
    ${ran}
    ${r.result ? `<span class="ap-wide"><span class="lg-cap">Result</span><pre class="ap-pre">${esc(r.result)}</pre></span>` : ""}
    ${r.reason ? `<span class="ap-wide"><span class="lg-cap">Reason</span> ${esc(r.reason)}</span>` : ""}
    ${actions}${note}</div>`;
}

// The arguments of each request by id, so Edit starts from what was queued.
let APV_ROWS = {};
// Fox's cards (decision 0273), the same set as the phone's PH_FOX_TOOLS.
const AP_FOX_TOOLS = new Set(["merge_pr", "pass_to_fox"]);

VIEWS.approvals = lgView(() => {
  const d = lgFetch("approvals", "/api/approvals", 4000);
  if (!d) return `<div class="lg">${lgLoading("the approval queue")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const rows = d.requests || [];
  APV_ROWS = Object.fromEntries(rows.map(r => [r.id, r.args]));
  // Decision 0273: builds are Fox's, so every card of his, waiting or decided,
  // sits apart under his name, folded, and in neither list below.
  const isFox = r => AP_FOX_TOOLS.has(r.tool), builds = rows.filter(isFox), theirs = rows.filter(r => !isFox(r));
  const waiting = theirs.filter(r => r.status === "pending"), done = theirs.filter(r => r.status !== "pending");
  const foxWaiting = builds.filter(r => r.status === "pending").length;
  const fox = builds.length ? `<details class="ap-fox"><summary>Fox (${foxWaiting} waiting, ${builds.length} in all)</summary>
    <div class="ap-list">${builds.map(r => lgApprovalRow(r, rows)).join("")}</div></details>` : "";
  const off = d.enabled === false
    ? uiNotice("warn", "Approvals are off (ESTATE_APPROVALS=0), so writes run at once and nothing new is queued.") : "";
  return `<div class="lg">${off}
    ${lgSec("Waiting for you", `${lgTok(waiting.length)} waiting`)}
    <div class="ap-list">${waiting.length ? waiting.map(r => lgApprovalRow(r, rows)).join("")
      : `<p class="lg-lede">Nothing is waiting. When Alfred wants to send, book or remember something, it waits here.</p>`}</div>
    ${fox}
    ${lgSec("Decided", `${lgTok(done.length)} shown`)}
    <div class="ap-list">${done.length ? done.map(r => lgApprovalRow(r, rows)).join("")
      : `<p class="lg-lede">No verdicts yet.</p>`}</div>
    ${lgRules(d.rules)}
    ${lgLadder(d.ladder)}</div>`;
});

// The rail link's count: requests still waiting, refreshed every few seconds.
// Fox's cards are counted in his fold, not here (decision 0273).
async function lgApprovalsBadge(){
  const el = document.getElementById("n-appr");
  if (!el) return;
  try {
    const res = await fetch("/api/approvals");
    const d = res.ok ? await res.json() : null;
    const n = d ? (d.requests || []).filter(r => r.status === "pending" && !AP_FOX_TOOLS.has(r.tool)).length : 0;
    el.textContent = n || "";
  } catch (e) { /* the server is restarting; keep the last count */ }
}
lgApprovalsBadge();
setInterval(lgApprovalsBadge, 5000);
