// The Wing's command centre: Fox (decision 0202), option B, workbench.
//
// The shell's chat with Fox on the left (42%), and on the right a working
// surface with four tabs: Job (the job on the bench: its title block, build
// tree slice by slice, checks, the live workshop log, the change and the files
// so far, and the merge button when it waits for you), Board (every job by
// status), Diff (the change, its files and the last test run) and Recipes.
//
// The chat drives the surface: "show me 11", "open 11" or "/open 11" opens job
// 11 on the Job tab, and "board", "diff" or "recipes" alone open that tab. A
// row on the Board opens its job too.
//
// The panels are the Builds page's own drawings (views/buildboard.js: bbdTree,
// bbdChecks, bbdLog, bbdChange, bbdFiles, bbdBoard, bbdSuite, bbdReady), so the
// two pages show a job the same way. Data: GET /api/centre/wing?job=<id>
// (estate/ops/centre_wing.py). Top-level names start with ctrWing or CTR_WING;
// classes ctw-.

const CTR_WING = {job: "", tab: "job", note: ""};
const CTR_WING_TABS = [["job", "Job"], ["board", "Board"], ["diff", "Diff"], ["recipes", "Recipes"]];

function ctrWingQuery(){ return CTR_WING.job ? "?job=" + encodeURIComponent(CTR_WING.job) : ""; }

function ctrWingReread(){ lgStale("centre-wing"); lgRedraw(); }

function ctrWingTab(tab){
  CTR_WING.tab = tab;
  const page = CTR.pages.wing;
  if (page && page.data) ctrPaint("wing");
}

function ctrWingOpen(id){
  CTR_WING.job = String(id);
  CTR_WING.tab = "job";
  ctrWingReread();
}

// What the owner said, read for a job or a tab. Returns true when it moved the bench.
function ctrWingDrive(text){
  const t = String(text || "").trim();
  const job = /^(?:fox[,:]?\s*)?(?:\/open\s+|(?:show|open)\s+(?:me\s+)?(?:job\s+)?)j?(\d+)\b/i.exec(t);
  if (job){ ctrWingOpen(job[1]); return true; }
  const tab = /^(?:fox[,:]?\s*)?(?:show\s+(?:me\s+)?(?:the\s+)?|open\s+(?:the\s+)?)?(board|diff|recipes)\.?$/i.exec(t);
  if (tab){ ctrWingTab(tab[1].toLowerCase()); return true; }
  return false;
}

// ---- the tabs ---------------------------------------------------------------------

function ctrWingCount(board){
  if (!board || !Array.isArray(board.groups)) return null;
  return board.groups.reduce((n, g) => n + ((g.jobs || []).length), 0);
}

function ctrWingTabs(d){
  const job = d.job, n = ctrWingCount(d.board);
  const proven = Array.isArray(d.recipes) ? d.recipes.filter(r => r.status === "proven").length : null;
  const side = {
    job: job ? "J" + job.id : "none",
    board: n == null ? "not recorded" : `${n} jobs`,
    diff: job && job.change && job.change.files != null ? `${job.change.files} files` : "not recorded",
    recipes: proven == null ? "not recorded" : `${proven} proven`,
  };
  return CTR_WING_TABS.map(([key, label]) => `<button type="button" role="tab" class="ctw-tab" id="ctw-tab-${key}"
      aria-selected="${CTR_WING.tab === key ? "true" : "false"}" aria-controls="ctw-panel" onclick="ctrWingTab('${key}')">
      <b>${label}</b><span>${esc(side[key])}</span></button>`).join("");
}

function ctrWingTitle(job, d){
  const cells = [["Drawn", "Lucius Fox"], ["Model", job.slices && job.slices[0] && job.slices[0].model],
                 ["Job", "J" + job.id], ["PR", job.pr != null ? "PR " + job.pr : null],
                 ["Asked", ctrClock(job.asked_at)], ["Scale", "n.t.s."]];
  return `<dl class="ctw-titleblock">${cells.map(([k, v]) => `<div><dt>${k}</dt><dd>${ctrVal(v)}</dd></div>`).join("")}</dl>`;
}

function ctrWingJob(d){
  const job = d.job;
  if (!job) return `<p class="ctr-empty">No job on the bench. Say "show me" and a job number, or pick one on the Board.</p>`;
  const why = job.reason ? `<p class="ctw-sub">${esc(job.reason)}</p>` : "";
  const mods = [bbdTree(job.slices), bbdChecks(job.checks), bbdLog(job.log), bbdChange(job.change), bbdFiles(job.files),
                bbdReady(job.card, CTR_WING.note)].filter(Boolean).map(h => `<section class="bb-mod">${h}</section>`).join("");
  return `<header class="ctw-jobhead"><span class="ctr-cap">J${esc(job.id)}${CTR_WING.job ? "" : ", the one that most needs a look"}</span>
      <h2 class="ctw-jobtitle">${esc(job.title || "")}</h2><span class="ctw-word">${esc(job.word || job.status || "")}</span>${why}</header>
    <div class="ctw-mods">${mods || `<p class="ctr-empty">Nothing recorded for this job yet.</p>`}</div>${ctrWingTitle(job, d)}`;
}

function ctrWingBoard(d){
  const board = bbdBoard(d.board, d.job ? d.job.id : null);
  const builders = bbdBuilders(d.builders);
  if (!board && !builders) return `<p class="ctr-empty">The job board: ${ctrNone()}</p>`;
  return [board, builders].filter(Boolean).map(h => `<section class="bb-mod">${h}</section>`).join("");
}

function ctrWingDiff(d){
  const job = d.job;
  const parts = [job ? bbdChange(job.change) : "", job ? bbdFiles(job.files) : "", bbdSuite(d.suite)].filter(Boolean);
  if (!parts.length) return `<p class="ctr-empty">The change: ${ctrNone()}</p>`;
  return parts.map(h => `<section class="bb-mod">${h}</section>`).join("");
}

function ctrWingRecipes(list){
  if (list == null) return `<p class="ctr-empty">Recipes: ${ctrNone()}</p>`;
  if (!list.length) return `<p class="ctr-empty">No recipe yet. A build that goes live with every check passed leaves the first one.</p>`;
  return `<ul class="ctw-recipes">${list.map(r => `<li class="ctr-mod"><b>${esc(r.name)}</b>
      <span class="ctw-sub">${esc(r.status || "")}${r.stale ? ", stale, not offered" : ""}${r.runs != null ? ` &middot; ${Number(r.runs)} runs` : ""}</span>
      <p>${esc(r.when_to_use || "")}</p></li>`).join("")}</ul>`;
}

function ctrWingPanel(d){
  if (CTR_WING.tab === "board") return ctrWingBoard(d);
  if (CTR_WING.tab === "diff") return ctrWingDiff(d);
  if (CTR_WING.tab === "recipes") return ctrWingRecipes(d.recipes);
  return ctrWingJob(d);
}

// Fox's scope: a ranging reticle with a slow sweep; reduced motion holds it still.
const CTR_WING_SCOPE = `<svg viewBox="0 0 200 200">
  <circle class="ctw-ring" cx="100" cy="100" r="92"/><circle class="ctw-ring ctw-thin" cx="100" cy="100" r="64"/>
  <circle class="ctw-ring ctw-thin" cx="100" cy="100" r="34"/>
  <path class="ctw-cross" d="M100 4v40M100 156v40M4 100h40M156 100h40"/>
  <path class="ctw-ticks" d="M100 36v6M100 158v6M36 100h6M158 100h6"/>
  <g class="ctw-sweep"><path d="M100 100L100 8A92 92 0 0 1 165 35Z"/></g>
  <circle class="ctw-dot" cx="100" cy="100" r="4"/></svg>`;

ctrRoom("wing", {
  slash: ["/build", "/plan", "/ship", "/rollback", "/open"],
  callArt: CTR_WING_SCOPE,
  callCover: "chat",
  query: ctrWingQuery,
  build: () => `
    <div class="ctw-grid">
      <div data-ctr="chat"></div>
      <section class="ctw-bench" aria-label="Fox's workbench">
        <div class="ctw-tabs" role="tablist" data-part="tabs"></div>
        <div class="ctw-panel bb-page ctr-scroll" id="ctw-panel" role="tabpanel" data-part="panel"></div>
      </section>
    </div>`,
  paint(d, set){
    set("tabs", ctrWingTabs(d));
    set("panel", ctrWingPanel(d));
    const panel = document.getElementById("ctw-panel");
    if (panel) panel.setAttribute("aria-labelledby", "ctw-tab-" + CTR_WING.tab);
  },
  sent(text){ ctrWingDrive(text); },
});

// A Board row opens its job; the merge button approves, as on the Builds page.
document.addEventListener("click", e => {
  const bench = e.target.closest && e.target.closest(".ctw-bench");
  if (!bench) return;
  const row = e.target.closest("button[data-job]");
  if (row){ ctrWingOpen(row.dataset.job); return; }
  const go = e.target.closest("button[data-approve]");
  if (go && !go.disabled) ctrWingApprove(go.dataset.approve);
});

async function ctrWingApprove(id){
  let out;
  try { out = await postJSON("/api/approvals/" + encodeURIComponent(id) + "/approve", {}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  CTR_WING.note = (out && out.error) || "Approved. Fox merges it and the supervisor restarts.";
  lgStale("buildboard"); lgStale("approvals");
  if (typeof lgApprovalsBadge === "function") lgApprovalsBadge();
  ctrWingReread();
}
