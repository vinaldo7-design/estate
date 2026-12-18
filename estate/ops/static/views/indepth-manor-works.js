/* The Manor's "How it works": one of Alfred's turns opened up (decision 0155):
   what was said, the context assembled, the loop step by step and the budget
   used. Every limit is data from the payload. Every string goes through esc, and
   a field nothing records draws indNone().

   Names start idwm and classes idwm-: the Precinct's works already holds the
   plain idw names, and classic scripts share one global scope. */

function idwmHas(v){ return v !== null && v !== undefined && v !== ""; }

function idwmValue(v){ return idwmHas(v) ? esc(v) : indNone(); }

function idwmNumber(v){
  return idwmHas(v) ? esc(Number(v).toLocaleString("en-GB")) : indNone();
}

function idwmDollars(v){
  return idwmHas(v) ? esc("$" + Number(v).toFixed(4)) : indNone();
}

function idwmPercent(v){
  return idwmHas(v) ? esc(Math.round(Number(v)) + "%") : indNone();
}

function idwmTime(t){
  if (!idwmHas(t)) return indNone();
  return `<time datetime="${esc(t)}">${esc(String(t).replace("T", " ").slice(0, 16))} UTC</time>`;
}

function idwmBlock(title, body){
  return `<div class="idwm-block"><h3 class="idwm-heading">${esc(title)}</h3>${body}</div>`;
}

function idwmFact(label, value){
  return `<div class="idwm-fact"><dt class="idwm-label">${esc(label)}</dt><dd class="idwm-figure">${value}</dd></div>`;
}

function idwmHeader(turn){
  if (!turn) return idwmBlock("The turn", indNone());
  return `<div class="idwm-head"><h3 class="idwm-title">Turn ${idwmValue(turn.id)}</h3><dl class="idwm-facts">`
    + idwmFact("Time", idwmTime(turn.at))
    + idwmFact("Channel", idwmValue(turn.channel))
    + idwmFact("Route", idwmValue(turn.route))
    + idwmFact("Model", idwmValue(turn.model))
    + idwmFact("Seconds", idwmNumber(turn.seconds))
    + `</dl></div>`;
}

function idwmSaid(said){
  if (!said) return idwmBlock("What was said", indNone());
  const line = (who, text) => `<div class="idwm-line"><dt class="idwm-label">${who}</dt>`
    + `<dd class="idwm-words">${idwmValue(text)}</dd></div>`;
  return idwmBlock("What was said", `<dl class="idwm-said">${line("You", said.you)}${line("Alfred", said.alfred)}</dl>`);
}

/* A wide table scrolls inside its own region, which the keyboard can reach. */
function idwmTable(label, heads, rows, foot, caption){
  return `<div class="idwm-scroll" role="region" aria-label="${esc(label)}" tabindex="0"><table class="idwm-table">`
    + (caption ? `<caption class="idwm-caption">${caption}</caption>` : "")
    + `<thead><tr>${heads.map(h => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>`
    + `<tbody>${rows.map(cells => `<tr>${cells.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody>`
    + (foot ? `<tfoot>${foot}</tfoot>` : "")
    + `</table></div>`;
}

/* A row's cache is either a yes or no, or the number of its tokens cached. */
function idwmCache(v){
  if (typeof v === "boolean") return v ? "cached" : "not cached";
  return idwmNumber(v);
}

/* The cached share of the context's tokens, only when every row records both. */
function idwmShare(rows){
  let total = 0;
  let cached = 0;
  for (const r of rows){
    if (!r || !idwmHas(r.tokens) || !idwmHas(r.cached)) return null;
    total += Number(r.tokens);
    if (typeof r.cached === "boolean") cached += r.cached ? Number(r.tokens) : 0;
    else cached += Number(r.cached);
  }
  return total > 0 ? 100 * cached / total : null;
}

function idwmContext(context){
  const title = "Context assembled";
  if (!context || !context.length) return idwmBlock(title, indNone());
  const rows = context.map(r => [idwmValue(r.source), idwmNumber(r.tokens), idwmCache(r.cached)]);
  const caption = `Cached share of the context: ${idwmPercent(idwmShare(context))}`;
  return idwmBlock(title, idwmTable(title, ["Source", "Tokens", "Cache"], rows, "", caption));
}

function idwmTotals(totals){
  const head = `<tr class="idwm-totals"><th scope="row">Total</th>`;
  if (!totals) return `${head}<td colspan="6">${indNone()}</td></tr>`;
  return head
    + `<td>${idwmNumber(totals.in)}</td><td>${idwmNumber(totals.cached)}</td><td>${idwmNumber(totals.out)}</td>`
    + `<td>${idwmNumber(totals.calls)} calls</td><td></td><td>${idwmNumber(totals.failed)} failed</td></tr>`;
}

function idwmLoop(loop, totals){
  const title = "The loop";
  const steps = loop || [];
  if (!steps.length && !totals) return idwmBlock(title, indNone());
  const rows = steps.map(s => [idwmValue(s.step), idwmNumber(s.in), idwmNumber(s.cached), idwmNumber(s.out),
    idwmValue(s.tool), idwmNumber(s.ms), idwmValue(s.result)]);
  const heads = ["Step", "In", "Cached", "Out", "Tool asked", "ms", "Result"];
  const none = steps.length ? "" : indNone();
  return idwmBlock(title, none + idwmTable(title, heads, rows, idwmTotals(totals), ""));
}

/* One meter: what was used of its limit. With either missing there is no bar. */
function idwmMeter(label, used, limit){
  const text = `${idwmNumber(used)} of ${idwmNumber(limit)}`;
  let bar = "";
  if (idwmHas(used) && Number(limit) > 0){
    const share = Math.max(0, Math.min(100, 100 * Number(used) / Number(limit)));
    const over = Number(used) > Number(limit) ? " idwm-over" : "";
    bar = `<div class="idwm-meter${over}" role="meter" aria-label="${esc(label)} used" aria-valuemin="0"`
      + ` aria-valuemax="${esc(Number(limit))}" aria-valuenow="${esc(Number(used))}">`
      + `<svg viewBox="0 0 100 1" preserveAspectRatio="none" aria-hidden="true">`
      + `<rect class="idwm-bar" width="${share.toFixed(1)}" height="1"></rect></svg></div>`;
  }
  return `<li class="idwm-gauge"><span class="idwm-label">${esc(label)}</span>`
    + `<span class="idwm-figure">${text}</span>${bar}</li>`;
}

function idwmBudget(budget){
  const title = "Budget used";
  if (!budget) return idwmBlock(title, indNone());
  return idwmBlock(title, `<ul class="idwm-gauges">`
    + idwmMeter("Tokens", budget.tokens, budget.tokens_limit)
    + idwmMeter("Seconds", budget.seconds, budget.seconds_limit)
    + idwmMeter("Steps", budget.steps, budget.steps_limit)
    + `</ul><dl class="idwm-facts">`
    + idwmFact("Cached", idwmPercent(budget.cached_pct))
    + idwmFact("Dollars at API rates", idwmDollars(budget.dollars))
    + `</dl>`);
}

function idwmWorks(works){
  if (!works) return indNone();
  return `<div class="idwm-sheet">`
    + idwmHeader(works.turn)
    + idwmSaid(works.said)
    + idwmContext(works.context)
    + idwmLoop(works.loop, works.totals)
    + idwmBudget(works.budget)
    + `</div>`;
}

indDraw("manor", "works", idwmWorks);
