/* The Library's "How it works": one of Donna's night runs opened up stage by
   stage (decision 0156): plan, read, edit, file, then the requests and the wild
   cards. The two long tables are folded behind "Show all". Every limit is data
   from the payload. Every string goes through esc, and a field nothing records
   draws indNone().

   A private finding draws its number, desk, the word "private", its score, its
   fate and the claim if the payload gives one. Nothing else of the row is read,
   and a row not marked either way is treated as private.

   Names start idlw and classes idlw-: classic scripts share one global scope,
   and the other rooms' works hold their own. */

function idlwHas(v){ return v !== null && v !== undefined && v !== ""; }

function idlwValue(v){ return idlwHas(v) ? esc(v) : indNone(); }

function idlwNumber(v){
  if (!idlwHas(v)) return indNone();
  return esc(typeof v === "number" ? v.toLocaleString("en-GB") : v);
}

function idlwTime(t){
  if (!idlwHas(t)) return indNone();
  return `<time datetime="${esc(t)}">${esc(String(t).replace("T", " ").slice(0, 16))} UTC</time>`;
}

function idlwFact(label, value){
  return `<div class="idlw-fact"><dt class="idlw-label">${esc(label)}</dt><dd class="idlw-figure">${value}</dd></div>`;
}

function idlwFacts(facts){
  return `<dl class="idlw-facts">${facts.map(f => idlwFact(f[0], f[1])).join("")}</dl>`;
}

function idlwPart(title, body){
  return `<div class="idlw-part"><h4 class="idlw-subheading">${esc(title)}</h4>${body}</div>`;
}

function idlwStage(n, title, body){
  return `<div class="idlw-stage"><h3 class="idlw-heading"><span class="idlw-step">${n}</span> ${esc(title)}</h3>${body}</div>`;
}

function idlwBlock(title, body){
  return `<div class="idlw-block"><h3 class="idlw-heading">${esc(title)}</h3>${body}</div>`;
}

/* A wide table scrolls inside its own region, which the keyboard can reach. */
function idlwTable(label, heads, rows, foot){
  return `<div class="idlw-scroll" role="region" aria-label="${esc(label)}" tabindex="0"><table class="idlw-table">`
    + `<thead><tr>${heads.map(h => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>`
    + `<tbody>${rows.join("")}</tbody>`
    + (foot ? `<tfoot>${foot}</tfoot>` : "")
    + `</table></div>`;
}

function idlwRow(cells){
  return `<tr>${cells.map(c => `<td>${c}</td>`).join("")}</tr>`;
}

/* Shut until asked for: a details element needs no script to open by keyboard. */
function idlwFold(summary, body){
  return `<details class="idlw-fold"><summary class="idlw-summary">${summary}</summary>${body}</details>`;
}

function idlwHeader(run){
  if (!run) return idlwBlock("The night run", indNone());
  return `<div class="idlw-head"><h3 class="idlw-title">Night run ${idlwValue(run.id)}</h3>`
    + idlwFacts([["Day", idlwValue(run.day)], ["Status", idlwValue(run.status)]])
    + `</div>`;
}

function idlwPlan(plan){
  if (!plan) return idlwStage(1, "Plan", indNone());
  const tasks = plan.tasks
    ? (plan.tasks.length
      ? idlwTable("Tasks planned", ["Task", "Desk"], plan.tasks.map(t => idlwRow([idlwValue(t.task), idlwValue(t.desk)])), "")
      : `<p class="idlw-empty">No tasks.</p>`)
    : indNone();
  return idlwStage(1, "Plan", idlwFacts([
    ["Ledger rows", idlwNumber(plan.ledger_rows)],
    ["Topics", idlwNumber(plan.topics)],
    ["Requests due", idlwNumber(plan.requests_due)],
  ]) + idlwPart("Tasks", tasks));
}

function idlwReaderFoot(total){
  const head = `<tr class="idlw-totals"><th scope="row" colspan="3">Total`;
  if (!total) return `${head}</th><td colspan="6">${indNone()}</td></tr>`;
  return `${head}, tasks: ${idlwNumber(total.tasks)}</th>`
    + [total.minutes, total.searches, total.pages, total.found, total.tokens]
      .map(v => `<td>${idlwNumber(v)}</td>`).join("")
    + `<td></td></tr>`;
}

function idlwReaders(readers){
  if (!readers) return idlwPart("Readers", indNone());
  const budget = readers.budget || {};
  const budgets = idlwFacts([
    ["Search budget, desk reader", idlwNumber(budget.desk)],
    ["Search budget, request reader", idlwNumber(budget.request)],
  ]);
  const rows = readers.rows;
  const body = (rows || []).map(r => idlwRow([idlwValue(r.task), idlwValue(r.desk), idlwTime(r.started),
    idlwNumber(r.minutes), idlwNumber(r.searches), idlwNumber(r.pages), idlwNumber(r.found),
    idlwNumber(r.tokens), idlwNumber(r.refused)]));
  const heads = ["Task", "Desk", "Started", "Minutes", "Searches", "Pages", "Found", "Tokens", "Refused"];
  const table = idlwTable("Readers", heads, body, idlwReaderFoot(readers.total));
  /* With no rows recorded there is nothing to fold, and the total still shows. */
  return idlwPart("Readers", budgets + (rows ? idlwFold(`Show all (rows: ${rows.length})`, table) : indNone() + table));
}

function idlwRefusals(refusals){
  const title = "Refusals";
  if (!refusals) return idlwPart(title, indNone());
  if (!refusals.length) return idlwPart(title, `<p class="idlw-empty">No refusals.</p>`);
  const rows = refusals.map(r => idlwRow([idlwTime(r.at), idlwValue(r.task), idlwValue(r.reason)]));
  return idlwPart(title, idlwTable(title, ["Time", "Task", "Reason"], rows, ""));
}

/* The source is drawn as words, never as a link: it came off the open web. */
function idlwFinding(f){
  const title = "One finding";
  if (!f) return idlwPart(title, indNone());
  return idlwPart(title, `<div class="idlw-finding">` + idlwFacts([
    ["Desk", idlwValue(f.desk)],
    ["Title", idlwValue(f.title)],
    ["Claim", idlwValue(f.claim)],
    ["Quote", idlwValue(f.quote)],
    ["Source", idlwValue(f.source_url)],
    ["Source type", idlwValue(f.source_type)],
    ["Published", idlwValue(f.published)],
  ]) + `</div>`);
}

function idlwPrivateRow(r){
  const mark = r.private === true ? `<span class="idlw-private">private</span>` : indNone();
  const claim = r.private === true && idlwHas(r.claim) ? ` <span class="idlw-claim">${esc(r.claim)}</span>` : "";
  return `<tr class="idlw-withheld"><td>${idlwNumber(r.n)}</td><td>${idlwValue(r.desk)}</td>`
    + `<td colspan="2">${mark}${claim}</td>`
    + `<td>${idlwNumber(r.score)}</td><td>${idlwValue(r.fate)}</td><td colspan="2"></td></tr>`;
}

function idlwScoreRow(r){
  if (r.private !== false) return idlwPrivateRow(r);
  return idlwRow([idlwNumber(r.n), idlwValue(r.desk),
    `<span class="idlw-name">${idlwValue(r.title)}</span><span class="idlw-claim">${idlwValue(r.claim)}</span>`,
    idlwValue(r.source_type), idlwNumber(r.score), idlwValue(r.fate), idlwValue(r.item), idlwValue(r.reason)]);
}

function idlwScoring(scoring){
  if (!scoring) return idlwStage(3, "Edit", indNone());
  const counts = scoring.counts || {};
  const parts = `<p class="idlw-parts">The three parts of each score: ${idlwValue(scoring.parts)}</p>`;
  const tally = `brief: ${idlwNumber(counts.brief)}, shelf: ${idlwNumber(counts.shelf)}, dropped: ${idlwNumber(counts.dropped)}`;
  const rows = scoring.rows;
  if (!rows) return idlwStage(3, "Edit", parts + `<p class="idlw-parts">${tally}</p>` + indNone());
  const heads = ["No.", "Desk", "Finding", "Source type", "Score", "Fate", "Brief item", "Reason"];
  return idlwStage(3, "Edit", parts + idlwFold(`Show all (rows: ${rows.length}; ${tally})`,
    idlwTable("Scoring", heads, rows.map(idlwScoreRow), "")));
}

function idlwFiled(filed){
  if (!filed) return idlwStage(4, "File", indNone());
  return idlwStage(4, "File", idlwFacts([
    ["For Alfred", idlwNumber(filed.alfred)],
    ["For Fox", idlwNumber(filed.fox)],
    ["Private", idlwNumber(filed.private)],
    ["Ledger", idlwNumber(filed.ledger)],
    ["Shelf", idlwNumber(filed.shelf)],
    ["Brief file", idlwValue(filed.brief_file)],
  ]));
}

function idlwRequests(requests){
  const title = "Requests";
  if (!requests) return idlwBlock(title, indNone());
  if (!requests.length) return idlwBlock(title, `<p class="idlw-empty">No requests.</p>`);
  const rows = requests.map(r => idlwRow([idlwValue(r.id), idlwValue(r.asker), idlwValue(r.kind),
    idlwValue(r.question), idlwValue(r.status), idlwNumber(r.tokens), idlwTime(r.at)]));
  const heads = ["Request", "Asked by", "Kind", "Question", "Status", "Tokens", "Time"];
  return idlwBlock(title, idlwTable(title, heads, rows, ""));
}

function idlwWildcards(w){
  const title = "Wild cards";
  if (!w) return idlwBlock(title, indNone());
  return idlwBlock(title, idlwFacts([["Sent", idlwNumber(w.sent)], ["Cap", idlwNumber(w.cap)]]));
}

function idlwWorks(works){
  if (!works) return indNone();
  return `<div class="idlw-sheet">`
    + idlwHeader(works.run)
    + idlwPlan(works.plan)
    + idlwStage(2, "Read", idlwReaders(works.readers) + idlwRefusals(works.refusals) + idlwFinding(works.finding))
    + idlwScoring(works.scoring)
    + idlwFiled(works.filed)
    + idlwRequests(works.requests)
    + idlwWildcards(works.wildcards)
    + `</div>`;
}

indDraw("library", "works", idlwWorks);
