// estate dashboard: the People page (#people). One card per person Alfred
// knows about: who they are to the owner, the facts with their source, the
// last mention, and the open promises either way.
// docs/decisions/0055-people-book.md says how a subject counts as a person
// and how name variants merge; the server does both (estate/memory/people.py),
// so this file only draws. Data: GET /api/people. The page is read-only.

function pplFact(f){
  const src = f.origin ? `from ${f.origin}, waiting on your word` : f.source === "user" ? "you told Alfred" : "from a conversation";
  return `<li class="pp-fact"><span class="pp-text">${esc(f.content)}</span>
    <span class="pp-meta">${esc(src)}${f.confirmed ? " · confirmed" : ""} · ${esc(f.learnt || "")}${
      (f.episode_ids || []).length ? " · episode " + f.episode_ids.map(esc).join(", ") : ""}</span></li>`;
}

function pplPromise(p){
  const due = p.due ? ` · due ${esc(p.due)}` : "";
  const third = p.status === "waiting" ? ` · waiting, from ${esc(p.origin || "someone else's text")}` : "";
  return `<li class="pp-promise"><span class="pp-text">${esc(p.line)}</span>
    <span class="pp-meta">#${esc(p.id)} · ${esc(p.way)}${due}${third}</span></li>`;
}

function pplCard(c){
  const who = c.relation && c.relation.word
    ? `<p class="pp-rel">${esc(c.relation.word)} <span class="pp-meta">(${esc(c.relation.fact)})</span></p>` : "";
  const also = (c.variants || []).length > 1 ? ` · also written ${c.variants.map(esc).join(", ")}` : "";
  // decision 0057: Parents links to Mum and Dad, and they back to it
  const linked = (c.linked || []).length ? `<p class="pp-meta">See also ${c.linked.map(esc).join(", ")}</p>` : "";
  const maybe = (c.maybe || []).length
    ? uiNotice("note", "Might be " + c.maybe.map(esc).join(" or ") + ". Alfred does not merge a first name that fits two people.") : "";
  const promises = (c.promises || []).length
    ? `<h3 class="pp-h">Promises</h3><ul class="pp-list">${c.promises.map(pplPromise).join("")}</ul>` : "";
  return `<article class="pp-card">
    <header class="pp-head"><span class="pp-name">${esc(c.name)}</span>
      <span class="pp-meta">last mentioned ${esc(c.last_mention || "unknown")}${also}</span></header>
    ${who}${linked}${maybe}
    <h3 class="pp-h">Facts</h3><ul class="pp-list">${(c.facts || []).map(pplFact).join("")}</ul>
    ${promises}</article>`;
}

VIEWS.people = lgView(() => {
  const d = lgFetch("people", "/api/people", 30000);
  if (!d) return `<div class="lg">${lgLoading("the people book")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const people = d.people || [], n = d.counts || {};
  const list = people.length ? people.map(pplCard).join("")
    : `<p class="lg-lede">Nobody yet. A person appears here once a fact about them says who they are, or a promise names them.</p>`;
  return `<div class="lg">
    ${lgSec("People", `${lgTok(n.people || 0)} people, ${lgTok(n.facts || 0)} facts, ${lgTok(n.open_promises || 0)} open promises`)}
    <div class="pp-grid">${list}</div></div>`;
});
