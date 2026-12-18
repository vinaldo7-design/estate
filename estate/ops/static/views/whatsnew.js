// estate dashboard: What's new (#whatsnew). The build journal, newest first,
// one line per workshop session: what changed, how it ended, the commit, and
// when the reflector kept one, the turn's steps and minutes (decision 0014).
//
// The server reads the journal from self.db and cuts each line
// (estate/ops/self_view.py, whats_new), so this file only draws.
// Data: GET /api/self/news. Every top-level name starts with `wn` or `WN`.

const WN_URL = "/api/self/news";

const wnRetro = r => r
  ? `<span class="meta">${lgTok(r.steps)} steps${r.minutes != null ? `, ${r.minutes} min` : ""}${r.eval_runs ? `, ${lgPlural(r.eval_runs, "eval run")}` : ""}</span>`
  : "";

function wnRow(e){
  const commit = e.commit ? `<code>${esc(e.commit)}</code>` : `<span class="meta">no commit</span>`;
  const after = e.after ? `<span class="meta">${lgTok(e.after.passed)} passed, ${lgTok(e.after.failed)} failed</span>` : "";
  return `<li class="lg-row"><span class="meta">${esc(e.date)}</span> ${esc(e.line)}
    <span class="meta">${esc(e.outcome)}</span> ${commit} ${after} ${wnRetro(e.retro)}</li>`;
}

VIEWS.whatsnew = lgView(() => {
  const d = lgFetch("self-news", WN_URL, 10000);
  if (!d) return `<div class="lg">${lgLoading("the build journal")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const rows = d.entries || [];
  const body = rows.length
    ? `<ul class="lg-list">${rows.map(wnRow).join("")}</ul>`
    : `<span class="empty">No workshop session has written a journal entry yet.</span>`;
  return `<div class="lg">
    <p class="lg-lede">What Alfred changed in his own code, newest first: one line per workshop session, from the build journal.
      ${uiLink("The Alfred page", "#alfred")} has each entry in full.</p>${uiCard(body)}</div>`;
});
