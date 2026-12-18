// estate dashboard: the Nudges page (#nudges). What the scheduled checks
// found and thought the owner should know: an event soon, a write waiting
// for a verdict, mail that needs a reply, a red eval scoreboard.
// docs/decisions/0008-nudges-and-scheduled-checks.md says why it is built
// this way: nudges never leave the Mac, so this page and the rail count are
// where they show (plus a macOS notification when ESTATE_NOTIFY=on).
//
// The server holds them (estate/runtime/scheduler.py, <home>/nudges.db), so
// this file only draws. Data: GET /api/nudges. /nudges in the chat lists the
// unseen ones too.

const NDG = {busy: false, shown: []};   // shown: the unseen ids the page last drew

async function ndgMarkSeen(){
  NDG.busy = true; lgRedraw();
  try { await postJSON("/api/nudges/seen", {ids: NDG.shown}); } catch (e) { /* the next poll shows the truth */ }
  NDG.busy = false; lgStale("nudges"); lgRedraw(); ndgBadge();
}

function ndgRow(n){
  return `<div class="nd-row${n.seen ? " nd-seen" : ""}">
    <span class="nd-text">${esc(n.text)}</span>
    <span class="nd-meta">${esc(n.source)} · ${esc(n.created || "")}${n.seen ? "" : " · new"}</span></div>`;
}

VIEWS.nudges = lgView(() => {
  const d = lgFetch("nudges", "/api/nudges", 10000);
  if (!d) return `<div class="lg">${lgLoading("the nudges")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const off = d.scheduler ? "" : uiNotice("note",
    "Scheduled checks are off. Set ESTATE_SCHEDULER=on and restart the dashboard to run them. Type /nudges in the chat for what is here.");
  const problems = (d.problems || []).length
    ? uiNotice("warn", "checks.json: " + (d.problems || []).map(esc).join("; ")) : "";
  const nudges = d.nudges || [];
  NDG.shown = nudges.filter(n => !n.seen).map(n => n.id);
  const seen = d.unseen ? uiButton("Mark all seen", {level: "secondary", size: "sm", onclick: "ndgMarkSeen()",
    attrs: NDG.busy ? "disabled" : ""}) : "";
  const list = nudges.length ? nudges.map(ndgRow).join("")
    : `<p class="lg-lede">Nothing yet. A nudge appears here when a check finds something.</p>`;
  const checks = (d.checks || []).map(c => `<li>${esc(c)}</li>`).join("");
  return `<div class="lg">${off}${problems}
    ${lgSec("Nudges", `${lgTok(d.unseen || 0)} new, ${lgTok(nudges.length)} kept${d.notify ? ", also shown as Mac notifications" : ""}`)}
    <div class="nd-actions">${seen}</div>
    <div class="nd-list">${list}</div>
    ${lgSec("Checks", "from checks.json, or the built-ins when there is none")}
    <ul class="nd-checks">${checks}</ul></div>`;
});

// The rail link's count: unseen nudges, refreshed every few seconds. Quiet: a
// number, no colour of its own.
async function ndgBadge(){
  const el = document.getElementById("n-nudge");
  if (!el) return;
  try {
    const res = await fetch("/api/nudges");
    const d = res.ok ? await res.json() : null;
    el.textContent = d && d.unseen ? d.unseen : "";
  } catch (e) { /* the server is restarting; keep the last count */ }
}
ndgBadge();
setInterval(ndgBadge, 15000);
