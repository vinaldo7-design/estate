// The Estate's shell (decision 0086, step 1 of 7): the top bar on every page.
//
// index.html holds the bar: the name, the seven tabs, an empty box for the
// agents and an empty clock, and since decision 0145 the four rooms. This
// file does four things to it (the fourth: on a room's in-depth page it
// lights that room's link, and no tab):
//
//   1. lights the tab the current page belongs to. Each rail link names its
//      tab in data-tab, so the home of every old page is written once, in
//      index.html, and design/estate.css hides the rail links of other tabs.
//   2. fills the agents' box from GET /api/estate: each agent's state, and
//      the model that really served him (estate/ops/housekeeping.py reads it from
//      the trace). A value the server does not know is left out, and a failed
//      read empties the box: nothing on the bar is a sample or a leftover.
//   3. keeps the clock.
//
// Classic script, shared global scope: every top-level name starts with est or EST.

const EST_POLL_MS = 15000;
// A page with no rail link of its own lights the tab of the page it opens from.
const EST_PARENT = {turn: "turns", ops: "observability"};
const EST_ROOMS = ["manor", "wing", "library", "precinct"];

function estView(){
  const [view, sub] = (location.hash || "#command").slice(1).split("/");
  // main.js sends the old #observability/evals link to the Evals page.
  if (view === "observability" && sub === "evals") return "evals";
  return EST_PARENT[view] || view;
}

function estTab(){
  const links = [...document.querySelectorAll("#nav a[data-v]")];
  const link = links.find(a => a.dataset.v === estView()) || links.find(a => a.dataset.v === "overview");
  return link ? link.dataset.tab || "" : "";
}

// The room whose in-depth page is open (decision 0145), or "" on any other
// page. An unknown room draws the Manor, as views/indepth.js does.
function estRoom(){
  const [view, sub] = (location.hash || "#command").slice(1).split("/");
  if (view !== "indepth" && view !== "centre") return "";   // decision 0200: and its command centre
  return EST_ROOMS.includes(sub) ? sub : "manor";
}

function estLight(links, lit){
  document.querySelectorAll(links).forEach(a => {
    if (lit(a)) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

function estMark(){
  // The page itself, so design/estate.css can give Command the dock's place
  // (decision 0088: the channel is where he talks on that page).
  const page = estView();
  if (document.body.dataset.page !== page) document.body.dataset.page = page;
  const tab = estTab();
  const room = estRoom();
  if (document.body.dataset.tab === tab && document.body.dataset.room === room) return;
  document.body.dataset.tab = tab;
  document.body.dataset.room = room;
  // A room's page lights its room and no tab: it belongs to none of the seven.
  estLight("#estate-tabs a", a => !room && a.dataset.tab === tab);
  estLight("#estate-rooms a", a => a.dataset.room === room);
}

function estAgentHtml(a){
  // four agents share the bar, so "ready" is left unsaid: a name alone is ready
  const said = a.state === "ready" ? [] : [a.state];
  if (a.job != null) said.push(`job ${a.job}`);
  if (a.step) said.push(`step ${a.step}`);
  const model = a.model_tag ? `<em class="est-model" title="${esc(a.model)}">${esc(a.model_tag)}</em>` : "";
  return `<span class="est-agent" data-agent="${esc(a.agent)}"><b>${esc(a.name)}</b> ${esc(said.join(", "))}${model}</span>`;
}

function estDrawAgents(data){
  const box = document.getElementById("estate-agents");
  if (!box) return;
  const list = (data && Array.isArray(data.agents)) ? data.agents : [];
  // decision 0276: a permission prompt waiting on the Mac, said in plain words
  const notices = (data && Array.isArray(data.notices)) ? data.notices : [];
  const html = list.map(estAgentHtml).join("")
    + notices.map(n => `<span class="est-notice" role="alert">${esc(n)}</span>`).join("");
  if (box.innerHTML !== html) box.innerHTML = html;
  box.hidden = !list.length && !notices.length;
}

// `background` is true on the timer's reads, so the gateway can tell them
// from a person opening the page.
function estLoad(background){
  if (background && document.hidden) return;
  fetch("/api/estate", background ? {headers: {"X-Alfred-Background": "1"}} : {})
    .then(r => r.ok ? r.json() : null)
    .then(estDrawAgents)
    .catch(() => estDrawAgents(null));
}

function estClock(){
  const el = document.getElementById("estate-clock");
  if (!el) return;
  const now = new Date();
  const text = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
  if (el.textContent !== text){ el.textContent = text; el.dateTime = text; }
}

// Some pages change the address without a hashchange (history.replaceState),
// so the tab is checked again on the clock's tick. Both only touch the page
// when their answer changed.
function estTick(){ estClock(); estMark(); }

function estStart(){
  estMark();
  estClock();
  estLoad(false);
  window.addEventListener("hashchange", estMark);
  setInterval(estTick, 1000);
  setInterval(() => estLoad(true), EST_POLL_MS);
}
estStart();
