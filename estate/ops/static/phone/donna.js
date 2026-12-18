// Donna's page on the phone (decision 0121; the design was locked by Mr Nair
// on 2026-12-11). One scrolling column drawn from GET /phone/api/donna.
//
//   selEye(desks, share)   the cat's eye, as SVG: one fibre per source read,
//                          grouped by desk clockwise from the top; a desk that
//                          put an item in the brief is bright; the pupil
//                          widens with the share of the night budget spent
//   selPage(d, ui)         the whole column as HTML, from the data alone
//
// Both are pure, so the evals run them in node. Every mark carries data: a
// value the Mac did not send draws nothing. Every string from her store is
// escaped; a headline is text she read on the web, never markup.
//
// The rest wires the page into the app through peers.js: loading, the chips,
// the thumbs, her reports and his answers. It calls phApi, phEl, phEsc and
// phToast from phone.js only at run time.

const SEL = {data: null, key: "", desk: "", all: false, busy: false};
const SEL_POLL_MS = 30000, SEL_RUN_MS = 8000;
const SEL_THUMB = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 9l3.5-6 1.2.4c.8.3 1.2 1.1 1 1.9L11 8h4.5c1 0 1.7.9 1.5 1.9l-1.2 5.3c-.2.8-.9 1.3-1.7 1.3H6zM6 9H3v7.5h3"/></svg>';
const SEL_LID = "M4 132C58 14 252 -2 324 80C274 222 78 240 4 132Z";

function selEsc(s){
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}
function selPolar(cx, cy, r, a){ return [cx + r * Math.sin(a), cy - r * Math.cos(a)]; }
function selN(n){ return Number(n).toFixed(1); }

// Share of the night budget spent, 0 to 1, or null when either figure is missing.
function selShare(run){
  if (!run || !(run.budget > 0) || !(run.tokens >= 0)) return null;
  return Math.min(1, run.tokens / run.budget);
}

// The eye. `desks` is [{short, read, kept}], in the page's fixed order, desks
// with nothing read already left out. `share` is selShare's answer.
function selEye(desks, share){
  const total = desks.reduce((s, d) => s + d.read, 0);
  if (!total) return "";
  const cx = 164, cy = 112, r0 = 24, r1 = 64, gap = desks.length > 1 ? 0.09 : 0;
  let a = 0, fibres = "", labels = "";
  for (const d of desks){
    const w = d.read / total * Math.PI * 2, a0 = a + gap / 2, a1 = a + w - gap / 2, on = d.kept > 0 ? " sel-on" : "";
    for (let i = 0; i < d.read; i++){
      const t = a0 + (a1 - a0) * (d.read === 1 ? 0.5 : i / (d.read - 1));
      const [x0, y0] = selPolar(cx, cy, r0 + (i % 2 ? 3 : 0), t), [x1, y1] = selPolar(cx, cy, r1 - (i % 3 ? 0 : 4), t);
      fibres += `<path class="sel-f${on}" d="M${selN(x0)} ${selN(y0)}L${selN(x1)} ${selN(y1)}"/>`;
    }
    const [bx0, by0] = selPolar(cx, cy, r1 + 4, a0), [bx1, by1] = selPolar(cx, cy, r1 + 4, Math.min(a1, a0 + Math.PI * 2 - 0.001));
    fibres += `<path class="sel-arc${on}" d="M${selN(bx0)} ${selN(by0)}A${r1 + 4} ${r1 + 4} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${selN(bx1)} ${selN(by1)}"/>`;
    const [lx, ly] = selPolar(cx, cy, r1 + 19, (a0 + a1) / 2);
    labels += `<text class="${on.trim()}" x="${selN(lx)}" y="${selN(ly + 4)}" text-anchor="${lx > cx + 8 ? "start" : lx < cx - 8 ? "end" : "middle"}">`
      + `${selEsc(d.short)} ${d.read}</text>`;
    a += w;
  }
  const pw = 4 + (share ?? 0) * 20;
  const bright = desks.filter(d => d.kept > 0).map(d => d.short);
  const said = `A cat's eye. ${total} source${total === 1 ? "" : "s"} read across ${desks.length} desk${desks.length === 1 ? "" : "s"}: `
    + desks.map(d => `${d.short} ${d.read}`).join(", ") + ". "
    + (bright.length ? `In the brief: ${bright.join(", ")}.` : "Nothing made the brief.")
    + (share === null ? "" : ` ${Math.round(share * 100)} percent of the night budget spent.`);
  return `<svg class="sel-eye" viewBox="0 0 328 224" role="img" aria-label="${selEsc(said)}">`
    + `<defs><clipPath id="sel-lid"><path d="${SEL_LID}"/></clipPath>`
    + '<radialGradient id="sel-ir"><stop offset="0" class="sel-iris-in"/><stop offset="1" class="sel-iris-out"/></radialGradient></defs>'
    + `<path class="sel-lid" d="${SEL_LID}"/><g clip-path="url(#sel-lid)"><circle cx="${cx}" cy="${cy}" r="${r1 + 6}" fill="url(#sel-ir)"/>${fibres}`
    + `<path class="sel-pupil" d="M${cx} ${cy - 58}C${selN(cx + pw)} ${cy - 20} ${selN(cx + pw)} ${cy + 20} ${cx} ${cy + 58}`
    + `C${selN(cx - pw)} ${cy + 20} ${selN(cx - pw)} ${cy - 20} ${cx} ${cy - 58}Z"/></g>`
    + `<path class="sel-rim" d="${SEL_LID}"/><path class="sel-rim" d="M324 80L328 70M4 132L0 140"/>${labels}</svg>`;
}

function selClock(iso){
  const d = iso ? new Date(iso) : null;
  return !d || isNaN(d) ? "" : `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
function selTokens(n){
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n);
}

function selItem(i){
  const up = i.thumb === "up", down = i.thumb === "down";
  return `<div class="sel-it"><div class="sel-it-m"><span class="sel-tag sel-o">${selEsc(i.title)}</span>`
    + (i.went ? `<span class="sel-mono">${selEsc(i.went)}</span>` : "") + "</div>"
    + `<p class="sel-it-t">${selEsc(i.headline)}</p>`
    + (i.why ? `<p class="sel-it-d">${selEsc(i.why)}</p>` : "")
    + `<div class="sel-it-f"><span class="sel-mono">${selEsc(i.rests_on || "")}</span><div class="sel-th">`
    + `<button type="button" data-act="sel-thumb" data-item="${i.item}" data-v="up" aria-label="More like this" aria-pressed="${up}">${SEL_THUMB}</button>`
    + `<button type="button" class="sel-dn" data-act="sel-thumb" data-item="${i.item}" data-v="down" aria-label="Less like this" aria-pressed="${down}">${SEL_THUMB}</button>`
    + "</div></div></div>";
}

// What his thumbs have done: a desk a row, its thumbs, and the places it
// gained or lost in the brief. Drawn only once he has marked something.
function selSteer(steer){
  if (!steer || !steer.desks || !steer.desks.length) return "";
  const places = n => n > 0 ? `${n} more place${n === 1 ? "" : "s"} in the brief` : n < 0 ? `${-n} fewer place${n === -1 ? "" : "s"} in the brief` : "no change yet";
  return `<div class="sel-sh"><b>Your steer</b><span>thumbs, last ${Number(steer.days) || 0} days</span></div><div class="sel-kv">`
    + steer.desks.map(s => `<span>${selEsc(s.title)}: ${Number(s.up) || 0} up, ${Number(s.down) || 0} down</span><span>${places(Number(s.places) || 0)}</span>`).join("")
    + `</div><p class="sel-mono">A desk moves once its thumbs lean ${Number(steer.lean) || 0} one way.</p>`;
}

function selRequest(r){
  const kind = r.status === "filed" ? "" : r.status === "queued" || r.status === "running" ? " sel-o" : " sel-q";
  const when = r.status === "filed" ? selClock(r.at) : "";
  const cost = r.tokens ? `${selTokens(r.tokens)} tokens.` : "";
  const detail = [`${r.asker} asked.`, when, cost, r.detail].filter(Boolean).join(" ");
  return `<div class="sel-rq"><p class="sel-rq-q">${selEsc(r.question)}</p><span class="sel-tag${kind}">${selEsc(r.status)}</span>`
    + `<span class="sel-mono sel-rq-w">${selEsc(detail)}</span>`
    + (r.report ? `<button type="button" class="ph-b ph-line" data-act="sel-report" data-id="${r.id}">Open the report</button>` : "")
    + (r.answer ? `<form class="ph-inp" data-request="${r.id}"><span aria-hidden="true">&gt;</span>`
        + `<input type="text" enterkeyhint="send" autocomplete="off" aria-label="Your answer to Donna">`
        + '<button type="submit" class="ph-b ph-fill ph-cut">Answer</button></form>' : "")
    + (r.stop ? `<button type="button" class="ph-b ph-line" data-act="sel-stop" data-id="${r.id}">${r.watch ? "Stop watching" : "Cancel this"}</button>` : "")
    + "</div>";
}

// The whole column. `ui` is {desk, all}: the chosen chip and whether the
// brief is opened past its first few items.
// Her texts waiting for his Approve, oldest first: the parts of one message in
// the order they go out (15 Dec). They are hers, so they wait on her page, not
// Alfred's. The buttons are the same approve and decline acts as his card.
function selWaiting(){
  const all = (typeof PH !== "undefined" && PH.approvals && PH.approvals.requests) || [];
  // decision 0269: phone.js's phOwner says whose a request is
  return all.filter(r => r.status === "pending" && phOwner(r) === "donna")
    .sort((a, b) => a.id - b.id);
}

function selText(r, n, of){
  const a = r.args || {}, h = r.headline || {};
  // decision 0273: "Drafted by Donna: Sends this text to Rosa.", her reason, then the body as it will go
  return `<div class="sel-rq">${h.text ? `<p class="sel-rq-h">${selEsc(h.text)}</p>` : ""}`
    + (h.reason ? `<p class="sel-rq-w">${selEsc(h.reason)}</p>` : "")
    + `<p class="sel-rq-q">${selEsc(a.body || h.quote || r.summary || "")}</p>`
    + `<span class="sel-tag sel-o">${of > 1 ? `part ${n} of ${of}` : "waiting"}</span>`
    + `<span class="sel-mono sel-rq-w">${selEsc(`To ${a.to || a.chat_id || "?"}. File ${r.id}.`)}</span>`
    + `<div class="ph-row"><button type="button" class="ph-b ph-line" data-act="decline" data-id="${r.id}">Decline</button>`
    + `<button type="button" class="ph-b ph-fill ph-cut" data-act="approve" data-id="${r.id}">Approve</button></div></div>`;
}

function selPage(d, ui){
  if (!d) return '<p class="sel-empty">Not heard from the Mac yet.</p>';
  let out = "";
  const waiting = selWaiting();
  if (waiting.length){
    out += `<div class="sel-sh"><b>Her texts for your Approve</b><span>${waiting.length} waiting</span></div>`
      + waiting.map((r, i) => selText(r, i + 1, waiting.length)).join("");
  }
  const run = d.run, brief = d.brief || [], desks = d.desks || [], share = selShare(run);
  if (run){
    const running = run.status === "running";
    const state = running ? `running, ${selClock(new Date().toISOString())}`
      : run.status === "failed" ? "failed" : run.ended ? `finished ${selClock(run.ended)}` : "";
    out += `<div class="sel-sh"><b>Last night</b><span>${selEsc(state)}</span></div>`;
    const eye = selEye(desks, share);
    if (eye){
      out += eye + '<p class="sel-mono">one fibre = one source read, bright = that desk made the brief'
        + (share === null ? "" : `, pupil = budget spent (${Math.round(share * 100)}%)`) + "</p>";
    } else out += `<p class="sel-empty">${running ? "Nothing read yet tonight." : "Nothing was read on this run."}</p>`;
    out += `<div class="sel-sh"><b>Tonight's brief</b><span>${run.kept} kept from ${run.read}</span></div>`
      + '<button type="button" class="ph-link" data-act="sel-play" aria-label="Play">Play</button>';
    const kept = {};
    for (const i of brief) kept[i.desk] = (kept[i.desk] || 0) + 1;
    const chip = (id, label, n) => `<button type="button" data-act="sel-chip" data-d="${selEsc(id)}" aria-pressed="${ui.desk === id}">${selEsc(label)}<b>${n}</b></button>`;
    out += `<div class="sel-chips" role="group" aria-label="Desk">${chip("", "All", brief.length)}`
      + desks.map(x => chip(x.desk, x.title, kept[x.desk] || 0)).join("") + "</div>";
    const mine = ui.desk ? brief.filter(i => i.desk === ui.desk) : brief;
    const cut = !ui.desk && !ui.all ? (d.shown || mine.length) : mine.length;
    if (mine.length){
      out += mine.slice(0, cut).map(selItem).join("");
      if (mine.length > cut) out += `<button type="button" class="sel-more" data-act="sel-all">Show all ${mine.length}</button>`;
    } else if (ui.desk){
      const desk = desks.find(x => x.desk === ui.desk);
      out += `<p class="sel-empty">${desk ? `${desk.read} source${desk.read === 1 ? "" : "s"} read at this desk, none kept.` : "Nothing kept at this desk."}</p>`;
    } else out += '<p class="sel-empty">Nothing new worth your time last night.</p>';
  } else {
    out += '<div class="sel-sh"><b>Last night</b><span></span></div><p class="sel-empty">Donna has not run a night yet.</p>';
  }
  out += selSteer(d.steer);
  const reqs = d.requests || [];
  if (reqs.length){
    const filed = reqs.filter(r => r.status === "filed").length, waiting = reqs.filter(r => r.status === "queued" || r.status === "running").length;
    const sum = [filed ? `${filed} filed` : "", waiting ? `${waiting} waiting` : ""].filter(Boolean).join(", ");
    out += `<div class="sel-sh"><b>Asked of her</b><span>${selEsc(sum)}</span></div>` + reqs.map(selRequest).join("");
  }
  if (run){
    out += '<div class="sel-sh"><b>The run</b><span></span></div><div class="sel-kv">'
      + `<span>Sources read</span><span>${run.read}</span><span>Kept for you</span><span>${run.kept}</span>`
      + (run.ended ? `<span>Finished</span><span>${selEsc(selClock(run.ended))}${run.window ? `, window ${selEsc(run.window.join(" to "))}` : ""}</span>` : "")
      + (share === null ? (run.tokens ? `<span>Tokens</span><span>${selTokens(run.tokens)}</span>` : "")
                        : `<span>Tokens</span><span>${selTokens(run.tokens)} of ${selTokens(run.budget)}</span>`)
      + "</div>" + (share === null ? "" : `<div class="sel-mt"><i style="width:${(share * 100).toFixed(1)}%"></i></div>`);
  }
  return out;
}

// What her Play button says: the first few items of the brief, each its
// headline and one line of why. Plain text, kept short enough to be spoken whole.
function selSpoken(d){
  if (!d || !d.run) return "I have not run a night yet.";
  const brief = d.brief || [];
  if (!brief.length) return "Nothing new worth your time last night.";
  const end = s => {
    const t = String(s ?? "").replace(/\s+/g, " ").trim();
    return !t || /[.!?]$/.test(t) ? t : `${t}.`;
  };
  let out = "Tonight's brief.";
  for (const i of brief.slice(0, d.shown || 5)){
    const first = String(i.why ?? "").split(/(?<=[.!?])\s/)[0];
    const next = [out, end(i.headline || i.title), end(first)].filter(Boolean).join(" ");
    if (next.length > 1100) break;                // the Mac cuts speech off at 1200
    out = next;
  }
  return out;
}

// ---- wiring (the shared plumbing is peers.js) -----------------------------------------

function selDraw(){
  if (PH.face !== "donna") return;                        // her data can load while another page is up
  const scr = phEl("ph-peer-scr");
  if (scr.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;   // he is typing an answer
  const top = scr.scrollTop;
  scr.innerHTML = selPage(SEL.data, SEL);
  scr.scrollTop = top;
}

async function selLoad(){
  try {
    const res = await phApi("/phone/api/donna");
    if (!res.ok) throw new Error(String(res.status));
    const text = await res.text();
    if (typeof phLoadApprovals === "function") phLoadApprovals();   // her waiting texts redraw from it
    if (text === SEL.key) return;            // nothing moved: leave the page as he has it
    SEL.key = text;
    SEL.data = JSON.parse(text);
    selDraw();
  } catch (e){
    if (!SEL.data) selDraw();
  }
}

// The page was opened, or the face switched to hers.
function selOpen(changed){
  if (changed){ SEL.desk = ""; SEL.all = false; }
  phEl("ph-peer-jump").hidden = true;
  selDraw();
  selLoad();
}

async function selThumb(b){
  if (SEL.busy) return;
  SEL.busy = true;
  const verdict = b.getAttribute("aria-pressed") === "true" ? "" : b.dataset.v;   // a second tap takes it back
  try {
    const res = await phApi("/phone/api/donna/thumb", {item: Number(b.dataset.item), verdict});
    if (!res.ok) throw new Error((await res.json()).error || String(res.status));
    await selLoad();
  } catch (e){ phToast(`Not saved: ${e.message}`); }
  finally { SEL.busy = false; }
}

async function selReport(id){
  const sheet = phEl("ph-report");
  try {
    const res = await phApi(`/phone/api/donna/report/${Number(id)}`);
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || String(res.status));
    sheet.innerHTML = '<div class="ph-sheet-head"><p class="ph-h">Donna\'s report</p>'
      + '<button type="button" class="ph-link" data-act="sel-close">Close</button></div>'
      + `<p class="sel-it-t">${phEsc(d.question)}</p><pre class="sel-report"></pre>`;
    sheet.querySelector("pre").textContent = d.report;
    sheet.hidden = false;
    sheet.scrollTop = 0;
  } catch (e){ phToast(`Could not open it: ${e.message}`); }
}

async function selAnswer(form){
  const box = form.querySelector("input"), text = box.value.trim();
  if (!text || SEL.busy) return;
  SEL.busy = true;
  try {
    const res = await phApi("/phone/api/donna/answer", {request: Number(form.dataset.request), text});
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || String(res.status));
    box.blur();
    phToast("Sent to Donna.");
    await selLoad();
  } catch (e){ phToast(e.message); }
  finally { SEL.busy = false; }
}

// Stop one of his own waiting requests. A watch can be filed again by asking her.
async function selStop(id){
  if (SEL.busy) return;
  SEL.busy = true;
  try {
    const res = await phApi("/phone/api/donna/cancel", {request: Number(id)});
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || String(res.status));
    phToast("Stopped.");
    await selLoad();
    phPeerBadge("donna");
  } catch (e){ phToast(e.message); }
  finally { SEL.busy = false; }
}

// A press on her page: peers.js hands over any button whose act starts "sel-".
function selAct(b){
  const act = b.dataset.act;
  if (act === "sel-chip"){ SEL.desk = b.dataset.d; SEL.all = false; selDraw(); }
  else if (act === "sel-all"){ SEL.all = true; selDraw(); }
  else if (act === "sel-play") phPeerSpeak("oracle", selSpoken(SEL.data));
  else if (act === "sel-thumb") selThumb(b);
  else if (act === "sel-report") selReport(b.dataset.id);
  else if (act === "sel-stop") selStop(b.dataset.id);
  else if (act === "sel-close") phEl("ph-report").hidden = true;
}

if (typeof document !== "undefined"){
  document.addEventListener("submit", e => {
    const form = e.target.closest("form[data-request]");
    if (form){ e.preventDefault(); selAnswer(form); }
  });
}

if (typeof PH_PEERS !== "undefined"){
  // A run in progress fills the eye, so her page reloads sooner then.
  PH_PEERS.donna = {agent: "oracle", name: "Donna", prefix: "sel-", chat: "/phone/api/donna/chat", open: selOpen, load: selLoad,
                     // on the switch: how many of his requests wait on an answer from him
                     badge: () => ((SEL.data && SEL.data.requests) || []).filter(r => r.answer).length + selWaiting().length,
                     badgeSays: "waiting on you",
                     act: selAct, every: () => (SEL.data && SEL.data.run && SEL.data.run.status === "running" ? SEL_RUN_MS : SEL_POLL_MS)};
}

if (typeof module !== "undefined") module.exports = {selEye, selPage, selShare, selSpoken, selTokens};
