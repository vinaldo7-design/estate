// The Estate, step 4 of 7: Builds, the build board page (decision 0090).
//
// Three columns. On the left the job board in its groups, this week's figures
// and the builders. In the centre, for the picked job: its head and contract,
// its steps, the workshop log, Gordon's check and the files changed. On the right the checks,
// the build tree, the recipe in use, the change, the cost of the job, the last
// full test run and, when a merge card waits, Approve merge.
//
// Data: GET /api/buildboard, or GET /api/buildboard?job=<id> once a job is
// picked, read through lgFetch about every 5 s while the page is open. Any
// panel of the answer may be null, and any field inside one: the page hides it
// and never puts a stand-in in its place.
//
// The page's skeleton is built once and kept, as views/logbook.js does: the
// view returns an empty slot, the kept skeleton is put back into it, and each
// panel's innerHTML is written only when its HTML changed, so scrolls and
// keyboard focus survive a poll.
//
// Classic script, shared global scope: every top-level name starts with bbd
// or BBD, and every class with bb-. views/builds.js owns the bd and BD names.

const BBD_URL = "/api/buildboard";
const BBD_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const BBD_STALE_MS = 4 * BBD_POLL_MS;
const BBD_VERDICTS = {merged: "Merged", back_to_fox: "Back to Fox", not_merged: "Not merged"};

const BBD = {
  root: null, parts: {}, html: {}, job: null,
  data: null, dataAt: 0, live: false, held: null, timer: 0,
  busy: false, note: "", noteFor: null,
};

// ---- small formatters --------------------------------------------------------

function bbdClock(value){
  if (value == null || value === "") return "";
  const d = new Date(String(value).replace(" ", "T"));
  return isNaN(d) ? "" : d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
}

function bbdTok(n){
  const v = Number(n) || 0;
  const cut = (x, unit) => (x >= 100 ? Math.round(x) : x.toFixed(1).replace(/\.0$/, "")) + unit;
  if (v >= 1e9) return cut(v / 1e9, "B");
  if (v >= 1e6) return cut(v / 1e6, "M");
  if (v >= 1e3) return cut(v / 1e3, "k");
  return String(Math.round(v));
}

// Minutes to one decimal place, the trailing ".0" dropped.
function bbdMin(m){
  if (m == null || m === "") return "";
  const v = Math.max(0, Number(m) || 0);
  return v.toFixed(1).replace(/\.0$/, "") + " min";
}

const bbdPct = x => (Math.max(0, Math.min(1, Number(x) || 0)) * 100).toFixed(2) + "%";

// A model id written short: its family word and its version, read from the id.
function bbdModel(m){
  if (m == null || m === "") return "";
  const parts = String(m).replace(/^claude-/, "").split("-");
  const word = parts[0] ? parts[0].charAt(0).toUpperCase() + parts[0].slice(1) : "";
  const version = parts.slice(1).filter(p => /^\d+$/.test(p)).join(".");
  return word ? (version ? word + " " + version : word) : String(m);
}

function bbdHead(title, side){
  return `<header class="bb-mh"><h2 class="bb-title">${title}</h2>${side ? `<span class="bb-side-note">${side}</span>` : ""}</header>`;
}

function bbdStat(label, value){
  return `<div class="bb-stat"><span class="bb-cap">${label}</span><b class="bb-num">${value}</b></div>`;
}

// The stored tokens as words, for the Build tree and the Cost panel. A figure
// that was never recorded says so; `what` names the whole when none of it was.
function bbdTokLine(t, what){
  const none = "not recorded";
  if (!t || typeof t !== "object") return [what + none];
  return ["in", "out", "cached"].map(k => t[k] != null ? `${bbdTok(t[k])} ${k}` : `${k} ${none}`);
}

// One label-and-value row.
function bbdRo(label, value){
  return `<li class="bb-ro"><span class="bb-k">${label}</span><span class="bb-v">${value}</span></li>`;
}

// ---- the left column -------------------------------------------------------

function bbdBoard(board, picked){
  if (!board) return "";
  const side = board.today != null ? `${esc(board.today)} jobs today` : "";
  const head = bbdHead("Job board", side);
  const groups = Array.isArray(board.groups) ? board.groups.filter(g => Array.isArray(g.jobs) && g.jobs.length) : [];
  if (!groups.length) return head + `<p class="bb-empty">No jobs on the board.</p>`;
  const body = groups.map(g => {
    const rows = g.jobs.map(j => {
      const on = picked != null && String(j.id) === String(picked);
      const end = j.note ? j.note : bbdClock(j.at);
      return `<li><button type="button" class="bb-row${on ? " bb-on" : ""}" data-job="${esc(j.id)}"${on ? ' aria-current="true"' : ""}>`
        + `<b class="bb-n">${esc(j.id)}</b><span class="bb-text">${esc(j.title || "")}</span>`
        + `<span class="bb-sub">${esc(end || "")}</span></button></li>`;
    }).join("");
    return `<h3 class="bb-grp">${esc(g.label || g.key || "")}</h3><ol class="bb-list">${rows}</ol>`;
  }).join("");
  return head + body;
}

function bbdWeek(week){
  if (!week) return "";
  const stats = [];
  if (week.shipped != null) stats.push(bbdStat("jobs shipped", esc(week.shipped)));
  if (week.rolled_back != null) stats.push(bbdStat("rolled back", esc(week.rolled_back)));
  if (week.first_time_pct != null) stats.push(bbdStat("passed first time", esc(week.first_time_pct) + "%"));
  const trio = stats.length ? `<div class="bb-trio">${stats.join("")}</div>` : "";
  let bars = "";
  const days = Array.isArray(week.days) ? week.days : [];
  if (days.length){
    const max = Math.max(1, ...days.map(d => Number(d.jobs) || 0));
    bars = `<div class="bb-bars">` + days.map(d => {
      const n = Number(d.jobs) || 0;
      const label = `${d.day || d.date || ""}, ${n} ${n === 1 ? "job" : "jobs"}`;
      return `<div class="bb-bl" title="${esc(label)}" aria-label="${esc(label)}" role="img">`
        + `<span class="bb-colbar"><i style="--h:${bbdPct(n / max)}"></i></span>`
        + `<span class="bb-day">${esc(d.day || "")}</span></div>`;
    }).join("") + `</div>`;
  }
  const typical = week.typical_min != null
    ? `<ul class="bb-list">${bbdRo("Typical job, ask to live", esc(bbdMin(week.typical_min)))}</ul>` : "";
  if (!trio && !bars && !typical) return "";
  return bbdHead("This week") + trio + bars + typical;
}

function bbdBuilders(builders){
  if (!builders) return "";
  const side = builders.limit == null ? ""
    : builders.workers != null
      ? `up to ${esc(builders.limit)} jobs at once, ${esc(builders.workers)} workers each`
      : `up to ${esc(builders.limit)} at once`;
  const list = Array.isArray(builders.rows) ? builders.rows : [];
  const rows = list.length
    ? list.map(r => {
      const what = [r.job != null ? `job ${r.job}` : "", r.model ? bbdModel(r.model) : ""].filter(Boolean).join(", ");
      return `<li class="bb-ro" data-agent="${esc(String(r.who || "").toLowerCase())}"><span class="bb-who">${esc(r.who || "")}</span>`
        + `<span class="bb-v">${esc(what)}${r.note ? `, ${esc(r.note)}` : ""}</span></li>`;
    }).join("")
    : `<li class="bb-ro" data-agent="fox"><span class="bb-who">Fox</span><span class="bb-v">idle</span></li>`;
  return bbdHead("Builders", side) + `<ul class="bb-list">${rows}</ul>`;
}

// ---- the centre column -----------------------------------------------------

function bbdDoneState(d){
  if (d.test == null || d.test === "") return "not bound";
  if (d.passed === true) return "pass";
  if (d.passed === false) return "fail";
  return "not run";
}

function bbdJob(job){
  if (!job) return "";
  const sub = [];
  if (job.asked_at && bbdClock(job.asked_at)) sub.push(`Asked at ${bbdClock(job.asked_at)}`);
  if (job.confirmed_at && bbdClock(job.confirmed_at)) sub.push(`Confirmed at ${bbdClock(job.confirmed_at)}`);
  const line = [];
  if (job.word || job.status) line.push(`<span class="bb-tago">${esc(job.word || job.status)}</span>`);
  if (sub.length) line.push(`<span class="bb-sub">${esc(sub.join(", "))}</span>`);
  if (job.pr != null) line.push(`<span class="bb-sub">PR ${esc(job.pr)}</span>`);
  const reason = job.reason ? `<p class="bb-reason">${esc(job.reason)}</p>` : "";
  const head = `<p class="bb-big">Job ${esc(job.id)}, ${esc(job.title || "")}</p>`
    + `<div class="bb-line">${line.join("")}</div>${reason}`;
  const contract = [];
  const items = list => `<ul class="bb-items">${list.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (Array.isArray(job.must) && job.must.length) contract.push(bbdRo("Must", items(job.must)));
  if (Array.isArray(job.must_not) && job.must_not.length) contract.push(bbdRo("Must not", items(job.must_not)));
  if (Array.isArray(job.done_when) && job.done_when.length){
    const done = job.done_when.map(d => `<li class="bb-dw"><span class="bb-text">${d.n != null ? `${esc(d.n)}. ` : ""}${esc(d.says || "")}</span>`
      + `<span class="bb-state">${esc(bbdDoneState(d))}</span></li>`).join("");
    contract.push(bbdRo("Done when", `<ul class="bb-items">${done}</ul>`));
  }
  const body = contract.length ? `<ul class="bb-list bb-contract">${contract.join("")}</ul>` : "";
  return `<div class="bb-jobhead">${head}</div>${body}`;
}

function bbdSteps(steps){
  if (!steps || !Array.isArray(steps.rows) || !steps.rows.length) return "";
  const side = steps.minutes != null ? `${esc(bbdMin(steps.minutes))} so far` : "";
  const rows = steps.rows.map(s => `<li class="bb-step"><span class="bb-text">${esc(s.name || "")}</span>`
    + `<span class="bb-room">${esc([s.room, bbdModel(s.model)].filter(Boolean).join(", "))}</span>`
    + `<span class="bb-sub">${esc(bbdMin(s.minutes))}</span>`
    + `<span class="bb-state">${esc(s.state || "")}</span></li>`).join("");
  return bbdHead("Steps", side) + `<ol class="bb-list">${rows}</ol>`;
}

function bbdLog(log){
  if (!log || !Array.isArray(log.rows) || !log.rows.length) return "";
  const rows = log.rows.map(r => `<li class="bb-logl"><time class="bb-time">${esc(bbdClock(r.at))}</time>`
    + `<span class="bb-text">${esc(r.label || "")}${r.ok === false ? ` <span class="bb-tago">failed</span>` : ""}</span>`
    + `<span class="bb-room">${esc(r.room || "")}</span></li>`).join("");
  return bbdHead("Workshop log", log.live ? "live" : "") + `<ol class="bb-list bb-loglist">${rows}</ol>`;
}

// Gordon's check, as he logs it: one line per step, grouped by round, with
// his verdict in plain words last. Live while the job is with him.
function bbdGordon(g){
  if (!g || !Array.isArray(g.steps) || !g.steps.length) return "";
  let round = null;
  const rows = g.steps.map(r => {
    const head = r.round !== round ? `<li class="bb-cap">Round ${esc(r.round)}</li>` : "";
    round = r.round;
    const tag = r.ok === false ? ` <span class="bb-tago">failed</span>` : r.ok === true ? " (passed)" : "";
    const words = r.step === "verdict" ? `<strong>${esc(r.said || "")}</strong>` : esc(r.said || "");
    return head + `<li class="bb-logl"><time class="bb-time">${esc(bbdClock(r.at))}</time>`
      + `<span class="bb-text">${words}${tag}</span><span class="bb-room">${esc(r.step || "")}</span></li>`;
  }).join("");
  const side = g.live ? "checking now" : (g.rounds ? `sent back ${esc(g.rounds)} of ${esc(g.max)}` : "");
  return bbdHead("Gordon's check", side) + `<ol class="bb-list bb-loglist">${rows}</ol>`;
}

function bbdFiles(files){
  if (!Array.isArray(files) || !files.length) return "";
  const rows = files.map(f => `<li class="bb-file"><span class="bb-text">${esc(f.path || "")}</span>`
    + `<span class="bb-room">${esc(f.slice || "")}</span></li>`).join("");
  return bbdHead("Files changed", esc(files.length)) + `<ul class="bb-list">${rows}</ul>`;
}

// ---- the right column ------------------------------------------------------

function bbdChecks(checks){
  if (!checks) return "";
  const side = checks.clear != null && checks.total != null ? `${esc(checks.clear)} of ${esc(checks.total)} clear` : "";
  let tests = "";
  const t = checks.tests;
  if (t){
    const passed = Number(t.passed) || 0, failed = Number(t.failed) || 0, all = passed + failed;
    const label = `${passed}/${all} tests passed`;
    tests = `<div class="bb-segbar" role="img" aria-label="${esc(label)}" title="${esc(label)}">`
      + `<span class="bb-seg"><i style="--w:${bbdPct(all ? passed / all : 0)}"></i></span>`
      + `<span class="bb-sub">${esc(passed)}/${esc(all)}</span></div>`;
  }
  const review = checks.review ? `<ul class="bb-list">${bbdRo("Blind review", esc(checks.review))}</ul>` : "";
  if (!side && !tests && !review) return "";
  return bbdHead("Checks", side) + tests + review;
}

function bbdTree(slices){
  if (!Array.isArray(slices) || !slices.length) return "";
  const rows = slices.map(s => {
    const bits = [bbdModel(s.model), s.steps != null ? `${s.steps} steps` : "", bbdMin(s.minutes),
      Number(s.step_ups) > 0 ? `${s.step_ups} step-ups` : ""].filter(Boolean);
    const from = bbdClock(s.started_at), to = bbdClock(s.ended_at);
    if (from && to) bits.push(`${from} to ${to}`);
    const used = s.tokens && s.tokens.used != null
      ? ` title="${esc(`in minus cached plus out: ${bbdTok(s.tokens.used)}`)}"` : "";
    const tokens = bbdTokLine(s.tokens, "tokens ").map(b => `<span class="bb-sub">${esc(b)}</span>`).join("");
    const word = BBD_VERDICTS[s.verdict] || s.verdict || "";
    const reason = s.verdict === "not_merged" && s.reason ? `<p class="bb-reason">${esc(s.reason)}</p>` : "";
    return `<li class="bb-slice"><div class="bb-sh"><span class="bb-text">${esc(s.name || "")}</span>`
      + (word ? `<span class="bb-state">${esc(word)}</span>` : "") + `</div>`
      + `<div class="bb-line">${bits.map(b => `<span class="bb-sub">${esc(b)}</span>`).join("")}</div>`
      + `<div class="bb-line"${used}>${tokens}</div>${reason}</li>`;
  }).join("");
  return bbdHead("Build tree", `${esc(slices.length)} slices`) + `<ol class="bb-list">${rows}</ol>`;
}

function bbdRecipe(recipe){
  if (!recipe) return "";
  const rows = [];
  if (recipe.jobs != null) rows.push(`<p class="bb-sub">Learnt from ${esc(recipe.jobs)} past jobs</p>`);
  const followed = recipe.followed ? `<ul class="bb-list">${bbdRo("Followed", esc(recipe.followed))}</ul>` : "";
  return bbdHead("Recipe in use", esc(recipe.status || ""))
    + `<p class="bb-name">${esc(recipe.name || "")}</p>${rows.join("")}${followed}`;
}

function bbdChange(change){
  if (!change) return "";
  const stats = [];
  if (change.files != null) stats.push(bbdStat("files", esc(change.files)));
  if (change.slices != null) stats.push(bbdStat("slices", esc(change.slices)));
  const trio = stats.length ? `<div class="bb-trio">${stats.join("")}</div>` : "";
  const report = change.report ? `<p class="bb-report">${esc(change.report)}</p>` : "";
  if (!trio && !report) return "";
  return bbdHead("The change") + trio + report;
}

function bbdCost(cost){
  if (!cost) return "";
  const side = cost.tokens != null ? `${esc(bbdTok(cost.tokens))} tokens` : "";
  const rooms = Array.isArray(cost.rooms) ? cost.rooms.filter(r => (Number(r.tokens) || 0) > 0) : [];
  let stack = "", legend = "";
  if (rooms.length){
    stack = `<div class="bb-stack" role="img" aria-label="tokens by room">` + rooms.map(r =>
      `<i class="bb-part" style="flex-grow:${Math.max(0, Number(r.tokens) || 0)}" title="${esc(r.room || "")}"></i>`).join("") + `</div>`;
    legend = `<ul class="bb-list bb-legend">` + rooms.map(r => `<li class="bb-leg"><span class="bb-key"></span>`
      + `<span class="bb-text">${esc(r.room || "")}</span><span class="bb-sub">${esc(bbdTok(r.tokens))}</span></li>`).join("") + `</ul>`;
  }
  const usd = cost.api_usd != null ? `<p class="bb-sub">about $${esc((Number(cost.api_usd) || 0).toFixed(2))} at API rates</p>` : "";
  const partial = cost.partial ? `<p class="bb-note">Fox's own turns only; slice workers are not counted</p>` : "";
  const stored = `<p class="bb-sub bb-stored">${esc("In the job store: " + bbdTokLine(cost.stored, "").join(", "))}</p>`;
  return bbdHead("Cost of this job", side) + stack + legend + usd + stored + partial;
}

function bbdSuite(suite){
  if (!suite) return "";
  const stats = [];
  if (suite.passed != null) stats.push(bbdStat("passed", esc(suite.passed)));
  if (suite.failed != null) stats.push(bbdStat("failed", esc(suite.failed)));
  if (suite.skipped != null) stats.push(bbdStat("skipped", esc(suite.skipped)));
  if (!stats.length) return "";
  return bbdHead("Last full test run", esc(bbdClock(suite.ran_at))) + `<div class="bb-trio">${stats.join("")}</div>`;
}

function bbdReady(card, note){
  if (!card) return "";
  const off = !card.ready || BBD.busy ? " disabled" : "";
  const bits = [];
  if (card.pr != null) bits.push(`<span class="bb-sub">PR ${esc(card.pr)}</span>`);
  if (card.review) bits.push(`<span class="bb-sub">review: ${esc(card.review)}</span>`);
  const said = note ? `<p class="bb-refusal" role="status">${esc(note)}</p>` : "";
  const why = card.stuck
    ? "Gordon still finds problems after Fox's rounds of fixes, so it is yours to decide. Approve merges it as it is."
    : "Gordon passed this. Approve merges it and restarts the house. Type ship in the chat, or approve here.";
  return bbdHead(card.stuck ? "Stuck: your call" : "Ready for you")
    + `<p class="bb-note">${esc(why)}</p>`
    + (bits.length ? `<div class="bb-line">${bits.join("")}</div>` : "")
    + `<button type="button" class="bb-bt" data-approve="${esc(card.id)}"${off}>Approve merge</button>${said}`;
}

// ---- the skeleton, built once -------------------------------------------------

function bbdBuild(){
  const root = document.createElement("div");
  root.className = "bb-page";
  root.innerHTML = `
    <p class="bb-fail" data-part="fail" role="status" hidden></p>
    <div class="bb-col bb-left">
      <section class="bb-mod bb-board bb-scroll" data-part="board" hidden></section>
      <section class="bb-mod" data-part="week" hidden></section>
      <section class="bb-mod" data-part="builders" hidden></section>
    </div>
    <div class="bb-col bb-mid">
      <p class="bb-empty" data-part="none" hidden></p>
      <section class="bb-mod" data-part="job" hidden></section>
      <section class="bb-mod" data-part="steps" hidden></section>
      <section class="bb-mod" data-part="log" hidden></section>
      <section class="bb-mod" data-part="gordon" hidden></section>
      <section class="bb-mod" data-part="files" hidden></section>
    </div>
    <div class="bb-col bb-right">
      <section class="bb-mod" data-part="checks" hidden></section>
      <section class="bb-mod" data-part="tree" hidden></section>
      <section class="bb-mod" data-part="recipe" hidden></section>
      <section class="bb-mod" data-part="change" hidden></section>
      <section class="bb-mod" data-part="cost" hidden></section>
      <section class="bb-mod" data-part="suite" hidden></section>
      <section class="bb-mod" data-part="ready" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { BBD.parts[el.dataset.part] = el; });
  BBD.root = root;
  // A button press (click, Enter or Space) on a job row picks it; on the
  // merge button it approves.
  root.addEventListener("click", e => {
    const row = e.target.closest("button[data-job]");
    if (row && root.contains(row)) { bbdPick(row.dataset.job); return; }
    const go = e.target.closest("button[data-approve]");
    if (go && root.contains(go) && !go.disabled) bbdApprove(go.dataset.approve);
  });
}

// ---- drawing ---------------------------------------------------------------

function bbdSet(part, html){
  const el = BBD.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (BBD.html[part] !== html){
    BBD.html[part] = html; el.innerHTML = html;
    // a log that grew shows its newest step: the owner is watching it happen
    const list = (part === "log" || part === "gordon") ? el.querySelector(".bb-loglist") : null;
    if (list) list.scrollTop = list.scrollHeight;
  }
}

const bbdStale = () => !!BBD.dataAt && Date.now() - BBD.dataAt > BBD_STALE_MS;

// The rail link's count: the jobs in the Needs you group.
function bbdRail(board){
  const el = document.getElementById("n-builds");
  if (!el) return;
  const groups = board && Array.isArray(board.groups) ? board.groups : [];
  const needs = groups.find(g => g.key === "needs_you");
  const n = needs && Array.isArray(needs.jobs) ? needs.jobs.length : 0;
  el.textContent = n ? String(n) : "";
}

function bbdPaint(data){
  if (!BBD.root) return;
  // While a newly picked job is read, the last answer stays on screen.
  if (!data && BBD.data) data = BBD.data;
  if (data !== BBD.data){ BBD.data = data; BBD.dataAt = Date.now(); }
  const fail = !data ? "Reading the build board."
    : data.error ? data.error
    : bbdStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  const job = d.job || null;
  const picked = BBD.job != null ? BBD.job : (job ? job.id : null);
  if (!fail) bbdRail(d.board);
  // Keyboard focus goes back to the same job's row, or the merge button,
  // after a redraw.
  const active = document.activeElement;
  const focused = active && BBD.root.contains(active) && (active.dataset.job || active.dataset.approve)
    ? {part: active.closest("[data-part]"), job: active.dataset.job, approve: active.dataset.approve} : null;
  bbdSet("fail", fail ? esc(fail) : "");
  bbdSet("board", bbdBoard(d.board, picked));
  bbdSet("week", bbdWeek(d.week));
  bbdSet("builders", bbdBuilders(d.builders));
  const jobs = d.board && Array.isArray(d.board.groups) && d.board.groups.some(g => Array.isArray(g.jobs) && g.jobs.length);
  bbdSet("none", !job && jobs ? "Pick a job from the board." : "");
  bbdSet("job", bbdJob(job));
  bbdSet("steps", job ? bbdSteps(job.steps) : "");
  bbdSet("log", job ? bbdLog(job.log) : "");
  bbdSet("gordon", job ? bbdGordon(job.gordon) : "");
  bbdSet("files", job ? bbdFiles(job.files) : "");
  bbdSet("checks", job ? bbdChecks(job.checks) : "");
  bbdSet("tree", job ? bbdTree(job.slices) : "");
  bbdSet("recipe", job ? bbdRecipe(job.recipe) : "");
  bbdSet("change", job ? bbdChange(job.change) : "");
  bbdSet("cost", job ? bbdCost(job.cost) : "");
  bbdSet("suite", bbdSuite(d.suite));
  const card = job ? job.card : null;
  bbdSet("ready", bbdReady(card, card && String(BBD.noteFor) === String(card.id) ? BBD.note : ""));
  if (focused && focused.part && !BBD.root.contains(document.activeElement)){
    const again = [...focused.part.querySelectorAll("button[data-job], button[data-approve]")]
      .find(b => (focused.job != null && b.dataset.job === focused.job)
        || (focused.approve != null && b.dataset.approve === focused.approve));
    if (again) again.focus({preventScroll: true});
  }
}

function bbdPick(id){
  if (id == null || id === "") return;
  BBD.job = String(id);
  lgRedraw();
}

// ---- Approve merge -----------------------------------------------------------

async function bbdApprove(id){
  if (id == null || id === "" || BBD.busy) return;
  BBD.busy = true; BBD.note = ""; BBD.noteFor = id; bbdPaint(BBD.data);
  let out;
  try { out = await postJSON("/api/approvals/" + id + "/approve", {}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  BBD.busy = false;
  BBD.note = (out && out.error) || "";
  BBD.noteFor = id;
  lgStale("buildboard"); lgStale("approvals");
  if (typeof lgApprovalsBadge === "function") lgApprovalsBadge();
  bbdPaint(BBD.data);
  lgRedraw();
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus
// and each scroll stood, and whether the page was already on screen.
function bbdHold(){
  const root = BBD.root;
  BBD.live = !!(root && root.isConnected);
  if (!BBD.live){ BBD.held = null; return; }
  const active = document.activeElement;
  BBD.held = {
    focus: root.contains(active) ? active : null,
    scrolls: [...root.querySelectorAll(".bb-scroll, .bb-col")].map(el => [el, el.scrollTop]),
  };
}

function bbdAttach(data){
  const slot = document.getElementById("bb-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!BBD.root) bbdBuild();
  slot.replaceWith(BBD.root);
  const held = BBD.held;
  // Its last answer is not judged stale for the time he spent on another page.
  if (!BBD.live) BBD.dataAt = Date.now();
  if (!BBD.timer) BBD.timer = setInterval(bbdWatch, BBD_POLL_MS);
  bbdPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && BBD.root.contains(held.focus)) held.focus.focus({preventScroll: true});
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function bbdWatch(){
  if (!BBD.root || !BBD.root.isConnected) return;
  if (document.hidden){ BBD.dataAt = Date.now(); return; }   // no judgement while unseen
  bbdPaint(BBD.data);
}

VIEWS.builds = lgView(() => {
  const id = BBD.job;
  const data = id == null
    ? lgFetch("buildboard", BBD_URL, BBD_POLL_MS)
    : lgFetch("buildboard:" + id, BBD_URL + "?job=" + encodeURIComponent(id), BBD_POLL_MS);
  bbdHold();
  queueMicrotask(() => bbdAttach(data));
  return `<div class="bb-slot" id="bb-slot"></div>`;
});
