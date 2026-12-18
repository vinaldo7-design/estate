// estate dashboard: the Alfred page (#alfred). What Alfred knows about his own
// code, kept apart from what he knows about you: the self card a workshop turn
// starts with, lessons, the eval scoreboard, the build journal, decisions and
// self-skills. docs/decisions/0001-self-memory.md says why it is built this way.
//
// The server computes everything (estate/ops/self_view.py), so this file only
// draws. Data: GET /api/self. The two writes are yours: POST
// /api/self/lesson/confirm and POST /api/self/lesson/retire. Retiring takes a
// second click, because a retired lesson stays retired.

const LGS = {armed: 0, busy: 0, note: "", noteFor: 0};
const LGS_POST = {confirm: "/api/self/lesson/confirm", retire: "/api/self/lesson/retire"};
// status: [state colour, why it reads that way]
const LGS_STATUS = {
  candidate: ["warn", "A workshop session proposed this lesson. It stays off the self card until you confirm it."],
  confirmed: ["ok", "You confirmed this lesson."],
  promoted: ["ok", "This lesson was confirmed and then promoted."],
  retired: ["blocked", "This lesson is retired. A retired lesson stays retired."],
};
const LGS_ORDER = ["candidate", "confirmed", "promoted", "retired"];
const LGS_SOURCE = {test_result: "a test result", commit: "a commit", merge: "a merge",
                    decline: "a decline", owner_words: "your words"};

// self.db keeps UTC; the page shows your clock.
const lgSelfWhen = ts => {
  const d = new Date(ts);
  return isNaN(d) ? esc(ts || "") : esc(d.toLocaleString("en-GB",
    {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"}));
};
const lgSelfPaths = items => (items || []).length
  ? `<span class="al-paths">${items.map(p => `<span class="al-path">${esc(p)}</span>`).join("")}</span>` : "";
const lgSelfScore = (passed, failed) => passed == null ? "not recorded"
  : `${lgTok(passed)} passed, ${lgTok(failed || 0)} failed`;

async function lgSelfLesson(id, action){
  if (action === "retire" && LGS.armed !== id){ LGS.armed = id; LGS.note = ""; lgRedraw(); return; }
  LGS.armed = 0; LGS.busy = id; LGS.note = ""; lgRedraw();
  let out;
  try { out = await postJSON(LGS_POST[action], {id}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  LGS.busy = 0; LGS.note = out.error || ""; LGS.noteFor = id;
  lgStale("self"); lgRedraw();
}
function lgSelfDisarm(){ LGS.armed = 0; lgRedraw(); }

// ---- panels -------------------------------------------------------------------
function lgSelfCard(card){
  const from = card.built_from === "workshop" ? "the workshop copy" : "the copy that is running";
  return `${lgSec("Self card", `${lgTok(card.chars)} of ${lgTok(card.max_chars)} characters`)}
    <div class="lg-plate"><p class="lg-lede">Every Fox build starts with this card. It is built from AGENTS.md,
      docs/status.md and the lessons you confirmed each time it is read, and never stores it. This one is built from ${from}.</p>
      <pre class="al-card">${esc(card.text || "")}</pre></div>`;
}

function lgSelfLessonRow(l){
  const [state, why] = LGS_STATUS[l.status] || ["blocked", ""];
  const id = Number(l.id), busy = LGS.busy === id, armed = LGS.armed === id;
  const can = a => (l.actions || []).includes(a);
  const buttons = [
    can("confirm") && !armed ? uiButton("Confirm", {level: "primary", size: "sm", cls: "al-confirm",onclick: `lgSelfLesson(${id}, 'confirm')`,
      title: "Put this lesson in use. The five most confident lessons in use go on the self card.", attrs: busy ? "disabled" : ""}) : "",
    can("retire") ? uiButton(armed ? "Retire it for good" : "Retire", {level: armed ? "destructive" : "tertiary", size: "sm",
      danger: !armed, onclick: `lgSelfLesson(${id}, 'retire')`, attrs: busy ? "disabled" : "",
      title: "A retired lesson stays retired."}) : "",
    armed ? uiButton("Keep it", {level: "tertiary", size: "sm", onclick: "lgSelfDisarm()"}) : "",
  ].join("");
  const note = LGS.note && LGS.noteFor === id ? `<span class="al-wide">${uiNotice("failed", esc(LGS.note))}</span>` : "";
  return `<div class="al-lesson s-${esc(l.status)}">
    <span class="al-lesson-text">${esc(l.text)}</span>${lgState(state, l.status, why)}
    <span class="al-meta">confidence ${Number(l.confidence).toFixed(2)} · learned from ${esc(LGS_SOURCE[l.source] || l.source)}${
      l.on_card ? " · on the self card" : ""} · changed ${lgSelfWhen(l.updated_at)}</span>
    <span class="al-wide"><span class="lg-cap">Evidence</span> ${esc(l.evidence).split("\n").join("<br>")}</span>
    ${l.reason ? `<span class="al-wide"><span class="lg-cap">Why it moved</span> ${esc(l.reason)}</span>` : ""}
    ${l.relates_to && l.relates_to.length ? `<span class="al-wide">${lgSelfPaths(l.relates_to)}</span>` : ""}
    ${buttons ? `<span class="al-actions">${buttons}</span>` : ""}${note}</div>`;
}
function lgSelfLessons(d){
  const c = d.lesson_counts || {}, lessons = [...(d.lessons || [])]
    .sort((a, b) => LGS_ORDER.indexOf(a.status) - LGS_ORDER.indexOf(b.status));
  const cap = `${lgTok(c.candidate || 0)} waiting for you, ${lgTok((c.confirmed || 0) + (c.promoted || 0))} in use, ${lgTok(c.retired || 0)} retired`;
  return lgSec("Lessons", cap) + (lessons.map(lgSelfLessonRow).join("")
    || uiNotice("note", "Alfred has no lessons yet. A workshop session proposes a lesson in its journal file, and the lesson arrives here as a candidate for you to confirm."));
}

function lgSelfRuns(runs){
  if (!runs.length) return lgSec("Scoreboard") + uiNotice("note", "No eval run is recorded yet. A whole make eval run adds one row.");
  const oldestFirst = [...runs].reverse();
  const max = Math.max(...runs.map(r => r.passed + r.failed), 1);
  const bars = oldestFirst.map(r => `<i class="al-run${r.failed ? " is-red" : ""}" style="--p:${Number(r.passed)};--f:${Number(r.failed)}"
    title="${lgSelfWhen(r.ran_at)}: ${lgSelfScore(r.passed, r.failed)}${r.commit_sha ? ", commit " + esc(r.commit_sha.slice(0, 7)) : ""}"></i>`).join("");
  const change = r => r.change == null ? "" : r.change === 0 ? "0" : (r.change > 0 ? "+" : "−") + lgTok(Math.abs(r.change));
  const rows = runs.slice(0, 8).map(r => [
    lgSelfWhen(r.ran_at),
    `<span class="lg-mono">${esc((r.commit_sha || "").slice(0, 7) || "none")}</span>${r.dirty ? ` <span class="lg-cap" title="The tree had uncommitted changes during this run.">uncommitted changes</span>` : ""}`,
    `<span class="lg-mono">${esc(r.branch || "")}</span>`,
    lgNumCell(lgTok(r.passed)), lgNumCell(change(r)),
    r.failed ? lgState("bad", `${lgTok(r.failed)} failed`, (r.failing || []).join("\n")) : lgNumCell("0"),
    lgNumCell(lgTok(r.skipped)), lgNumCell(`${Number(r.duration_s).toFixed(0)}s`),
  ]);
  const latest = runs[0];
  const failing = latest.failed && (latest.failing || []).length
    ? `<div class="al-failing"><span class="lg-cap">Failing in the latest run</span>${latest.failing.slice(0, 12).map(t =>
        `<span class="al-path">${esc(t)}</span>`).join("")}${latest.failing.length > 12 ? `<span class="lg-faint">and ${lgTok(latest.failing.length - 12)} more</span>` : ""}</div>` : "";
  return `${lgSec("Scoreboard", `${lgPlural(runs.length, "whole make eval run")}, oldest on the left`)}
    <div class="lg-plate"><div class="al-trend" style="--max:${max}">${bars}</div>
      <div class="al-trend-axis"><span>0</span><span>each bar is one run, drawn from zero to ${lgTok(max)} tests</span></div>${failing}</div>
    ${uiTable(["Ran", "Commit", "Branch", "Passed", "Change", "Failed", "Skipped", "Took"], rows)}`;
}

// Flaky tests (decision 0012): red in one make eval run, green in the next,
// and the test file's hash the same in both.
function lgSelfFlaky(items){
  const rows = (items || []).slice(0, 12).map(f => [`<span class="al-path">${esc(f.test)}</span>`,
    lgNumCell(`${lgTok(f.red_run)} to ${lgTok(f.green_run)}`), lgNumCell(lgTok(f.times))]);
  return lgSec("Flaky tests", lgPlural((items || []).length, "test") + " went red then green with no change to their file")
    + (rows.length ? uiTable(["Test", "Latest runs", "Times"], rows)
       : uiNotice("note", "No test has gone red and then green without a change to its file."));
}

// Capability tests (decision 0012): expected to fail today, run by make
// eval-capability, never part of the regression trend above.
function lgSelfCapability(cap){
  const runs = cap.runs || [], ready = cap.ready || [];
  if (!runs.length) return lgSec("Capability tests") + uiNotice("note",
    "No capability run is recorded yet. make eval-capability runs the tests marked capability, the ones Alfred is expected to fail today.");
  const rate = r => { const t = r.passed + r.failed; return t ? `${Math.round(100 * r.passed / t)}%` : "none"; };
  const rows = runs.slice(0, 5).map(r => [lgSelfWhen(r.ran_at),
    `<span class="lg-mono">${esc((r.commit_sha || "").slice(0, 7) || "none")}</span>`,
    lgNumCell(lgTok(r.passed)), lgNumCell(lgTok(r.failed)), lgNumCell(rate(r))]);
  const grads = ready.length
    ? `<div class="al-failing"><span class="lg-cap">Ready to graduate: passed ${lgTok(cap.streak)} capability runs in a row. Take the marker off.</span>${
        ready.map(t => `<span class="al-path">${esc(t)}</span>`).join("")}</div>`
    : `<p class="lg-faint">No capability test has passed ${lgTok(cap.streak)} runs in a row yet.</p>`;
  return `${lgSec("Capability tests", `latest pass rate ${rate(runs[0])}`)}
    ${uiTable(["Ran", "Commit", "Passed", "Failed", "Pass rate"], rows)}<div class="lg-plate">${grads}</div>`;
}

function lgSelfJournal(entries){
  const entry = e => `<section class="al-entry lg-plate">
    <div class="al-entry-head"><b>${esc(e.happened_on || e.key)}</b><span class="lg-mono lg-dim">${esc(e.key)}</span>
      ${e.branch ? `<span class="lg-mono lg-dim">${esc(e.branch)}</span>` : ""}${e.commit_sha ? `<span class="lg-mono lg-dim">${esc(e.commit_sha.slice(0, 7))}</span>` : ""}</div>
    ${lgKV([["Asked", esc(e.asked)], ["Changed", esc(e.changed)], ["Outcome", esc(e.outcome)],
            e.hard ? ["What was hard", esc(e.hard)] : null,
            e.before_passed != null || e.after_passed != null
              ? ["Evals", `${lgSelfScore(e.before_passed, e.before_failed)} before, ${lgSelfScore(e.after_passed, e.after_failed)} after`] : null])}
    ${lgSelfPaths(e.relates_to)}</section>`;
  return lgSec("Build journal", lgPlural(entries.length, "workshop session"))
    + (entries.map(entry).join("") || uiNotice("note", "No workshop session has left a journal entry yet. A session writes one JSON file in docs/journal/, and Alfred imports it after its branch is merged."));
}

function lgSelfDecisions(items){
  const one = d => `<section class="al-entry lg-plate">
    <div class="al-entry-head"><b>${esc(d.title)}</b><span class="lg-mono lg-dim">${esc(d.file)}</span></div>
    <div class="al-prose">${renderMarkdown(d.chosen || "")}</div>
    ${d.why ? `<details class="al-more"><summary>Why</summary><div class="al-prose">${renderMarkdown(d.why)}</div></details>` : ""}
    ${d.second ? `<details class="al-more"><summary>Second choice</summary><div class="al-prose">${renderMarkdown(d.second)}</div></details>` : ""}</section>`;
  return lgSec("Decisions", lgPlural(items.length, "file") + " in docs/decisions/")
    + (items.map(one).join("") || uiNotice("note", "No decision is recorded yet."));
}

// Decision 0084: a recipe is a self-skill on the trust ladder. You can confirm
// a trial recipe (it becomes proven) or retire one; retiring takes a second click.
const LGS_RECIPE = {
  trial: ["warn", "Learned from a build that went live. Two followed builds that go live prove it, or you confirm it."],
  proven: ["ok", "Two followed builds went live, or you confirmed it."],
  retired: ["blocked", "Retired. It is never offered to a build again."],
};
const LGR = {armed: 0, busy: 0, note: "", noteFor: 0};
async function lgSelfRecipe(id, action){
  if (action === "retire" && LGR.armed !== id){ LGR.armed = id; LGR.note = ""; lgRedraw(); return; }
  LGR.armed = 0; LGR.busy = id; LGR.note = ""; lgRedraw();
  let out;
  try { out = await postJSON(`/api/self/recipe/${action === "retire" ? "retire" : "confirm"}`, {id}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  LGR.busy = 0; LGR.note = out.error || ""; LGR.noteFor = id;
  lgStale("self"); lgRedraw();
}
function lgSelfRecipeDisarm(){ LGR.armed = 0; lgRedraw(); }
function lgSelfRecipeRow(s){
  if (!s.status) return "";
  const [state, why] = LGS_RECIPE[s.status] || ["blocked", ""];
  const id = Number(s.id), busy = LGR.busy === id, armed = LGR.armed === id;
  const can = a => (s.actions || []).includes(a);
  const buttons = [
    can("confirm") && !armed ? uiButton("Confirm", {level: "primary", size: "sm", onclick: `lgSelfRecipe(${id}, 'confirm')`,
      title: "Mark this recipe proven.", attrs: busy ? "disabled" : ""}) : "",
    can("retire") ? uiButton(armed ? "Retire it for good" : "Retire", {level: armed ? "destructive" : "tertiary", size: "sm",
      danger: !armed, onclick: `lgSelfRecipe(${id}, 'retire')`, attrs: busy ? "disabled" : "",
      title: "A retired recipe stays retired and is never offered."}) : "",
    armed ? uiButton("Keep it", {level: "tertiary", size: "sm", onclick: "lgSelfRecipeDisarm()"}) : "",
  ].join("");
  const note = LGR.note && LGR.noteFor === id ? uiNotice("failed", esc(LGR.note)) : "";
  return `<span class="al-meta">${lgState(state, s.status, why)}${s.stale ? ` not offered: a step names ${esc(s.stale)}, which is gone` : ""}${
      s.reason ? ` · ${esc(s.reason)}` : ""}</span>
    ${(s.pitfalls || []).length ? `<span class="al-meta"><span class="lg-cap">Pitfalls</span> ${s.pitfalls.map(esc).join("<br>")}</span>` : ""}
    ${buttons ? `<span class="al-actions">${buttons}</span>` : ""}${note}`;
}

function lgSelfSkills(items){
  const one = s => `<section class="al-entry lg-plate">
    <div class="al-entry-head"><b>${esc(s.name)}</b><span class="lg-dim">${esc(s.when_to_use)}</span></div>
    <ol class="al-steps">${(s.steps || []).map(step => `<li>${esc(step)}</li>`).join("")}</ol>
    ${lgSelfRecipeRow(s)}
    <span class="al-meta"><span class="lg-cap">Evidence</span> ${esc(s.evidence).split("\n").join("<br>")}</span>${lgSelfPaths(s.relates_to)}</section>`;
  return lgSec("Self-skills", lgPlural(items.length, "procedure") + " that worked")
    + (items.map(one).join("") || uiNotice("note", "Alfred has no self-skills yet. A workshop session proposes one in its journal file."));
}

// ---- the cluster on the Workflows page (#workflows) -----------------------------
// js/views.js calls lgSelfGraph() from the Workflows page. The server sends every
// node with its column and row (estate/ops/self_view.py), so this only turns
// them into pixels. Data: GET /api/self/graph.
const LGS_KIND = {journal: "Journal entry", decision: "Decision", lesson: "Lesson", skill: "Self-skill", file: "File", test: "Test"};

function lgSelfGraphTip(n){
  const kind = LGS_KIND[n.kind] || n.kind;
  if (n.kind === "lesson") return `${kind}, ${n.status}: ${n.label}\nEvidence: ${n.detail}`;
  if (n.kind === "skill") return `${kind}: ${n.label}\nWhen to use it: ${n.detail}`;
  if (n.kind === "decision") return `${kind}: ${n.label}\n${n.detail}`;
  if (n.kind === "journal") return `${kind}: ${n.label}\nWhat changed: ${n.detail}`;
  if (n.missing) return `${kind}: ${n.label}\nThis path is not a file in this checkout.`;
  if (n.kind === "file") return `${kind}: ${n.label}\n${lgPlural(n.tests || 0, "test")} in evals/deterministic/ import it.`;
  return `${kind}: ${n.label}`;
}

function lgSelfGraphSvg(g){
  const W = 236, H = 28, GX = 96, GY = 10, PAD = 12, TOP = 30, CHARS = 34;
  const rows = Math.max(...g.columns.map(c => c.nodes), 1);
  const width = PAD * 2 + g.columns.length * (W + GX) - GX;
  const height = TOP + rows * (H + GY) - GY + PAD;
  const at = Object.fromEntries(g.nodes.map(n => [n.id, {x: PAD + n.column * (W + GX), y: TOP + n.row * (H + GY), n}]));
  const dim = id => at[id].n.status === "candidate";
  const edge = e => {
    let a = at[e.src], b = at[e.dst];
    if (!a || !b) return "";
    const cls = `al-g-edge k-${esc(e.kind)}${dim(e.src) || dim(e.dst) ? " is-dim" : ""}`;
    if (a.n.column === b.n.column){
      const x = a.x + W, bend = x + GX * 0.45;
      return `<path class="${cls}" d="M${x} ${a.y + H / 2} C${bend} ${a.y + H / 2} ${bend} ${b.y + H / 2} ${x} ${b.y + H / 2}"/>`;
    }
    if (a.n.column > b.n.column) [a, b] = [b, a];
    const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, mx = (x1 + x2) / 2;
    return `<path class="${cls}" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}"/>`;
  };
  const node = ({x, y, n}) => {
    // A path keeps its end, where the file name is. A sentence keeps its start.
    const isPath = n.kind === "file" || n.kind === "test";
    const label = isPath && n.label.length > CHARS ? "…" + n.label.slice(1 - CHARS) : lgClip(n.label, CHARS);
    return `<g class="al-g-node k-${esc(n.kind)}${n.status === "candidate" ? " is-candidate" : ""}${n.missing ? " is-missing" : ""}">
      <title>${esc(lgSelfGraphTip(n))}</title>
      <rect x="${x}" y="${y}" width="${W}" height="${H}" rx="${n.kind === "lesson" ? H / 2 : 2}"/>
      <text x="${x + 10}" y="${y + H / 2}">${esc(label)}</text></g>`;
  };
  const heads = g.columns.map((c, i) =>
    `<text class="al-g-col" x="${PAD + i * (W + GX)}" y="14">${esc(c.label)} · ${lgTok(c.nodes)}</text>`).join("");
  return `<div class="al-g-wrap"><svg class="al-g" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img"
      aria-label="Alfred's self-memory: decisions, lessons, self-skills, files and tests">
    ${heads}${g.edges.map(edge).join("")}${Object.values(at).map(node).join("")}</svg></div>`;
}

function lgSelfGraph(){
  const title = `<h2>Alfred's self-memory: what each decision and lesson is about</h2>`;
  const g = lgFetch("self-graph", "/api/self/graph", 30000);
  if (!g) return title + uiCard(`<span class="empty">Loading the self-memory graph.</span>`);
  if (g.error) return title + uiNotice("failed", esc(g.error));
  if (!(g.nodes || []).length)
    return title + uiCard(`<span class="empty">Alfred has no decisions, lessons or self-skills yet, so there is nothing to join.</span>`);
  const waiting = g.nodes.filter(n => n.status === "candidate").length;
  const has = kind => g.edges.some(e => e.kind === kind);
  const notes = [
    has("records") ? "A journal entry is joined to each decision and file its session relates to." : "",
    g.journal_not_drawn ? `Only the newest 30 journal entries are drawn; ${lgPlural(g.journal_not_drawn, "older entry")} ${g.journal_not_drawn === 1 ? "is" : "are"} left out.` : "",
    has("cites") ? "A decision is joined to each file that its record names." : "",
    has("relates") ? "A lesson or a self-skill is joined to each file, test or decision it relates to." : "",
    has("covers") ? "A dashed line joins a file to a test that imports it." : "",
    waiting ? `${lgPlural(waiting, "lesson")} ${waiting === 1 ? "is" : "are"} dim: a candidate stays dim until you confirm it on ${uiLink("the Alfred page", "#alfred")}.` : "",
    g.retired_lessons ? `${lgPlural(g.retired_lessons, "retired lesson")} ${g.retired_lessons === 1 ? "is" : "are"} left out.` : "",
    g.tests_not_drawn ? `A file shows at most 8 of its tests, so ${lgPlural(g.tests_not_drawn, "more test link")} ${g.tests_not_drawn === 1 ? "is" : "are"} not drawn. Hover over a file for its count.` : "",
  ].filter(Boolean).join(" ");
  return title + uiCard(`${lgSelfGraphSvg(g)}
    <div class="meta" style="margin-top:var(--space-2)">${notes} The server reads these links from the files and the database, so no model drew this picture.</div>`);
}

VIEWS.alfred = lgView(() => {
  const d = lgFetch("self", "/api/self", 5000);
  if (!d) return `<div class="lg">${lgLoading("what Alfred knows about himself")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const c = d.lesson_counts || {}, runs = d.runs || [], latest = runs[0];
  const band = uiStatBand([
    {label: "lessons in use", value: lgTok((c.confirmed || 0) + (c.promoted || 0))},
    {label: "waiting for you", value: lgTok(c.candidate || 0)},
    {label: "latest eval run", value: latest ? lgTok(latest.passed) : "none",
     sub: latest ? (latest.failed ? `${lgTok(latest.failed)} failed` : "none failed") : "", tone: latest && !latest.failed ? "ok" : ""},
    {label: "journal entries", value: lgTok((d.journal || []).length)},
    {label: "decisions", value: lgTok((d.decisions || []).length)},
    {label: "self-skills", value: lgTok((d.skills || []).length)},
  ]);
  return `<div class="lg al">${band}
    <p class="lg-lede">This is Fox's memory of building the house: lessons, the journal and the test runs, kept in its own database apart from Alfred's memory of you (decision 0082).
      Nothing about a person is accepted into it. ${uiLink("The Workflows page", "#workflows")} draws how these pieces connect.</p>
    ${lgSelfCard(d.card || {})}${lgSelfLessons(d)}${lgSelfRuns(runs)}${lgSelfFlaky(d.flaky)}${lgSelfCapability(d.capability || {})}
    ${lgSelfJournal(d.journal || [])}${lgSelfDecisions(d.decisions || [])}${lgSelfSkills(d.skills || [])}</div>`;
});
