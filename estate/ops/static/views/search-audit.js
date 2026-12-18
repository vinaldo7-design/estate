// estate dashboard v2: the search audit (#search). One row per web search:
// the kind the model asked for, every backend the route tried with the reason
// it was tried (kind, override or fallback) and how it went, the SearXNG
// engines that answered and the ones that failed. A row opens its turn's
// context ledger. The header shows Tavily's credits this month, its bench,
// and which backend answered how often.
// Data: /api/search-audit, read from the search_route events and
// <home>/search_state.json.

const LG_BACKEND = {tavily: "Tavily", searxng: "SearXNG", duckduckgo: "DuckDuckGo", none: "No backend"};
// An attempt's status as a state tag. The word is the status itself.
const LG_SEARCH_STATE = {answered: "ok", error: "bad", benched: "warn", empty: "warn", skipped: "blocked"};

const lgSearches = n => `${lgTok(n || 0)} ${Number(n) === 1 ? "search" : "searches"}`;

function lgRouteChip(a){
  const name = LG_BACKEND[a.backend] || a.backend;
  const why = [a.decided_by && `decided by ${a.decided_by}`, a.reason,
    a.params && Object.keys(a.params).length ? "sent " + Object.entries(a.params).map(([k, v]) => `${k}=${v}`).join(", ") : ""]
    .filter(Boolean).join(". ");
  const tag = lgState(LG_SEARCH_STATE[a.status] || "blocked", `${name} ${a.decided_by || ""} ${a.status}`, why);
  // A failed attempt's reason is printed beside its tag, not only on hover.
  const said = a.status !== "answered" && a.status !== "skipped" && a.reason
    ? a.reason.replace(/^Tavily monthly limit \(HTTP (\d+)\), benched until (\S+)$/, "HTTP $1, until $2") : "";
  return `<span class="lg-att">${tag}${said ? `<span class="lg-faint">${esc(lgClip(said, 64))}</span>` : ""}</span>`;
}

function lgEngineChips(attempts){
  const sx = attempts.find(a => a.backend === "searxng" && (a.engines_answered || a.unresponsive));
  if (!sx) return `<span class="lg-faint">none recorded</span>`;
  const up = (sx.engines_answered || []).map(e => `<span class="lg-eng">${esc(e)}</span>`);
  const down = (sx.unresponsive || []).map(([e, why]) =>
    `<span class="lg-eng is-down" title="${esc(why || "")}"><s>${esc(e)}</s>${why ? ` <b>${esc(why)}</b>` : ""}</span>`);
  return up.concat(down).join("") || `<span class="lg-faint">none recorded</span>`;
}

VIEWS.search = lgView(() => {
  const win = lgWindow((location.hash.split("/")[1] || ""));
  const data = lgFetch("search:" + win, "/api/search-audit?window=" + win, 5000);
  if (!data) return `<div class="lg">${lgLoading("the search audit")}</div>`;
  if (data.error) return `<div class="lg">${lgFailed(data)}</div>`;
  const s = data.summary || {}, rows = data.searches || [], tav = s.tavily || {};
  const share = s.share || {}, by = s.by_winner || {};
  const band = uiStatBand([
    {label: "Tavily credits this month", value: lgTok(tav.credits), sub: `${esc(tav.month || "")}, counted by Alfred from Tavily's usage field`},
    tav.benched_until
      ? {label: "Tavily", value: "Benched", sub: `HTTP ${esc(tav.bench_status)}, until ${esc(tav.benched_until)}`, tone: "warn"}
      : {label: "Tavily", value: "Available", sub: "no monthly limit hit", tone: "ok"},
    ...["tavily", "searxng", "duckduckgo"].map(k =>
      ({label: `${LG_BACKEND[k]} answered`, value: lgPct(share[k], 0), sub: `${lgSearches(by[k])} of ${lgTok(s.searches)}`})),
    {label: "Every backend failed", value: lgPct(share.none, 0), tone: by.none ? "warn" : "",
     sub: `${lgSearches(by.none)}. ${lgSearches(s.fallbacks)} needed a fallback, ${lgTok(s.overrides)} named a backend`}]);
  const list = rows.map(r => {
    const tag = r.turn_id ? "a" : "div";
    const href = r.turn_id ? ` href="${lgTurnHref(r.turn_id)}"` : "";
    const chips = `<span class="lg-chip">${esc(r.kind)}</span>${r.time_range ? `<span class="lg-chip">past ${esc(r.time_range)}</span>` : ""}`;
    return `<${tag} class="lg-grow lg-srow"${href}>
      <span class="lg-cap">${lgWhen(r.ts)}</span>
      <span class="lg-sq"><span class="lg-mono">${esc(r.query)}</span>${r.user_message ? `<span class="lg-dim lg-tmsg">${esc(r.user_message)}</span>` : r.turn_id ? "" : `<span class="lg-faint">outside a turn</span>`}</span>
      <span class="lg-route lg-kind">${chips}</span>
      <span class="lg-route lg-atts">${(r.attempts || []).map(lgRouteChip).join("")}</span>
      <span class="lg-route">${lgEngineChips(r.attempts || [])}</span>
      <span class="lg-num lg-mono">${lgTok(r.credits)}</span></${tag}>`;
  }).join("");
  return `<div class="lg">${band}${lgWindowTabs("search", win)}
    <p class="lg-lede">Each web search tries backends in the order its kind sets: news starts at Tavily, reference starts at SearXNG's encyclopedia and paper engines, and general follows ESTATE_SEARCH_ORDER. A tag reads backend, why it was tried, and what happened. A row opens the turn's context ledger.</p>
    <div><div class="lg-grow lg-srow is-head"><span class="lg-cap">When</span><span class="lg-cap">Query</span><span class="lg-cap">Kind</span>
      <span class="lg-cap">Route</span><span class="lg-cap">SearXNG engines</span><span class="lg-cap lg-num">Credits</span></div>${list}</div>
    ${rows.length ? "" : uiNotice("note", "No web search is recorded in this window.")}</div>`;
});
