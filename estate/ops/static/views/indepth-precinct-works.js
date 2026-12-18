// The Estate in depth, step 2 of 5: the Precinct's How it works (decision 0146).
//
// The centrepiece of Gordon's page: the one blind review or estate inspection
// the shell's picker chose, opened up, then the four duty panels. A review is a
// flow of its steps (the ones the judge never sees the builder's word for sit
// inside the dashed BLIND wall), its Done means lines, all four flags and the
// gate. An inspection is a row of its segments and the report it filed.
//
// The shell (views/indepth.js) fetches the payload and calls idwWorks with the
// works value, never with null. A null field inside it is drawn by indNone, so
// the words for a missing value are typed only in the shell. Every text from
// the payload goes through esc; no figure, name or date is typed here.
//
// Verdicts are told apart by shape, never colour: a solid square passes, a
// crossed box fails, a hatched box cannot tell.
//
// Classic script, shared global scope: every top-level name starts with idw,
// and every class with idw-. Its styles are views/indepth-precinct-works.css,
// pinned by evals/deterministic/test_indepth_precinct_works.py.

const IDW_FLOW_W = 1330;
// Steps outside the BLIND wall: the pack is assembled by code before the review.
const IDW_SEEN = ["pack"];
const IDW_WORDS = {pass: "pass", fail: "fail", cannot_tell: "cannot tell"};
const IDW_SHAPES = {
  pass: '<rect class="idw-g-fill" x="1" y="1" width="12" height="12"/>',
  fail: '<path class="idw-g-cross" d="M.75 .75h12.5v12.5H.75zM1 1l12 12M13 1L1 13"/>',
  cannot_tell: '<path class="idw-g-hatch" d="M.5 .5h13v13H.5zM.5 4.5l4-4M.5 8.5l8-8M.5 12.5l12-12M4.5 13.5l9-9M8.5 13.5l5-5"/>',
  raised: '<path class="idw-g-cross" d="M.75 .75h12.5v12.5H.75zM1 1l12 12M13 1L1 13"/>',
  clear: '<path class="idw-g-cross" d="M.75 .75h12.5v12.5H.75z"/>',
};

// A list from the payload, without its empty entries.
function idwList(v){
  return Array.isArray(v) ? v.filter(x => x != null) : [];
}

// A text field, escaped, or indNone when it is missing.
function idwText(v){
  if (v == null || v === "") return indNone();
  return esc(v);
}

// The words indNone draws, as plain text for inside the flow's SVG.
function idwNoneText(){
  return indNone().replace(/<[^>]*>/g, "");
}

// An ISO time in UTC, to the minute.
function idwTime(t){
  if (t == null || t === "") return indNone();
  return `<time class="idw-time" datetime="${esc(t)}">${esc(String(t).replace("T", " ").slice(0, 16))}</time>`;
}

// One 14 by 14 glyph, named for a screen reader.
function idwGlyph(shape, word){
  return `<svg class="idw-glyph" viewBox="0 0 14 14" role="img" aria-label="${esc(word)}">`
    + `<title>${esc(word)}</title>${IDW_SHAPES[shape]}</svg>`;
}

// A verdict as its glyph and its word.
function idwVerdict(v){
  if (v == null || v === "") return indNone();
  if (!Object.prototype.hasOwnProperty.call(IDW_WORDS, v)) return `<span class="idw-verdict">${esc(v)}</span>`;
  const word = IDW_WORDS[v];
  return `<span class="idw-verdict">${idwGlyph(v, word)}<span>${esc(word)}</span></span>`;
}

// A list of evidence, joined, in the mono face.
function idwEvidence(list){
  const items = idwList(list).filter(x => x !== "");
  if (!items.length) return indNone();
  return `<span class="idw-mono">${items.map(x => esc(x)).join(", ")}</span>`;
}

// A table inside a box that scrolls sideways rather than overflow.
function idwTable(label, heads, rows){
  return `<div class="idw-scroll" role="region" aria-label="${esc(label)}" tabindex="0">`
    + `<table class="idw-table"><thead><tr>${heads.map(h => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>`
    + `<tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function idwGroup(title){
  return `<h4 class="idw-group">${esc(title)}</h4>`;
}

// The heading line: what it is, the subject, the time and the overall verdict.
function idwHead(kind, v){
  return `<div class="idw-head"><h3 class="idw-kind">${esc(kind)}</h3>`
    + `<span class="idw-subject">${idwText(v.subject)}</span>${idwTime(v.at)}`
    + `<span class="idw-overall">${idwVerdict(v.overall)}</span></div>`;
}

function idwQuote(reason){
  return `<blockquote class="idw-quote">${idwText(reason)}</blockquote>`;
}

// A detail cut into at most two lines of about `chars` characters.
function idwWrap(text, chars){
  const words = String(text).split(/\s+/).filter(w => w);
  const lines = [""];
  for (const w of words){
    const last = lines[lines.length - 1];
    if (!last) lines[lines.length - 1] = w;
    else if ((last + " " + w).length <= chars) lines[lines.length - 1] = last + " " + w;
    else lines.push(w);
  }
  if (lines.length > 2) lines.splice(2, lines.length - 2, lines.slice(2).join(" "));
  return lines.map(l => (l.length > chars ? l.slice(0, Math.max(1, chars - 1)) + "…" : l));
}

const idwR = v => Math.round(v * 10) / 10;

// The review's steps, left to right, laid out by arithmetic on their number.
function idwFlow(steps){
  const list = idwList(steps);
  if (!list.length) return indNone();
  const n = list.length;
  const pad = 12, gap = 44, top = 40, boxH = 104;
  const boxW = (IDW_FLOW_W - 2 * pad - (n - 1) * gap) / n;
  const h = top + boxH + 16;
  const x = i => pad + i * (boxW + gap);
  const cy = top + boxH / 2;
  const chars = Math.max(4, Math.floor((boxW - 24) / 7));
  const blind = list.map((s, i) => (IDW_SEEN.includes(s.key) ? -1 : i)).filter(i => i >= 0);
  let out = "";
  if (blind.length){
    const x0 = x(blind[0]) - 8;
    const x1 = x(blind[blind.length - 1]) + boxW + 8;
    out += `<rect class="idw-wall" x="${idwR(x0)}" y="${top - 12}" width="${idwR(x1 - x0)}" height="${boxH + 24}"/>`
      + `<text class="idw-t-wall" x="${idwR(x0)}" y="${top - 18}">BLIND</text>`;
  }
  list.forEach((s, i) => {
    const bx = idwR(x(i));
    const tx = idwR(x(i) + 12);
    const detail = s.detail == null || s.detail === "" ? [] : idwWrap(s.detail, chars);
    const count = s.count == null
      ? `<text class="idw-t-none" x="${tx}" y="${top + boxH - 14}">${esc(idwNoneText())}</text>`
      : `<text class="idw-t-count" x="${tx}" y="${top + boxH - 12}">${esc(s.count)}</text>`;
    out += `<g class="idw-step"><rect class="idw-box" x="${bx}" y="${top}" width="${idwR(boxW)}" height="${boxH}"/>`
      + `<text class="idw-t-label" x="${tx}" y="${top + 22}">${esc(idwWrap(s.label == null ? "" : s.label, chars)[0] || "")}</text>`
      + detail.map((l, k) => `<text class="idw-t-detail" x="${tx}" y="${top + 42 + k * 16}">${esc(l)}</text>`).join("")
      + count + `</g>`;
    if (i < n - 1){
      const a = x(i) + boxW + 4;
      const b = x(i + 1) - 4;
      out += `<line class="idw-arrow" x1="${idwR(a)}" y1="${cy}" x2="${idwR(b - 7)}" y2="${cy}"/>`
        + `<polygon class="idw-head-tip" points="${idwR(b)},${cy} ${idwR(b - 8)},${cy - 4} ${idwR(b - 8)},${cy + 4}"/>`;
    }
  });
  return `<svg class="idw-flow" viewBox="0 0 ${IDW_FLOW_W} ${h}" role="img" aria-label="The steps of the review">`
    + `<title>The steps of the review</title>${out}</svg>`;
}

function idwLines(lines){
  const list = idwList(lines);
  if (!list.length) return indNone();
  return idwTable("Done means", ["n", "verdict", "by", "reason", "evidence"], list.map(l => [
    `<span class="idw-mono">${idwText(l.n)}</span>`, idwVerdict(l.verdict), idwText(l.by),
    idwText(l.reason), idwEvidence(l.evidence),
  ]));
}

function idwFlags(flags){
  const list = idwList(flags);
  if (!list.length) return indNone();
  return idwTable("Flags", ["flag", "state", "evidence", "reason"], list.map(f => {
    const word = f.raised ? "raised" : "clear";
    return [
      `<span class="idw-mono">${idwText(f.name)}</span>`,
      `<span class="idw-verdict">${idwGlyph(word, word)}<span>${esc(word)}</span></span>`,
      idwEvidence(f.evidence), idwText(f.reason),
    ];
  }));
}

function idwGate(gate){
  if (gate == null) return indNone();
  const row = (k, v) => `<div class="idw-fact"><dt>${esc(k)}</dt><dd>${v}</dd></div>`;
  return `<dl class="idw-facts">${row("gate", idwText(gate.gate))}${row("review", idwText(gate.review))}`
    + `${row("status", idwText(gate.status))}${row("at", idwTime(gate.at))}</dl>`;
}

function idwReview(v){
  return idwHead("Blind review", v)
    + `<div class="idw-flow-box">${idwFlow(v.steps)}</div>`
    + idwGroup("Done means") + idwLines(v.lines)
    + idwGroup("Flags") + idwFlags(v.flags)
    + idwGroup("The gate") + idwGate(v.gate) + idwQuote(v.reason);
}

function idwEstate(v){
  const segs = idwList(v.segments);
  const row = segs.length
    ? `<div class="idw-segs">${segs.map(s => `<div class="idw-seg">`
      + `<div class="idw-seg-item">${idwText(s.item)}</div>${idwVerdict(s.verdict)}`
      + `<p class="idw-seg-reason">${idwText(s.reason)}</p>${idwEvidence(s.evidence)}</div>`).join("")}</div>`
    : indNone();
  const report = v.report == null || v.report === "" ? indNone() : `<span class="idw-mono">${esc(v.report)}</span>`;
  return idwHead("Daily inspection", v)
    + idwGroup("Segments") + row
    + `<p class="idw-report"><span class="idw-label">Report</span> ${report}</p>`
    + idwQuote(v.reason);
}

// One count of a duty: its glyph, its number and its share of the three.
function idwCount(key, n, total){
  const word = IDW_WORDS[key];
  if (n == null) return `<div class="idw-count">${idwGlyph(key, word)}${indNone()}</div>`;
  const pct = total > 0 ? Math.round((Number(n) / total) * 100) : 0;
  return `<div class="idw-count">${idwGlyph(key, word)}<span class="idw-num">${esc(n)}</span>`
    + `<span class="idw-bar" aria-hidden="true"><span class="idw-bar-fill" style="width:${pct}%"></span></span></div>`;
}

function idwDuty(d){
  const c = d.counts || {};
  const keys = ["pass", "fail", "cannot_tell"];
  const total = keys.reduce((t, k) => t + (Number(c[k]) || 0), 0);
  const rows = idwList(d.rows);
  const table = rows.length
    ? idwTable(`Newest ${d.label || ""}`, ["at", "subject", "item", "verdict", "reason"], rows.map(r => [
      idwTime(r.at), idwText(r.subject), idwText(r.item), idwVerdict(r.verdict), idwText(r.reason),
    ]))
    : indNone();
  const fact = (k, v) => `<div class="idw-fact"><dt>${esc(k)}</dt><dd>${v}</dd></div>`;
  return `<section class="idw-duty"><h5 class="idw-duty-title">${idwText(d.label)}</h5>`
    + `<dl class="idw-facts">${fact("decision", idwText(d.decision))}${fact("last run", idwTime(d.last_at))}`
    + `${fact("days", idwText(d.days))}</dl>`
    + `<div class="idw-counts">${keys.map(k => idwCount(k, c[k], total)).join("")}</div>`
    + table + `</section>`;
}

function idwDuties(duties){
  const list = idwList(duties);
  return idwGroup("Duties") + (list.length ? `<div class="idw-duties">${list.map(idwDuty).join("")}</div>` : indNone());
}

function idwWorks(v){
  let body;
  if (v.kind === "review") body = idwReview(v);
  else if (v.kind === "estate") body = idwEstate(v);
  else body = indNone();
  return `<div class="idw-works" data-kind="${esc(v.kind || "")}">${body}${idwDuties(v.duties)}</div>`;
}

indDraw("precinct", "works", idwWorks);
