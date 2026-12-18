// The Approvals sheet, on Fox's face only (decision 0273): every Fox build
// that waits for Mr Nair, newest first,
// each opening to one full card (decision 0232). Fox says what he built,
// Gordon says what he checked, then the facts and the two buttons. The page
// only reads what the Mac stored; it never asks a model.
//
// Approve and Decline reuse the Files buttons (data-act approve and decline),
// so phVerdict posts to the same endpoints, asks for a decline reason and
// shows "Approve anyway" on a blocked card. Each card is a .ph-swipe, so the
// swipe works here too.

const PH_BD_WAIT = {
  fox: "Fox is still writing this up.",
  gordon: "Gordon is still writing this up.",
  reviewing: "Gordon is still reviewing this build.",
  none: "Gordon did not review this build.",
};
const PHB = {open: null};

function bdEsc(s){
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function bdWhen(iso){
  return typeof phWhen === "function" ? phWhen(iso) : String(iso || "");
}

// The waiting Fox builds: pending merge cards, newest first.
function bdWaiting(requests){
  return (requests || [])
    .filter(r => r && r.tool === "merge_pr" && r.status === "pending")
    .sort((a, b) => (b.id || 0) - (a.id || 0));
}

// Decision 0273: builds are Fox's duty, so they show on his face and no other.
function bdShownOn(face, requests){
  return face === "fox" ? bdWaiting(requests) : [];
}

// Decision 0273: the four parts of Fox's "For Mr Nair" block, in order.
const BD_PARTS = [
  ["changes", "What changes for you"],
  ["try", "How to try it"],
  ["wrong", "What could go wrong"],
  ["undo", "Undo"],
];

// The block as four headed parts, "How to try it" as a numbered list.
function bdParts(p){
  return BD_PARTS.map(([key, head]) => {
    const v = p[key];
    if (!v || (Array.isArray(v) && !v.length)) return "";
    const body = Array.isArray(v)
      ? `<ol class="ph-bd-steps">${v.map(s => `<li>${bdEsc(s)}</li>`).join("")}</ol>`
      : `<p class="ph-bd-text">${bdEsc(v)}</p>`;
    return `<h4 class="ph-bd-head">${head}</h4>${body}`;
  }).join("");
}

// Fox's paragraph: the four parts when he wrote them, else his sentences
// with the Undo and Touches lines apart (cards from before decision 0273).
function bdFox(b){
  const parts = b && b.for_mr_nair && typeof b.for_mr_nair === "object" ? bdParts(b.for_mr_nair) : "";
  if (parts) return parts;
  if (!b || !b.fox) return `<p class="ph-bd-wait">${PH_BD_WAIT.fox}</p>`;
  const rows = String(b.fox).split("\n").map(s => s.trim()).filter(Boolean);
  const said = rows.filter(s => !/^(undo|touches):/i.test(s));
  const tail = rows.filter(s => /^(undo|touches):/i.test(s));
  return `<p class="ph-bd-text">${bdEsc(said.join(" "))}</p>`
    + tail.map(s => `<p class="ph-bd-line">${bdEsc(s)}</p>`).join("");
}

// Decision 0272: the gate's one decision, as the server built it. The
// headline, up to three plain reasons, where the build sits, and the numbered
// findings Fox acts on, folded away.
function bdVerdict(v){
  if (!v || !v.headline) return "";
  const why = (v.why || []).length
    ? `<p class="ph-bd-label">Why</p><ul class="ph-bd-why">` + v.why.map(w => `<li>${bdEsc(w)}</li>`).join("") + `</ul>` : "";
  const strip = (v.pipeline || []).length
    ? `<ol class="ph-bd-pipe">` + v.pipeline.map(p => `<li data-state="${bdEsc(p.state)}">${bdEsc(p.label)}</li>`).join("") + `</ol>` : "";
  const found = v.findings || [];
  const fox = found.length
    ? `<details class="ph-bd-full"><summary>Details for Fox</summary><ul>`
      + found.map(f => `<li><b>${bdEsc(f.id)}</b> ${bdEsc(f.for_owner)}`
        + (f.where ? `<br>Where: ${bdEsc(f.where)}` : "")
        + (f.expected ? `<br>Done looks like: ${bdEsc(f.expected)}` : "")
        + (f.check ? `<br>Check: ${bdEsc(f.check)}` : "") + `</li>`).join("")
      + `</ul></details>` : "";
  return `<p class="ph-bd-head">${bdEsc(v.headline)}</p>` + why + strip + fox;
}

// Gordon's paragraph: his one word, his sentences, his lines one tap away.
function bdGordon(b){
  if (!b) return `<p class="ph-bd-wait">${PH_BD_WAIT.gordon}</p>`;
  if (b.gordon_pending) return `<p class="ph-bd-wait">${PH_BD_WAIT.reviewing}</p>`;
  if (!b.gordon_word) return `<p class="ph-bd-wait">${PH_BD_WAIT.none}</p>`;
  if (b.headline) {
    return `<p class="ph-bd-word" data-word="${bdEsc(b.gordon_word)}">${bdEsc(b.gordon_word)}</p>` + bdVerdict(b)
      + (b.gordon ? `<p class="ph-bd-text">${bdEsc(b.gordon)}</p>` : "");
  }
  const lines = b.lines || [];
  const full = lines.length
    ? `<details class="ph-bd-full"><summary>See Gordon's full verdict</summary><ul>`
      + lines.map(l => `<li><b>${bdEsc(l.word)}</b> ${bdEsc(l.what)}: ${bdEsc(l.reason)}</li>`).join("")
      + `</ul></details>` : "";
  return `<p class="ph-bd-word" data-word="${bdEsc(b.gordon_word)}">${bdEsc(b.gordon_word)}</p>`
    + (b.gordon ? `<p class="ph-bd-text">${bdEsc(b.gordon)}</p>` : `<p class="ph-bd-wait">${PH_BD_WAIT.gordon}</p>`)
    + full;
}

function bdFacts(b){
  const t = b.tests || {}, url = String(b.url || "");
  const tests = t.passed != null ? `${t.passed} passed, ${t.failed || 0} failing` : "not recorded";
  const link = /^https:\/\/github\.com\//.test(url)
    ? `<a href="${bdEsc(url)}" target="_blank" rel="noopener">PR ${bdEsc(String(b.pr))}</a>` : `PR ${bdEsc(String(b.pr))}`;
  return `<dl class="ph-bd-facts">`
    + `<dt>Tests</dt><dd>${bdEsc(tests)}</dd>`
    + `<dt>Pull request</dt><dd>${link}</dd>`
    + `<dt>Job</dt><dd>${b.job != null ? bdEsc(String(b.job)) : "none"}</dd>`
    + `<dt>Built</dt><dd>${bdEsc(bdWhen(b.built_at))}</dd></dl>`;
}

// One full card, top to bottom: Fox, Gordon, the facts, the buttons.
function bdCard(r){
  const b = r.build || {pr: (r.args || {}).pr, url: (r.args || {}).url, title: (r.args || {}).title};
  return `<article class="ph-bd-card ph-swipe" data-id="${r.id}">`
    + `<button type="button" class="ph-b ph-line ph-bd-back" data-act="bd-list" data-id="${r.id}">All builds</button>`
    + `<h2 class="ph-bd-title">${bdEsc(b.title || "A build from Fox")}</h2>`
    + `<section class="ph-bd-part"><h3>What I built <span class="ph-bd-who">Fox</span></h3>${bdFox(r.build)}</section>`
    + `<section class="ph-bd-part"><h3>What I checked <span class="ph-bd-who">Gordon</span></h3>${bdGordon(r.build)}</section>`
    + bdFacts(b)
    + `<div class="ph-bd-act">`
    + `<button type="button" class="ph-b ph-line ph-bd-big" data-act="decline" data-id="${r.id}">Decline</button>`
    + `<button type="button" class="ph-b ph-fill ph-bd-big" data-act="approve" data-id="${r.id}">Approve</button></div>`
    + `<p class="ph-hint">Swipe right to approve, left to decline</p></article>`;
}

// One row of the list: the title, Gordon's word, and a tap to open.
function bdItem(r){
  const b = r.build || {}, a = r.args || {};
  const word = b.gordon_pending ? "Reviewing" : (b.gordon_word || "");
  return `<li class="ph-bd-item ph-swipe" data-id="${r.id}">`
    + `<button type="button" class="ph-bd-open" data-act="bd-open" data-id="${r.id}">`
    + `<span class="ph-bd-title">${bdEsc(b.title || a.title || "A build from Fox")}</span>`
    + `<span class="ph-bd-meta">PR ${bdEsc(String(b.pr ?? a.pr ?? ""))}${word ? ` · ${bdEsc(word)}` : ""}</span>`
    + `</button></li>`;
}

// The sheet's inner HTML for `requests`, with card `open` shown if it waits.
function bdSheet(requests, open){
  const waiting = bdWaiting(requests);
  const card = waiting.find(r => r.id === open);
  if (card) return bdCard(card);
  return waiting.length
    ? `<ol class="ph-bd-list">${waiting.map(bdItem).join("")}</ol>`
    : `<p class="ph-note">No build from Fox waits for you.</p>`;
}

function phBuilds(){
  const pane = document.getElementById("ph-builds");
  if (!pane) return;
  const approvals = (typeof PH !== "undefined" && PH.approvals) || null;
  if (!approvals){ pane.innerHTML = phSheetHead("Approvals") + `<p class="ph-note">Fetching the builds from the Mac.</p>`; return; }
  const shown = bdShownOn(typeof PH !== "undefined" ? PH.face : "", approvals.requests);
  const n = shown.length;
  pane.innerHTML = phSheetHead("Approvals", n ? `${n} waiting` : "") + bdSheet(shown, PHB.open);
}

function phBuildsAct(act, id){
  PHB.open = act === "bd-open" ? id : null;
  phBuilds();
}

if (typeof module !== "undefined") module.exports = {PH_BD_WAIT, PHB, BD_PARTS, bdWaiting, bdShownOn, bdParts, bdFox, bdVerdict, bdGordon, bdFacts, bdCard, bdItem, bdSheet};
