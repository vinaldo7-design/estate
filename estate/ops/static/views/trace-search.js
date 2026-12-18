// estate dashboard: Trace search (#traces). Find turns across every trace
// file by words, by a tool they called, by a failed call, and by date.
// docs/decisions/0013-trace-and-observability-upgrades.md. Data:
// GET /api/traces/search?q=&tool=&errors=1&since= (estate/ops/trace_search.py).
// Top-level names start with "trs" (one global scope for every script).

const TRS = {q: "", tool: "", errors: false, since: ""};

function trsQuery(){
  const p = new URLSearchParams();
  if (TRS.q) p.set("q", TRS.q);
  if (TRS.tool) p.set("tool", TRS.tool);
  if (TRS.errors) p.set("errors", "1");
  if (TRS.since) p.set("since", TRS.since);
  return p.toString();
}

function trsSubmit(e){
  e.preventDefault();
  const f = e.target;
  TRS.q = f.q.value.trim(); TRS.tool = f.tool.value.trim();
  TRS.errors = f.errors.checked; TRS.since = f.since.value;
  lgRedraw();
}

function trsForm(){
  return `<form class="trs-form" onsubmit="trsSubmit(event)">
    <input name="q" placeholder="Words in the message, reply or a tool call" value="${esc(TRS.q)}">
    <input name="tool" placeholder="Tool name" value="${esc(TRS.tool)}">
    <input name="since" type="date" value="${esc(TRS.since)}" title="Only turns on or after this date">
    <label><input name="errors" type="checkbox"${TRS.errors ? " checked" : ""}> Failed calls only</label>
    ${uiButton("Search", {level: "primary", size: "sm", attrs: 'type="submit"'})}</form>`;
}

function trsRow(t){
  return `<a class="lg-trow trs-row" href="${lgTurnHref(t.turn_id)}">
    <span class="lg-cap">${lgWhen(t.ts)}</span>
    <span class="lg-tmsg" title="${esc(t.user_message || "")}">${esc(t.user_message || "")}${
      t.snippet ? `<br><span class="lg-cap">${esc(t.snippet)}</span>` : ""}</span>
    <span class="lg-tchips">${(t.tools || []).map(n => lgChip("tool", n)).join("")}</span>
    <span class="lg-num lg-mono">${t.errors ? t.errors + " failed" : ""}</span></a>`;
}

VIEWS.traces = lgView(() => {
  const qs = trsQuery();
  const d = lgFetch("trs:" + qs, "/api/traces/search" + (qs ? "?" + qs : ""), 10000);
  const head = `<p class="lg-lede">Every turn in your trace files. Search by words, a tool, a failed call or a date, then open a turn.</p>${trsForm()}`;
  if (!d) return `<div class="lg">${head}${lgLoading("the traces")}</div>`;
  if (d.error) return `<div class="lg">${head}${lgFailed(d)}</div>`;
  const rows = (d.turns || []).map(trsRow).join("");
  const count = `<p class="lg-cap">${lgTok(d.matched)} of ${lgTok(d.searched)} turns match, from ${lgTok(d.files)} trace files${
    d.matched > (d.turns || []).length ? `. The newest ${(d.turns || []).length} are shown` : ""}.</p>`;
  return `<div class="lg">${head}${count}<div>${rows || uiNotice("note", "No turn matches.")}</div></div>`;
});
