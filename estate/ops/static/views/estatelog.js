// The Estate log page (decision 0215): what every agent did, newest first.
//
// Data: GET /api/estate-log, with ?agent= and ?kind= once a filter is picked,
// read through lgFetch about every 10 s while the page is open. The answer is
// {rows, agents, kinds, counts}; the two selects are built from agents and
// kinds as the server sent them. A row's links (job, PR, decision, turn, and
// any other) are written as plain text.
//
// Classic script, shared global scope: every top-level name starts with elg
// or ELG, and every class with elg-.

const ELG_URL = "/api/estate-log";
const ELG_POLL_MS = 10000;
const ELG = {agent: "", kind: ""};

function elgUrl(){
  const q = [];
  if (ELG.agent) q.push("agent=" + encodeURIComponent(ELG.agent));
  if (ELG.kind) q.push("kind=" + encodeURIComponent(ELG.kind));
  return ELG_URL + (q.length ? "?" + q.join("&") : "");
}

function elgPick(which, value){
  ELG[which] = String(value || "");
  lgRedraw();
}

function elgSelect(which, label, options, counts){
  const chosen = ELG[which];
  const opts = [`<option value="">All</option>`].concat((options || []).map(o => {
    const n = which === "agent" && counts && counts[o] != null ? ` (${esc(counts[o])})` : "";
    return `<option value="${esc(o)}"${o === chosen ? " selected" : ""}>${esc(o)}${n}</option>`;
  })).join("");
  return `<label class="elg-filter"><span class="elg-cap">${esc(label)}</span>`
    + `<select data-filter="${esc(which)}" onchange="elgPick('${which}', this.value)">${opts}</select></label>`;
}

function elgWhen(ts){
  return String(ts || "").replace("T", " ").replace(/:\d\dZ?$/, "").replace(/Z$/, "");
}

function elgLinks(links){
  if (!links || typeof links !== "object") return "";
  return Object.keys(links).map(key => {
    const v = links[key];
    const text = Array.isArray(v) ? v.join(", ") : String(v);
    return text === "" ? "" : `<span class="elg-link">${esc(key)} ${esc(text)}</span>`;
  }).filter(Boolean).join(" ");
}

function elgRow(r){
  const marks = [];
  if (r.replaced_by != null) marks.push(`<span class="elg-tag">replaced by ${esc(r.replaced_by)}</span>`);
  if (r.visibility === "private") marks.push(`<span class="elg-tag">private</span>`);
  return `<tr><td class="elg-time">${esc(elgWhen(r.ts))}</td><td>${esc(r.agent)}</td><td>${esc(r.kind)}</td>`
    + `<td class="elg-summary">${esc(r.summary)} ${marks.join(" ")}</td><td>${elgLinks(r.links)}</td></tr>`;
}

function elgDraw(data){
  if (!data) return lgLoading("the Estate log");
  if (data.error) return lgFailed(data);
  const filters = `<div class="elg-filters">${elgSelect("agent", "Agent", data.agents, data.counts)}`
    + `${elgSelect("kind", "Kind", data.kinds)}</div>`;
  const rows = Array.isArray(data.rows) ? data.rows : [];
  if (!rows.length) return filters + `<p class="elg-empty">No rows in the Estate log for this filter.</p>`;
  return filters + `<table class="elg-table"><thead><tr><th>Time</th><th>Agent</th><th>Kind</th>`
    + `<th>Summary</th><th>Links</th></tr></thead><tbody>${rows.map(elgRow).join("")}</tbody></table>`;
}

VIEWS.estatelog = lgView(() => elgDraw(lgFetch("estatelog:" + elgUrl(), elgUrl(), ELG_POLL_MS)));
