/* The Wing's "How it works": one job opened up as its build tree
   (decision 0154). The sheet is built as DOM nodes, every value set with
   textContent, and handed to the shell as markup. A field nothing records
   draws indNone(). */

const idxRungNames = ["Haiku", "Sonnet", "Opus", "Fable"];
const idxVerdicts = { passed: "passed", merged: "merged", back_to_fox: "back to Fox", not_merged: "not merged" };

function idxEl(tag, cls, ...kids){
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  for (const kid of kids) el.appendChild(kid);
  return el;
}

function idxText(tag, cls, text){
  const el = idxEl(tag, cls);
  el.textContent = String(text);
  return el;
}

function idxNone(){
  const el = idxEl("span", "");
  el.innerHTML = indNone();
  return el;
}

function idxHas(v){ return v !== null && v !== undefined && v !== ""; }

function idxValue(v, cls){ return idxHas(v) ? idxText("span", cls || "", v) : idxNone(); }

function idxNumber(v){
  return idxHas(v) ? idxText("span", "idx-figure", Number(v).toLocaleString("en-GB")) : idxNone();
}

function idxDollars(v){
  return idxHas(v) ? idxText("span", "idx-figure", "$" + Number(v).toFixed(2)) : idxNone();
}

function idxTime(t){
  if (!idxHas(t)) return idxNone();
  const el = idxText("time", "idx-figure", String(t).replace("T", " ").slice(0, 16));
  el.setAttribute("datetime", String(t));
  return el;
}

function idxField(label, value){
  return idxEl("div", "idx-field", idxText("span", "idx-label", label), value);
}

function idxBlock(title, ...kids){
  return idxEl("div", "idx-block", idxText("h4", "idx-heading", title), ...kids);
}

function idxHeader(job){
  const brief = idxHas(job.brief) ? String(job.brief).trim().split("\n")[0] : null;
  const title = idxHas(job.id) ? `Job ${job.id} opened up` : "Job opened up";
  return idxEl("div", "idx-head",
    idxText("h3", "idx-title", title),
    idxEl("div", "idx-facts",
      idxField("Job", idxValue(job.id, "idx-figure")),
      idxField("Status", idxValue(job.label || job.status))),
    idxEl("p", "idx-brief", idxValue(brief)));
}

function idxFiles(files){
  if (!files || !files.length) return idxNone();
  return idxEl("ul", "idx-files", ...files.map(f => idxEl("li", "", idxValue(f))));
}

/* Haiku is first in the markup and the sheet stacks it at the foot. */
function idxLadder(slice){
  const climbed = slice.rungs || [];
  if (!climbed.length) return idxNone();
  const top = climbed[climbed.length - 1];
  const rungs = idxRungNames.map(name => {
    const on = climbed.includes(name);
    const el = idxText("li", "idx-rung" + (on ? " idx-climbed" : "") + (name === top ? " idx-last" : ""), name);
    if (on) el.setAttribute("aria-label", name === top ? `${name}, climbed, last rung` : `${name}, climbed`);
    else el.setAttribute("aria-label", `${name}, not climbed`);
    return el;
  });
  return idxEl("ol", "idx-ladder", ...rungs);
}

function idxStamp(verdict){
  if (!idxHas(verdict)) return idxNone();
  const kind = verdict === "merged" || verdict === "passed" ? " idx-good" : " idx-held";
  return idxText("span", "idx-stamp" + kind, idxVerdicts[verdict] || verdict);
}

function idxSlice(slice){
  return idxEl("li", "idx-slice",
    idxEl("h4", "idx-heading", idxValue(slice.name)),
    idxField("Files", idxFiles(slice.files)),
    idxField("Done", idxValue(slice.done)),
    idxField("Test", idxValue(slice.test, "idx-figure")),
    idxField("Ladder", idxLadder(slice)),
    idxField("Model used", idxValue(slice.model, "idx-figure")),
    idxField("Step-ups", idxNumber(slice.step_ups)),
    idxEl("div", "idx-facts",
      idxField("Minutes", idxNumber(slice.minutes)),
      idxField("Steps", idxNumber(slice.steps)),
      idxField("Tokens", idxNumber(slice.tokens))),
    idxField("Verdict", idxStamp(slice.verdict)),
    idxField("Reason", idxValue(slice.reason)));
}

function idxSlices(slices){
  if (!slices || !slices.length) return idxBlock("Slices", idxNone());
  return idxBlock("Slices", idxEl("ul", "idx-slices", ...slices.map(idxSlice)));
}

function idxReview(review){
  if (!review) return idxBlock("Gordon's blind review", idxNone());
  return idxBlock("Gordon's blind review",
    idxField("Verdict", idxValue(review.verdict)),
    idxField("Reason", idxValue(review.reason)),
    idxField("Time", idxTime(review.at)));
}

function idxCard(card){
  if (!card) return idxBlock("Merge card", idxNone());
  return idxBlock("Merge card",
    idxField("Status", idxValue(card.status)),
    idxField("Pull request", idxValue(card.pr, "idx-figure")),
    idxField("Time", idxTime(card.at)));
}

function idxShip(ship){
  if (!ship || !ship.length) return idxBlock("Ship path", idxNone());
  const steps = ship.map(s => idxEl("li", "idx-step" + (idxHas(s.state) ? " idx-lit" : ""),
    idxText("span", "idx-label", s.step),
    idxValue(s.state),
    idxTime(s.at)));
  return idxBlock("Ship path", idxEl("ol", "idx-ship", ...steps));
}

function idxSpend(spend){
  if (!spend || !spend.length) return idxBlock("Spend by stage", idxNone());
  const head = ["Stage", "Model", "Tokens", "API-equivalent dollars"].map(h => {
    const th = idxText("th", "", h);
    th.setAttribute("scope", "col");
    return th;
  });
  const rows = spend.map(r => idxEl("tr", "",
    ...[idxValue(r.stage), idxValue(r.model, "idx-figure"), idxNumber(r.tokens), idxDollars(r.dollars)]
      .map(v => idxEl("td", "", v))));
  const scroll = idxEl("div", "idx-scroll",
    idxEl("table", "idx-table", idxEl("thead", "", idxEl("tr", "", ...head)), idxEl("tbody", "", ...rows)));
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", "Spend by stage");
  scroll.setAttribute("tabindex", "0");
  return idxBlock("Spend by stage", scroll);
}

function idxWorks(works){
  if (!works.job) return indNone();
  return idxEl("div", "idx-sheet",
    idxHeader(works.job),
    idxSlices(works.slices),
    idxEl("div", "idx-pair", idxReview(works.review), idxCard(works.card)),
    idxShip(works.ship),
    idxSpend(works.spend)).outerHTML;
}

indDraw("wing", "works", idxWorks);
