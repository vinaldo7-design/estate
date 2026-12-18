// The Library's command centre: Donna's workbench (decision 0205).
//
// The shell (centre.js) draws the head, the chat and the call; the chat
// takes 42% here, and on a call her eye takes the chat column. This
// module draws the working surface beside the chat: four tabs, Brief,
// Requests, Shelf and Patterns, from GET /api/centre/library
// (estate/ops/centre_library.py). The chat drives it: "item 2" opens that
// brief item with its sources, "request", "shelf" or "pattern" opens that tab.
//
// Headlines, quotes and links were read from the web: they are shown as text,
// never as markup, and a link opens in a new tab with no referrer. A refused
// request shows its reason and never the words. A null value is drawn as
// "not recorded". Nothing here writes.
//
// Classic script, loaded after centre.js: every top-level name starts with
// clb, every class with clb-. Its styles are views/centre-library.css,
// pinned by evals/deterministic/test_centre_library.py.

const CLB = {tab: "brief", item: null};

function clbNone(){
  return `<span class="clb-none">not recorded</span>`;
}

function clbText(v){
  return v == null || v === "" ? clbNone() : esc(v);
}

function clbTime(iso){
  if (!iso) return clbNone();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return esc(d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}));
}

function clbHost(url){
  try { return new URL(url).host; } catch (e) { return String(url || ""); }
}

function clbLink(url){
  if (!/^https?:\/\//i.test(String(url || ""))) return clbText(url);
  return `<a class="clb-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(clbHost(url))}</a>`;
}

function clbEmpty(what){
  return `<p class="clb-empty">Donna's store holds no ${esc(what)} yet.</p>`;
}

// ---- the tabs -----------------------------------------------------------------------------

function clbSource(s, n){
  return `<div class="clb-source"><div class="clb-source-head"><span class="clb-label">Source ${n}, ${clbText(s.type)}</span>`
    + `${clbLink(s.url)}<span class="clb-dim">published ${clbText(s.published)}</span></div>`
    + (s.quote ? `<blockquote class="clb-quote">${esc(s.quote)}</blockquote>` : "") + `</div>`;
}

function clbItem(i, open){
  const went = i.went === "private" ? "Private channel only" : i.went === "to Fox" ? "On Fox's desk as a proposal" : "";
  const sourcing = i.sourcing ? `<span class="clb-tag">Gordon: ${esc(i.sourcing.word)}</span>` : "";
  const thumb = i.thumb ? `<span class="clb-tag">thumbs ${esc(i.thumb)}</span>` : "";
  const head = `<button type="button" class="clb-item-head" data-clb-item="${esc(i.item)}" aria-expanded="${open}">`
    + `<span class="clb-num">${esc(i.number)}</span><span class="clb-desk">${esc(i.title)}</span>`
    + `<span class="clb-headline">${esc(i.headline)}</span></button>`;
  const meta = `<div class="clb-meta">${i.sources && i.sources[0] ? clbLink(i.sources[0].url) : clbNone()}`
    + `<span class="clb-dim">rests on ${clbText(i.rests_on)}</span>${went ? `<span class="clb-dim">${esc(went)}</span>` : ""}${sourcing}${thumb}</div>`;
  const body = open ? `<p class="clb-why">${clbText(i.why)}</p>`
    + ((i.sources || []).length ? i.sources.map((s, n) => clbSource(s, n + 1)).join("") : `<p>${clbNone()}</p>`) : "";
  return `<li class="clb-item${open ? " clb-open" : ""}">${head}${meta}${body}</li>`;
}

function clbBrief(d){
  const b = d.brief;
  if (!b) return clbEmpty("brief");
  const open = CLB.item != null ? CLB.item : b.opened;
  return `<p class="clb-dim">${clbText(b.day)}, filed ${clbTime(b.filed)}, ${clbText(b.kept)} kept of ${clbText(b.read)}.</p>`
    + (b.items.length ? `<ol class="clb-items">${b.items.map(i => clbItem(i, i.item === open)).join("")}</ol>`
      : `<p class="clb-empty">Nothing was kept for this brief.</p>`);
}

function clbRequests(d){
  const r = d.requests;
  if (!r) return clbEmpty("request");
  if (!r.list.length) return `<p class="clb-empty">No request is filed with her.</p>`;
  return `<table class="clb-table"><thead><tr><th>Id</th><th>Asked by</th><th>Request</th><th>For</th><th>Status</th></tr></thead><tbody>`
    + r.list.map(q => {
      const words = q.question == null ? `<span class="clb-dim">Words withheld. Reason: ${clbText(q.reason)}</span>` : esc(q.question);
      const extra = q.clarify ? `<div class="clb-ask">Her one question: ${esc(q.clarify)}</div>`
        : q.reason && q.question != null ? `<div class="clb-dim">${esc(q.reason)}</div>` : "";
      return `<tr><td class="clb-mono">R-${esc(q.id)}</td><td>${esc(q.asker)}</td><td>${words}${extra}</td>`
        + `<td class="clb-mono">${esc(q.kind)}</td><td><span class="clb-tag">${esc(q.status)}</span></td></tr>`;
    }).join("") + `</tbody></table>`;
}

function clbShelf(d){
  const s = d.shelf;
  if (!s) return clbEmpty("shelf");
  if (!s.list.length) return `<p class="clb-empty">The shelf is empty.</p>`;
  return `<p class="clb-dim">${esc(s.total)} on the shelf, newest ${esc(s.list.length)} shown.</p>`
    + `<table class="clb-table"><tbody>${s.list.map(f => `<tr><td class="clb-desk">${esc(f.title)}</td>`
      + `<td>${esc(f.claim)}</td><td>${clbLink(f.source_url)}<div class="clb-dim">${clbText(f.source_type)}</div></td>`
      + `<td class="clb-mono">${clbTime(f.created_at)}</td></tr>`).join("")}</tbody></table>`;
}

function clbBars(row, weeks){
  const max = Math.max(1, ...row.per_week);
  const w = 12, gap = 4, h = 36;
  const bars = row.per_week.map((n, k) => {
    const bh = Math.round((n / max) * h);
    return `<rect class="clb-bar" x="${k * (w + gap)}" y="${h - bh}" width="${w}" height="${bh}"><title>${esc(weeks[k])}: ${n}</title></rect>`;
  }).join("");
  return `<svg class="clb-spark" viewBox="0 0 ${weeks.length * (w + gap)} ${h}" role="img" aria-label="mentions per week">${bars}</svg>`;
}

function clbPatterns(d){
  const p = d.patterns;
  if (!p) return clbEmpty("topic");
  const rows = (list, word) => list.map(r => `<tr><td>${esc(r.topic)}</td><td>${clbBars(r, p.weeks)}</td>`
      + `<td class="clb-mono">${esc(r.weeks)} wk${r.weeks === 1 ? "" : "s"}, ${esc(r.sites)} site${r.sites === 1 ? "" : "s"}</td><td><span class="clb-tag">${word}</span></td></tr>`).join("");
  if (!p.pattern.length && !p.watching.length) return `<p class="clb-empty">No topic has come back yet.</p>`;
  return `<p class="clb-dim">A pattern is three weeks running from two sites or more; fewer is watching.</p>`
    + `<table class="clb-table"><tbody>${rows(p.pattern, "Pattern")}${rows(p.watching, "Watching")}</tbody></table>`;
}

const CLB_TABS = {brief: clbBrief, requests: clbRequests, shelf: clbShelf, patterns: clbPatterns};

// ---- the bench ----------------------------------------------------------------------------

function clbBench(d){
  const tabs = (d.tabs || []).map(t => `<button type="button" role="tab" class="clb-tab" data-clb-tab="${esc(t.key)}"`
      + ` aria-selected="${t.key === CLB.tab}">${esc(t.label)}<span class="clb-count">${t.count == null ? "" : esc(t.count)}</span></button>`).join("");
  const draw = CLB_TABS[CLB.tab] || clbBrief;
  return `<div class="clb-tabs" role="tablist">${tabs}<span class="clb-driven">the chat opens things here</span></div>`
    + `<section class="clb-surface" role="tabpanel">${draw(d)}</section>`;
}

// What a message to Donna opens here: "item 2" opens that brief item.
function clbRoute(text, data){
  const t = String(text || "").toLowerCase();
  const item = t.match(/\bitem\s*(\d+)/);
  if (item){
    const hit = ((data && data.brief && data.brief.items) || []).find(i => String(i.number) === item[1]);
    return {tab: "brief", item: hit ? hit.item : null};
  }
  if (/\bbrief\b/.test(t)) return {tab: "brief"};
  if (/\brequest|\btonight\b|\bfile it\b|\br-\d+/.test(t)) return {tab: "requests"};
  if (/\bshelf\b/.test(t)) return {tab: "shelf"};
  if (/pattern|tea leaves|building up/.test(t)) return {tab: "patterns"};
  return null;
}

function clbPaint(){
  if (typeof ctrPaint === "function") ctrPaint("library");
}

function clbPick(ev){
  if (!ev.target.closest || !ev.target.closest('.ctr[data-room="library"]')) return;
  const tab = ev.target.closest("[data-clb-tab]");
  const head = ev.target.closest("[data-clb-item]");
  if (tab){ CLB.tab = tab.dataset.clbTab; clbPaint(); }
  else if (head){
    const id = Number(head.dataset.clbItem);
    CLB.item = CLB.item === id ? -1 : id;
    clbPaint();
  }
}

// Donna's cat's eye, as on her phone page: an almond, a slit pupil that narrows.
const CLB_EYE = `<svg class="clb-eye" viewBox="0 0 200 120" role="img" aria-label="Donna's eye">`
  + `<path class="clb-eye-lid" d="M6 60Q100 -20 194 60Q100 140 6 60z"/><circle class="clb-eye-iris" cx="100" cy="60" r="40"/>`
  + `<ellipse class="clb-eye-slit" cx="100" cy="60" rx="7" ry="36"/></svg>`;

let CLB_DATA = null;

if (typeof ctrRoom === "function"){
  ctrRoom("library", {
    build: () => `<div class="clb-grid"><div data-ctr="chat"></div><div class="clb-bench" data-part="bench"></div></div>`,
    paint: (d, set) => { CLB_DATA = d; set("bench", clbBench(d)); },
    sent: text => {
      const r = clbRoute(text, CLB_DATA);
      if (!r) return;
      CLB.tab = r.tab;
      if (r.item != null) CLB.item = r.item;
      clbPaint();
    },
    slash: ["/tonight", "/now", "/standing", "/source", "/shelf"],
    callArt: CLB_EYE,
    callCover: "chat",
  });
  document.addEventListener("click", clbPick);
}
