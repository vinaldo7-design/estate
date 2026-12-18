// The Manor's command centre: Alfred (decision 0201), option A, conversation
// with instruments.
//
// Left: today's threads with him (pick one to read it), a search over what
// either of you said, and how many older threads there are. Centre: the
// shell's chat with Alfred, with each request waiting for your word drawn
// inline at the time he asked, Approve and Decline on it. Right: Now, Needs
// you (Fox's merges marked and sent to the Wing), Next, four numbers with a
// 7-day line, and In depth.
//
// Data: GET /api/centre/manor?thread=&q= (estate/ops/centre_manor.py). Approve
// and Decline post to the approvals routes that exist, as views/command.js
// does. Top-level names start with ctrManor or CTR_MANOR; classes ctm-.

const CTR_MANOR = {thread: "", q: "", busy: 0, note: ""};

function ctrManorQuery(){
  const p = [];
  if (CTR_MANOR.thread) p.push("thread=" + encodeURIComponent(CTR_MANOR.thread));
  if (CTR_MANOR.q) p.push("q=" + encodeURIComponent(CTR_MANOR.q));
  return p.length ? "?" + p.join("&") : "";
}

function ctrManorReread(){ lgStale("centre-manor"); lgRedraw(); }

function ctrManorPick(id){ CTR_MANOR.thread = String(id || ""); CTR_MANOR.q = ""; ctrManorReread(); }

let ctrManorTyping = 0;
function ctrManorSearch(value){
  clearTimeout(ctrManorTyping);
  ctrManorTyping = setTimeout(() => { CTR_MANOR.q = String(value || "").trim(); ctrManorReread(); }, 300);
}

async function ctrManorAct(id, verb){
  CTR_MANOR.busy = Number(id); CTR_MANOR.note = "";
  ctrManorReread();
  let out;
  try { out = await postJSON("/api/approvals/" + Number(id) + "/" + verb, {}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  CTR_MANOR.busy = 0;
  CTR_MANOR.note = (out && out.error) || "";
  lgStale("approvals"); lgStale("command");
  if (typeof lgApprovalsBadge === "function") lgApprovalsBadge();
  ctrManorReread();
}

// ---- the left rail ----------------------------------------------------------------

function ctrManorThreads(t, picked){
  if (t == null) return ctrHead("Today") + `<p class="ctr-empty">Threads: ${ctrNone()}</p>`;
  const rows = t.today.map(r => `<li><button type="button" class="ctm-thread${r.id === picked ? " ctm-on" : ""}"
      onclick="ctrManorPick(${esc(JSON.stringify(r.id))})" aria-current="${r.id === picked ? "true" : "false"}">
      <time>${esc(ctrClock(r.last_at))}</time><span class="ctm-title">${r.title ? esc(r.title) : ctrNone()}</span>
      <span class="ctm-sub">${esc((r.sources || []).join(", ") || "chat")} &middot; ${Number(r.lines)} lines</span></button></li>`).join("");
  return ctrHead("Today", `${t.today.length} threads`)
    + (rows ? `<ul class="ctm-list">${rows}</ul>` : `<p class="ctr-empty">No thread with him in the last 24 hours.</p>`)
    + (t.older ? `<p class="ctm-older">${Number(t.older)} older threads</p>` : "");
}

function ctrManorHits(s){
  if (!s) return "";
  if (s.hits == null) return ctrHead("Found") + `<p class="ctr-empty">${ctrNone()}</p>`;
  const rows = s.hits.map(h => `<li><button type="button" class="ctm-thread" onclick="ctrManorPick(${esc(JSON.stringify(h.thread))})">
      <time>${esc(ctrClock(h.at))}</time><span class="ctm-sub">${h.who === "you" ? "You" : "Alfred"}</span>
      <span class="ctm-title">${esc(h.text)}</span></button></li>`).join("");
  return ctrHead("Found", `${s.hits.length} lines`) + (rows ? `<ul class="ctm-list">${rows}</ul>` : `<p class="ctr-empty">Nothing matches "${esc(s.q)}".</p>`);
}

// ---- the right rail -----------------------------------------------------------------

function ctrManorNow(n){
  const w = n && n.where, desk = n && n.desk;
  const doing = w ? (w.active ? `${esc(w.doing || "Working")} <span class="ctm-sub">in the ${esc(w.room)}</span>`
                              : `Ready <span class="ctm-sub">in the ${esc(w.room)}</span>`) : ctrNone();
  const facts = desk ? [["sorted", "mail sorted"], ["needs_you", "need a reply"], ["nudges", "nudges unseen"]]
    .filter(([k]) => desk[k] != null).map(([k, l]) => `<span><b>${Number(desk[k])}</b> ${l}</span>`).join("") : "";
  const next = desk && desk.next && desk.next.name ? `<p class="ctm-sub">Next check: ${esc(desk.next.name)} ${esc(ctrClock(desk.next.at))}</p>` : "";
  return ctrHead("Now", esc(ctrClock(new Date().toISOString()))) + `<p class="ctm-doing">${doing}</p>`
    + (facts ? `<p class="ctm-facts">${facts}</p>` : "") + next;
}

function ctrManorVerdict(w){
  if (w.merge) return `<a class="ctr-bt" href="#centre/wing">Open in the Wing</a>`;
  const off = CTR_MANOR.busy === Number(w.id) ? " disabled" : "";
  return `<button type="button" class="ctr-bt ctm-yes" onclick="ctrManorAct(${Number(w.id)}, 'approve')"${off}>Approve</button>`
    + `<button type="button" class="ctr-bt" onclick="ctrManorAct(${Number(w.id)}, 'decline')"${off}>Decline</button>`;
}

function ctrManorWaiting(list){
  if (list == null) return ctrHead("Needs you") + `<p class="ctr-empty">${ctrNone()}</p>`;
  const rows = list.map(w => `<li class="ctm-req"><span class="ctm-n">${Number(w.id)}</span>
      <div><p class="ctm-title">${esc(w.summary || w.tool)}</p>
      <p class="ctm-sub">${w.merge ? "Wing, Fox's merge" : esc(w.tool)} &middot; asked ${esc(ctrClock(w.asked_at))}</p>
      <div class="ctm-btns">${ctrManorVerdict(w)}</div></div></li>`).join("");
  const note = CTR_MANOR.note ? `<p class="ctr-said" role="status">${esc(CTR_MANOR.note)}</p>` : "";
  return ctrHead("Needs you", `<b>${list.length}</b>`) + note
    + (rows ? `<ul class="ctm-list">${rows}</ul>` : `<p class="ctr-empty">Nothing waits for your word.</p>`);
}

function ctrManorNext(d){
  if (d == null) return ctrHead("Next") + `<p class="ctr-empty">${ctrNone()}</p>`;
  const who = {you: "", alfred: "Alfred", fox: "Fox"};
  const rows = (d.events || []).map(e => `<li class="ctm-next"><time>${esc(ctrClock(e.start))}</time>
      <span>${esc(e.title)}${who[e.who] ? ` <span class="ctm-sub">${who[e.who]}</span>` : ""}</span></li>`).join("");
  return ctrHead("Next", "24 hours") + (rows ? `<ul class="ctm-list">${rows}</ul>` : `<p class="ctr-empty">Nothing on the calendar or the schedule.</p>`);
}

// A 7-day line: the days as points, the last one marked.
function ctrManorSpark(series){
  const w = 96, h = 24, max = Math.max(1, ...series);
  const pts = series.map((v, i) => [(i * w / (series.length - 1)).toFixed(1), (h - 2 - (v / max) * (h - 4)).toFixed(1)]);
  const last = pts[pts.length - 1];
  return `<svg class="ctm-spark" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts.map(p => p.join(",")).join(" ")}"/>`
    + `<circle cx="${last[0]}" cy="${last[1]}" r="2"/></svg>`;
}

function ctrManorNumbers(list){
  const cells = (list || []).map(n => {
    const s = n.series;
    const val = s == null ? ctrNone() : `<b class="ctm-big">${Number(s[s.length - 1])}</b> <span class="ctm-sub">${esc(n.unit)}</span>`;
    const label = s == null ? "" : `, ${s.join(", ")} over 7 days`;
    return `<div class="ctm-num" aria-label="${esc(n.label)}${esc(label)}"><span class="ctr-cap">${esc(n.label)}</span>${val}${s == null ? "" : ctrManorSpark(s)}</div>`;
  }).join("");
  return ctrHead("Key numbers", "7 days") + `<div class="ctm-nums">${cells}</div>`;
}

// ---- inline cards: each request waiting, at the time he asked -------------------------

function ctrManorRows(d){
  return (d.waiting || []).map(w => ({
    at: w.asked_at,
    html: `<div class="ctr-card ctm-card"><span class="ctr-cap">${w.merge ? "Fox's merge" : "Request " + Number(w.id)} &middot; waiting</span>
      <p class="ctm-title">${esc(w.summary || w.tool)}</p><p class="ctm-sub">${esc(w.tool)} &middot; asked ${esc(ctrClock(w.asked_at))}</p>
      <div class="ctm-btns">${ctrManorVerdict(w)}</div></div>`}));
}

// Alfred's orb: always glowing, a slow breath; reduced motion holds it still.
const CTR_MANOR_ORB = `<svg viewBox="0 0 200 200"><defs><radialGradient id="ctm-orb-g" cx="50%" cy="45%" r="55%">
  <stop offset="0" stop-color="var(--room-manor-ink)"/><stop offset=".45" stop-color="var(--room-manor-accent)"/>
  <stop offset="1" stop-color="var(--room-manor-fill)" stop-opacity="0"/></radialGradient></defs>
  <circle class="ctm-halo" cx="100" cy="100" r="92"/><circle class="ctm-ring" cx="100" cy="100" r="74"/>
  <circle class="ctm-orb" cx="100" cy="100" r="58" fill="url(#ctm-orb-g)"/></svg>`;

ctrRoom("manor", {
  slash: ["/brief", "/mail", "/in-tray", "/remember", "/draft"],
  callArt: CTR_MANOR_ORB,
  callCover: "page",
  query: ctrManorQuery,
  rows: ctrManorRows,
  build: () => `
    <div class="ctm-grid">
      <aside class="ctm-rail ctr-scroll" aria-label="Threads with Alfred">
        <label class="ctr-label" for="ctm-search">Search what he said</label>
        <input id="ctm-search" class="ctr-input ctm-search" type="search" autocomplete="off" oninput="ctrManorSearch(this.value)">
        <section class="ctr-mod" data-part="hits" hidden></section>
        <section class="ctr-mod" data-part="threads"></section>
      </aside>
      <div data-ctr="chat"></div>
      <aside class="ctm-rail ctr-scroll" aria-label="Alfred's instruments">
        <section class="ctr-mod" data-part="now"></section>
        <section class="ctr-mod" data-part="waiting"></section>
        <section class="ctr-mod" data-part="next"></section>
        <section class="ctr-mod" data-part="numbers"></section>
        <a class="ctr-depth ctm-depth" href="#indepth/manor">In depth: the ledger, the loop, the rules &rarr;</a>
      </aside>
    </div>`,
  paint(d, set){
    if (!CTR_MANOR.thread && d.chat && d.chat.thread) CTR_MANOR.thread = d.chat.thread;
    set("hits", ctrManorHits(d.search));
    set("threads", ctrManorThreads(d.threads, d.chat && d.chat.thread));
    set("now", ctrManorNow(d.now));
    set("waiting", ctrManorWaiting(d.waiting));
    set("next", ctrManorNext(d.next));
    set("numbers", ctrManorNumbers(d.numbers));
  },
  // a message goes to his live conversation, so the newest thread is shown after it
  sent(){ CTR_MANOR.thread = ""; },
});
