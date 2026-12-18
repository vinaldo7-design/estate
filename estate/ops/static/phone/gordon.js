// Gordon's page on the phone (decision 0124; the design was locked by Mr Nair
// on 2026-12-11). One scrolling column drawn from GET /phone/api/gordon.
//
//   gorSight(segments)   the sight, as SVG: a ring cut into one equal segment
//                        per check on record, clockwise from the top, and the
//                        number that failed in the centre
//   gorPage(d, ui)       the whole column as HTML, from the data alone
//
// Both are pure. A verdict is told by shape, never by colour: solid is a
// pass, outlined with a cross is a fail, hatched is "can't tell", and the same
// three marks are used in every list. "Can't tell" is never drawn as a pass.
// A part the Mac did not send draws nothing. Every string from his record is
// escaped: a reason may quote a diff or a log.
//
// The page is read only. Nothing here changes a verdict, a rung or a build.

const GOR = {data: null, key: "", open: "", check: ""};
const GOR_POLL_MS = 30000;
const GOR_WORD = {pass: "pass", fail: "fail", cannot_tell: "can't tell"};
const GOR_HATCH = '<defs><pattern id="gor-ht" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
  + '<rect class="gor-ht" width="2" height="5"/></pattern></defs>';

function gorEsc(s){
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}
function gorVerdict(v){ return v in GOR_WORD ? v : "cannot_tell"; }      // an unknown word is never a pass
function gorPolar(cx, cy, r, a){ return [cx + r * Math.sin(a), cy - r * Math.cos(a)].map(n => n.toFixed(1)); }
function gorMark(v){ return `<i class="gor-gl gor-${gorVerdict(v)}" role="img" aria-label="${GOR_WORD[gorVerdict(v)]}"></i>`; }
function gorCount(n, one, many){ return `${n} ${n === 1 ? one : many}`; }
function gorClock(iso){
  const d = iso ? new Date(iso) : null;
  return !d || isNaN(d) ? "" : `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
function gorDay(iso){
  const d = iso ? new Date(iso) : null;
  return !d || isNaN(d) ? "" : d.toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "short"});
}
function gorDate(iso){
  const d = iso ? new Date(iso) : null;
  return !d || isNaN(d) ? "" : d.toLocaleDateString("en-GB", {day: "numeric", month: "short"});
}
function gorTokens(n){
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n);
}

// The sight. `segments` is [{label, verdict}], in the page's fixed order.
function gorSight(segments){
  const n = segments.length;
  if (!n) return "";
  const cx = 164, cy = 112, r = 72, inner = r - 14, gap = n > 1 ? 0.08 : 0.0001;
  let out = GOR_HATCH;
  segments.forEach((s, i) => {
    const v = gorVerdict(s.verdict), a0 = i / n * Math.PI * 2 + gap / 2, a1 = (i + 1) / n * Math.PI * 2 - gap / 2;
    const big = a1 - a0 > Math.PI ? 1 : 0;
    const [x0, y0] = gorPolar(cx, cy, r, a0), [x1, y1] = gorPolar(cx, cy, r, a1);
    const [u0, v0] = gorPolar(cx, cy, inner, a0), [u1, v1] = gorPolar(cx, cy, inner, a1);
    const [lx, ly] = gorPolar(cx, cy, r + 20, (a0 + a1) / 2);
    out += `<path class="gor-seg gor-${v}" d="M${x0} ${y0}A${r} ${r} 0 ${big} 1 ${x1} ${y1}L${u1} ${v1}A${inner} ${inner} 0 ${big} 0 ${u0} ${v0}Z"/>`;
    if (v === "fail") out += `<path class="gor-x" d="M${x0} ${y0}L${u1} ${v1}M${x1} ${y1}L${u0} ${v0}"/>`;
    out += `<text class="${v === "pass" ? "" : "gor-on"}" x="${lx}" y="${(Number(ly) + 4).toFixed(1)}" text-anchor="${lx > cx + 10 ? "start" : lx < cx - 10 ? "end" : "middle"}">`
      + `${gorEsc(s.label)}</text>`;
  });
  out += `<path class="gor-tick" d="M${cx} ${cy - 50}V${cy - 30}M${cx} ${cy + 30}V${cy + 50}M${cx - 50} ${cy}H${cx - 30}M${cx + 30} ${cy}H${cx + 50}"/>`;
  const tally = v => segments.filter(s => gorVerdict(s.verdict) === v);
  const failed = tally("fail"), unsure = tally("cannot_tell");
  const said = `A circular sight cut into ${gorCount(n, "segment", "segments")}, one per daily check. `
    + `${failed.length} fail${failed.length ? ` (${failed.map(s => s.label).join(", ")})` : ""}, `
    + `${unsure.length} cannot be told${unsure.length ? ` (${unsure.map(s => s.label).join(", ")})` : ""}, ${tally("pass").length} pass.`;
  return `<svg class="gor-sight" viewBox="0 0 328 224" role="img" aria-label="${gorEsc(said)}">${out}`
    + `<text class="gor-count" x="${cx}" y="${cy + 13}" text-anchor="middle">${failed.length}</text></svg>`;
}

// A review's item as he reads it: "done 2" is line 2 of the brief's Done means.
function gorLine(item){
  return String(item).replace(/^done (\d+)$/, "Done means, line $1").replace(/^flag (.+)$/, "Flag: $1");
}

// The trend: a column an inspection, oldest first, as tall as the number of
// segments that failed then, with the number under it. Drawn only with two
// inspections or more on record.
function gorTrend(trend){
  if (!trend || trend.length < 2) return "";
  const top = Math.max(...trend.map(t => t.failed), 1);
  const said = `Segments failing at each of the last ${trend.length} inspections, oldest first: ${trend.map(t => t.failed).join(", ")}.`;
  return `<div class="sel-sh"><b>Trend</b><span>failing, last ${trend.length} inspections</span></div>`
    + `<div class="gor-trend" role="img" aria-label="${gorEsc(said)}">`
    + trend.map(t => `<div><b><i style="height:${(t.failed / top * 100).toFixed(0)}%"></i></b><span>${Number(t.failed) || 0}</span></div>`).join("")
    + "</div>";
}

// What moved since the inspection before, in one line. Drawn only when the
// Mac sent it, which needs two inspections on record.
function gorChanged(c){
  if (!c) return "";
  const fresh = c.new || [], fixed = c.fixed || [];
  const said = !fresh.length && !fixed.length ? "No change in what fails."
    : [fresh.length ? `${gorCount(fresh.length, "new failure", "new failures")}: ${fresh.join(", ")}.` : "",
       fixed.length ? `Fixed: ${fixed.join(", ")}.` : ""].filter(Boolean).join(" ");
  return `<p class="sel-mono gor-changed">Since the last inspection. ${gorEsc(said)}</p>`;
}

function gorRow(name, verdict, reason, extra){
  const v = gorVerdict(verdict);
  return `<div class="gor-vd">${gorMark(v)}<span class="gor-vd-n">${gorEsc(name)}</span><span class="sel-mono">${GOR_WORD[v]}</span>`
    + (reason ? `<span class="gor-vd-r">${gorEsc(reason)}</span>` : "") + (extra || "") + "</div>";
}

const GOR_KEY = `<div class="gor-key"><span>${gorMark("pass")}pass</span><span>${gorMark("fail")}fail</span><span>${gorMark("cannot_tell")}can't tell</span></div>`;

// The whole column. `ui.open` is the build whose lines are shown, `ui.check` the check.
function gorPage(d, ui){
  if (!d) return '<p class="sel-empty">Not heard from the Mac yet.</p>';
  let out = "";
  const ins = d.inspection, failing = d.failing || [];
  if (ins && ins.segments && ins.segments.length){
    out += `<div class="sel-sh"><b>${ins.stale ? "Last inspection" : "This morning"}</b><span>${gorEsc(ins.stale ? `${gorDay(ins.at)}, ${gorClock(ins.at)}` : gorClock(ins.at))}</span></div>`
      + '<button type="button" class="ph-link" data-act="gor-play" aria-label="Play">Play</button>'
      + gorSight(ins.segments) + GOR_KEY + gorTrend(ins.trend) + gorChanged(ins.changed);
  } else {
    out += '<div class="sel-sh"><b>This morning</b><span></span></div><p class="sel-empty">Gordon has not inspected the Estate yet.</p>';
  }
  if (d.recorded !== false){
    const of = kind => failing.filter(f => f.kind === kind).length;
    const sum = [of("check") ? gorCount(of("check"), "check", "checks") : "", of("build") ? gorCount(of("build"), "build", "builds") : "",
                 of("drill") ? gorCount(of("drill"), "drill", "drills") : "", of("claim") ? gorCount(of("claim"), "claim", "claims") : "",
                 of("source") ? gorCount(of("source"), "source", "sources") : ""].filter(Boolean).join(", ");
    out += `<div class="sel-sh" data-jump><b>Failing now</b><span>${sum}</span></div>`
      + (failing.length ? failing.map(f => gorRow(f.what, "fail", f.reason)).join("")
                        : '<p class="sel-empty">Nothing is failing on the record.</p>');
  }
  const b = d.builds;
  if (b && b.list && b.list.length){
    // one row per PR he checked: its headline verdict and the day of it (decision 0273), and no approve button
    out += '<div class="sel-sh"><b>PRs checked</b><span>this week</span></div><div class="gor-cnt">'
      + ["pass", "fail", "cannot_tell"].map(v => `<div><b>${b.week[v] || 0}</b><span>${gorMark(v)}${GOR_WORD[v]}</span></div>`).join("") + "</div>"
      + b.list.map((x, i) => {
          const open = ui.open === x.subject && x.lines.length;
          const lines = open ? `<div class="gor-lines">${x.lines.map(l => gorRow(gorLine(l.item), l.verdict, l.reason)).join("")}</div>` : "";
          const v = gorVerdict(x.verdict);
          return `<button type="button" class="gor-vd" data-act="gor-build" data-i="${i}" aria-expanded="${Boolean(open)}">${gorMark(v)}`
            + `<span class="gor-vd-n">${gorEsc(x.subject)}</span><span class="sel-mono">${GOR_WORD[v]}</span>`
            + `<span class="gor-vd-r">${gorDate(x.at) ? `<time>${gorEsc(gorDate(x.at))}</time>: ` : ""}${gorEsc(x.reason)}</span>${lines}</button>`;
        }).join("");
  }
  if (ins && ins.segments && ins.segments.length){
    out += `<div class="sel-sh"><b>${ins.segments.length === 7 ? "All seven checks" : `All ${gorCount(ins.segments.length, "check", "checks")}`}</b><span></span></div>`
      + ins.segments.map(s => {
          // a check opens to the rows behind it: each file check, each build
          const open = ui.check === s.key;
          const rows = open ? `<div class="gor-lines">${s.rows.map(r => gorRow(s.key === "builds" ? `${r.subject}: ${r.item}` : r.item, r.verdict, r.reason)).join("")}</div>` : "";
          const v = gorVerdict(s.verdict);
          return `<button type="button" class="gor-vd" data-act="gor-check" data-k="${gorEsc(s.key)}" aria-expanded="${open}">${gorMark(v)}`
            + `<span class="gor-vd-n">${gorEsc(s.label)}</span><span class="sel-mono">${GOR_WORD[v]}</span>`
            + `<span class="gor-vd-r">${gorEsc(s.reason)}</span>${rows}</button>`;
        }).join("")
      + (ins.report ? '<button type="button" class="ph-b ph-line gor-open" data-act="gor-report">Open the full report</button>' : "");
  }
  // his two checks with no place in the sight: a week's verdicts, counted by shape
  for (const [part, title, note] of [["claims", "Claims checked", "Each time an agent said a thing was done, he looked for the receipt."],
                                    ["sources", "Donna's sources", "For a sample of her brief, he checked the source says what she said."]]){
    const c = d[part];
    if (!c || !c.week) continue;
    out += `<div class="sel-sh"><b>${title}</b><span>this week</span></div><div class="gor-cnt">`
      + ["pass", "fail", "cannot_tell"].map(v => `<div><b>${Number(c.week[v]) || 0}</b><span>${gorMark(v)}${GOR_WORD[v]}</span></div>`).join("")
      + `</div><p class="sel-mono gor-changed">${note}</p>`;
  }
  const dr = d.drills;
  if (dr && dr.cases && dr.cases.length){
    const held = dr.cases.filter(c => c.verdict === "pass").length;
    out += `<div class="sel-sh"><b>Drills</b><span>${held} of ${dr.cases.length} held, ${gorEsc(gorDay(dr.at))}</span></div><div class="sel-kv">`
      + dr.cases.map(c => `<span>${gorEsc(c.case)}</span><span>${c.verdict === "pass" ? "held" : c.verdict === "fail" ? "did not hold" : "can't tell"}</span>`).join("")
      + "</div>";
  }
  if (d.ladder && d.ladder.length){
    const trial = d.ladder.some(r => r.mode === "shadow");
    out += `<div class="sel-sh"><b>Permission ladder</b><span>${trial ? "trial, nothing runs unasked" : ""}</span></div>`
      + d.ladder.map(r => `<div class="gor-vd"><span class="gor-vd-n" style="grid-column:1 / 3">${gorEsc(r.name)}</span>`
          + `<span class="sel-tag${r.advice === "promote" ? "" : " sel-q"}">${gorEsc(r.advice)}</span>`
          + `<span class="gor-vd-r" style="grid-column:1 / -1">${gorEsc(r.reason)}</span></div>`).join("")
      + '<p class="sel-mono">A recommendation only. Nothing here changes a rung.</p>';
  }
  if (d.spend && d.spend.length){
    const top = Math.max(...d.spend.map(s => s.tokens), 1), sum = d.spend.reduce((n, s) => n + s.tokens, 0);
    out += `<div class="sel-sh"><b>Spend today</b><span>${gorTokens(sum)} tokens</span></div>`
      + d.spend.map(s => `<div class="gor-spend"><span>${gorEsc(s.agent)}</span><div class="sel-mt"><i style="width:${(s.tokens / top * 100).toFixed(1)}%"></i></div>`
          + `<span class="sel-mono">${gorTokens(s.tokens)}</span></div>`).join("");
  }
  if (d.heaviest && d.heaviest.length){
    // the day's heaviest turns: where the tokens went
    out += '<div class="sel-sh"><b>Heaviest turns</b><span>last day</span></div><div class="sel-kv">'
      + d.heaviest.map(t => `<span>${gorEsc(t.agent)}, ${gorEsc(gorClock(t.at))}, ${gorCount(Number(t.calls) || 0, "call", "calls")}</span>`
          + `<span>${gorTokens(Number(t.tokens) || 0)}</span>`).join("") + "</div>";
  }
  return out;
}

// What his Play button says: the verdict of the last inspection, then the
// first few things failing now. Plain text. "Can't tell" is never said as a pass.
function gorSpoken(d){
  const ins = d && d.inspection;
  if (!ins || !ins.segments || !ins.segments.length) return "I have not inspected the Estate yet.";
  const tally = v => ins.segments.filter(s => gorVerdict(s.verdict) === v).length;
  const out = [`${ins.stale ? "At the last inspection" : "This morning"}, of ${gorCount(ins.segments.length, "check", "checks")}: `
    + `${tally("fail")} failed, ${tally("cannot_tell")} can't tell, ${tally("pass")} passed.`];
  if (d.recorded !== false){
    const failing = d.failing || [];
    if (!failing.length) out.push("Nothing is failing on the record.");
    else {
      out.push(`Failing now: ${failing.length}.`);
      for (const f of failing.slice(0, 3)){
        const line = [f.what, f.reason].filter(Boolean).join(": ").replace(/\s+/g, " ").trim().slice(0, 200);
        out.push(/[.!?]$/.test(line) ? line : `${line}.`);
      }
      if (failing.length > 3) out.push(`And ${failing.length - 3} more.`);
    }
  }
  return out.join(" ");
}

// ---- wiring (the shared plumbing is peers.js) -----------------------------------------

function gorDraw(){
  if (PH.face !== "gordon") return;                        // his data can load while another page is up
  const scr = phEl("ph-peer-scr"), top = scr.scrollTop;
  scr.innerHTML = gorPage(GOR.data, GOR);
  scr.scrollTop = top;
  const n = GOR.data && GOR.data.failing ? GOR.data.failing.length : 0, jump = phEl("ph-peer-jump");
  jump.hidden = !n;                                        // hidden at zero
  jump.textContent = n === 1 ? "1 failure" : `${n} failures`;
}

async function gorLoad(){
  try {
    const res = await phApi("/phone/api/gordon");
    if (!res.ok) throw new Error(String(res.status));
    const text = await res.text();
    if (text === GOR.key) return;
    GOR.key = text;
    GOR.data = JSON.parse(text);
    gorDraw();
  } catch (e){
    if (!GOR.data) gorDraw();
  }
}

// The newest inspection's full report, in the sheet her reports use. Set as text.
async function gorReport(){
  const sheet = phEl("ph-report");
  try {
    const res = await phApi("/phone/api/gordon/report");
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || String(res.status));
    sheet.innerHTML = '<div class="ph-sheet-head"><p class="ph-h">Gordon\'s report</p>'
      + '<button type="button" class="ph-link" data-act="gor-close">Close</button></div>'
      + `<p class="sel-it-t">${gorEsc(gorDay(d.day))}</p><pre class="sel-report"></pre>`;
    sheet.querySelector("pre").textContent = d.report;
    sheet.hidden = false;
    sheet.scrollTop = 0;
  } catch (e){ phToast(`Could not open it: ${e.message}`); }
}

function gorOpen(changed){
  if (changed){ GOR.open = ""; GOR.check = ""; }
  gorDraw();
  gorLoad();
}

// A press on his page: a build or a check opens to its lines and closes
// again; the report opens in a sheet.
function gorAct(b){
  const act = b.dataset.act;
  if (act === "gor-check"){ GOR.check = GOR.check === b.dataset.k ? "" : b.dataset.k; gorDraw(); return; }
  if (act === "gor-report"){ gorReport(); return; }
  if (act === "gor-play"){ phPeerSpeak("gordon", gorSpoken(GOR.data)); return; }
  if (act === "gor-close"){ phEl("ph-report").hidden = true; return; }
  if (act !== "gor-build") return;
  const build = ((GOR.data.builds || {}).list || [])[Number(b.dataset.i)];
  if (!build) return;
  GOR.open = GOR.open === build.subject ? "" : build.subject;
  gorDraw();
}

if (typeof PH_PEERS !== "undefined"){
  PH_PEERS.gordon = {agent: "gordon", name: "Gordon", prefix: "gor-", chat: "/phone/api/gordon/chat", open: gorOpen, load: gorLoad,
                     act: gorAct, every: () => GOR_POLL_MS,
                     // on the switch: how many things are failing now
                     badge: () => (GOR.data && GOR.data.failing ? GOR.data.failing.length : 0), badgeSays: "failing"};
}

if (typeof module !== "undefined") module.exports = {gorSight, gorPage, gorTrend, gorChanged, gorSpoken, gorTokens, gorVerdict, gorDate};
