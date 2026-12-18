// estate dashboard: the Job table (#jobs), decision 0079. Fox's job board as
// one table: every build from your brief to live, with its status, model,
// steps, PR and why it stopped, the merge cards waiting for your ship and the
// newest overnight audit. It was the Builds page until the Estate's Builds
// page (views/buildboard.js, decision 0090) took #builds. The server reads
// the board (estate/runtime/jobs.py, dashboard.py builds_data); this file only
// draws. Data: GET /api/builds. Top-level names start with bd or BD.

// A badge per status: the live ones glow, a finished one is ok, a stop is bad.
const BD_TONE = {building: "live", merging: "live", restarting: "live", needs_you: "warn",
  awaiting_mr: "warn", in_review: "value", interrupted: "warn", live: "ok", failed: "bad",
  cancelled: "miss", queued: "neutral", drafted: "neutral", confirmed: "neutral"};
const BD_MODEL = {"claude-fable-5-2": "Fable", "claude-opus-5-5": "Opus", "claude-sonnet-5-5": "Sonnet", "claude-haiku-5-5": "Haiku"};
// A slice's verdict (decision 0085): merged, sent back to Fox, or kept off his branch.
const BD_VERDICT = {merged: ["Merged", "ok"], back_to_fox: ["Back to Fox", "bad"], not_merged: ["Not merged", "warn"]};

// The slices Fox split a job into, one line each under its brief: the worker's
// model, its steps and minutes, how many tiers it stepped up, and the verdict.
function bdSlices(slices){
  if (!slices.length) return "";
  return `<span class="bd-slices">${slices.map(s => {
    const v = BD_VERDICT[s.verdict] || [s.verdict || "", "neutral"];
    const ups = s.step_ups ? ` · ${esc(String(s.step_ups))} step-up${s.step_ups === 1 ? "" : "s"}` : "";
    const why = s.verdict !== "merged" && s.reason ? ` · ${esc(s.reason)}` : "";
    return `<span class="bd-slice">${uiBadge(esc(v[0]), v[1])} <b>${esc(s.name)}</b> · ${esc(BD_MODEL[s.model] || s.model || "")} · ${esc(String(s.steps || 0))} steps · ${esc(String(s.minutes || 0))} min${ups}${why}</span>`;
  }).join("")}</span>`;
}

function bdStatus(status, words){
  return uiBadge(esc((words || {})[status] || status), BD_TONE[status] || "neutral");
}

function bdWhen(iso){ return iso ? `<time>${esc(String(iso).replace("T", " ").replace("+00:00", "").slice(5, 16))}</time>` : ""; }

function bdRow(j, words){
  const pr = j.pr ? esc(`PR ${j.pr}`) : "";
  const why = j.reason ? `<span class="bd-why">${esc(j.reason)}</span>` : "";
  return [`<span class="bd-id">#${esc(String(j.id))}</span>`,
    `<span class="bd-brief">${esc(j.brief || "")}</span>${why}${bdSlices(j.slices || [])}`,
    bdStatus(j.status, words), esc(BD_MODEL[j.model] || j.model || ""),
    esc(String(j.steps || 0)), pr, bdWhen(j.started_at), bdWhen(j.updated_at)];
}

function bdCards(cards){
  if (!cards.length) return "";
  return lgSec("Waiting for your ship", `${cards.length}`) + cards.map(c => uiRow(
    uiBadge(esc(`PR ${c.pr}`), c.review === "approve" ? "ok" : "warn"),
    esc(c.title),
    `Blind review: ${esc(c.review)} · tests ${esc(String((c.tests || {}).passed || 0))} passed, ${esc(String((c.tests || {}).failed || 0))} failed · type ship to merge`)).join("");
}

VIEWS.jobs = lgView(() => {
  const d = lgFetch("builds", "/api/builds", 10000);
  if (!d) return `<div class="lg">${lgLoading("the builds")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const jobs = d.jobs || [], counts = d.counts || {}, words = d.words || {};
  const band = uiStatBand(Object.keys(words).filter(s => counts[s]).map(s => ({label: esc(words[s]), value: esc(String(counts[s]))})));
  return `<div class="lg bd">
    <p class="lg-lede">Fox's job board: each build from your brief to live. Nothing merges without the blind review and your ship.</p>
    ${jobs.length ? band : ""}
    ${bdCards(d.cards || [])}
    ${lgSec("Jobs", `${jobs.length}`)}
    ${uiTable(["Job", "Brief", "Status", "Model", "Steps", "PR", "Started", "Updated"], jobs.map(j => bdRow(j, words)),
              {empty: "No builds yet. Give Fox one with /fox or by starting a message with \"Fox,\"."})}
    ${lgSec("Fox's overnight audit", d.audit ? d.audit.name : "none yet")}
    ${d.audit ? uiCard(`<div class="bd-audit">${esc(d.audit.text)}</div>`)
              : `<p class="lg-lede">The first audit runs overnight once the scheduler is on (ESTATE_SCHEDULER=on).</p>`}</div>`;
});
