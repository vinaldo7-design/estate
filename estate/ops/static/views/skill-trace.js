// estate dashboard v2: the skill trace. The Skills tab of a turn shows every
// skill's match against the turn's message: the shared words, the score, the
// threshold and whether it loaded. "Should have fired" writes to the miss
// list, which #skills shows. Data: the turn's skill_match event (logged by
// SkillLoader.ranked, the matcher itself), /api/skill-misses, /api/skill-miss.

async function lgMiss(turnId, skill, flagged){
  await postJSON("/api/skill-miss", {turn_id: turnId, skill, flagged: !!flagged});
  lgStale("turn:" + turnId); lgStale("skill-misses");
  lgRedraw(); lgPoll();
}

function lgPips(score, threshold){
  const n = Math.max(score, threshold, 1), pips = [];
  for (let i = 0; i < n; i++){
    if (i === threshold) pips.push(`<i class="lg-pip-th" title="The threshold: ${threshold} shared words"></i>`);
    pips.push(`<i class="lg-pip${i < score ? " is-on" : ""}"></i>`);
  }
  if (n === threshold) pips.push(`<i class="lg-pip-th" title="The threshold: ${threshold} shared words"></i>`);
  return `<span class="lg-pips" style="--c:var(--block-skill)" title="${score} shared words; ${threshold} are needed">${pips.join("")}</span>`;
}

function lgSkillTab(ctx){
  const m = ctx.skill_match;
  if (!m) return uiNotice("note",
    "This turn has no recorded skill match. The match is recorded since dashboard v2, for a turn that runs the full loop.");
  const skills = m.skills || [], misses = ctx.misses || [];
  const hit = new Set(skills.flatMap(s => s.terms || []));
  const terms = (m.message_terms || []).map(t => `<span class="lg-term${hit.has(t) ? " is-hit" : ""}">${esc(t)}</span>`).join("");
  const blocks = (ctx.calls || []).flatMap(c => (c.blocks || []).map(b => ({c, b})));
  const rows = skills.map(s => {
    const at = s.loaded ? blocks.find(x => x.b.type === "skill" && x.b.ref === s.name) : null;
    const verdict = s.loaded ? lgState("ok", `loaded, rank ${s.rank}`, "The skill's text went into the system prompt.")
      : s.matched ? lgState("warn", "matched, over the cap", `It reached the threshold, and ${m.cap} better matches loaded instead.`)
      : lgState("blocked", "below the threshold", `It shares ${s.score} words with the message; ${m.threshold} are needed.`);
    const flagged = misses.includes(s.name);
    const act = s.loaded
      ? (at ? `<a class="lg-link" href="${lgTurnHref(ctx.turn_id, at.c.call_index, at.b.block_id)}">Its block in the prompt</a>` : "")
      : uiButton(flagged ? "Flagged: should have fired" : "Should have fired", {level: flagged ? "secondary" : "tertiary", size: "sm",
          onclick: `lgMiss('${esc(ctx.turn_id)}','${esc(s.name)}',${flagged ? "false" : "true"})`,
          title: flagged ? "Remove this skill from the miss list" : "Add this skill and message to the miss list"});
    return `<div class="lg-skill${s.loaded ? " is-loaded" : ""}">
      <div><span class="lg-skill-name">${esc(s.name)}</span><p class="lg-skill-desc" title="${esc(s.description || "")}">${esc(s.description || "")}</p></div>
      <div class="lg-terms">${(s.terms || []).length ? s.terms.map(t => `<span class="lg-term is-hit">${esc(t)}</span>`).join("")
        : `<span class="lg-faint">no shared word</span>`}</div>
      <span class="lg-mono lg-num">${lgPips(s.score, m.threshold)} ${s.score}</span>${verdict}
      <div class="lg-skill-act">${flagged && !s.loaded ? lgState("warn", "on the miss list") : ""}${act}</div></div>`;
  }).join("");
  const loaded = skills.filter(s => s.loaded).length;
  return `${lgSec("Message words", `${(m.message_terms || []).length} words of three or more letters or digits`)}
    <div class="lg-terms">${terms || `<span class="lg-faint">The message has no word of three or more letters.</span>`}</div>
    <p class="lg-lede">The matcher counts the words a skill's name and description share with the message. A skill loads when it shares at least ${m.threshold} words, and at most ${m.cap} skills load, best score first. A highlighted word is shared with at least one skill.</p>
    ${lgSec("Every skill", `${lgPlural(skills.length, "skill")} scanned, ${loaded} loaded`)}
    <div>${rows || uiNotice("note", "No skill is installed.")}</div>
    <p class="lg-lede">Flag a skill that should have loaded for this message. The flag is saved with the message and the score, on the <a class="lg-link" href="#skills">skill trace page</a>.</p>`;
}

VIEWS.skills = lgView(() => {
  const data = lgFetch("skill-misses", "/api/skill-misses", 5000);
  const list = lgFetch("turns", "/api/turns", 5000);
  const usage = lgFetch("skill-usage", "/api/skill-usage", 15000);
  if (!data || !list) return `<div class="lg">${lgLoading("the skill trace")}</div>`;
  if (data.error || list.error) return `<div class="lg">${lgFailed(data.error ? data : list)}</div>`;
  const misses = data.misses || [], turns = list.turns || [];
  const withSkill = turns.filter(t => (t.skills || []).length);
  const band = uiStatBand([
    {label: "Turns", value: lgTok(turns.length), sub: "recorded"},
    {label: "Turns that loaded a skill", value: lgTok(withSkill.length), sub: turns.length ? lgPct(withSkill.length / turns.length, 0) + " of the turns" : ""},
    {label: "Flagged misses", value: lgTok(misses.length), sub: "skills you said should have fired"},
    {label: "Threshold", value: lgTok(data.threshold), sub: "shared words a skill needs"}]);
  const missTable = misses.length ? uiTable(
    ["Turn", "Skill", "Message", `<span class="lg-num">Score</span>`, "Shared words", ""],
    misses.map(m => [lgTurnLink(m.turn_id), `<span class="lg-mono">${esc(m.skill)}</span>`, esc(lgClip(m.message, 140)),
      `<span class="lg-mono lg-num">${lgTok(m.score)} of ${lgTok(data.threshold)}</span>`,
      esc((Array.isArray(m.terms) ? m.terms : String(m.terms || "").split(",")).filter(Boolean).join(", ") || "none"),
      uiButton("Clear", {level: "tertiary", size: "sm", onclick: `lgMiss('${esc(m.turn_id)}','${esc(m.skill)}',false)`})]))
    : uiNotice("note", "No miss is flagged. Open a turn, go to its Skills tab, and press \u201cShould have fired\u201d on a skill that did not load.");
  const rows = turns.map(t => `<a class="lg-grow" href="${lgTurnHref(t.turn_id, null, null, "skills")}">
    <span class="lg-cap">${lgWhen(t.ts)}</span><span class="lg-tmsg">${esc(t.user_message || "")}</span>
    ${(t.skills || []).length ? lgState("ok", lgPlural(t.skills.length, "skill") + " loaded") : lgState("blocked", "none loaded")}
    <span class="lg-tchips">${(t.skills || []).map(s => lgChip("skill", s)).join("")}</span><span></span></a>`).join("");
  // Decision 0021: the usage log. A turn went well with no thumbs down and no
  // claim correction; a skill unused for the set days is flagged, never removed.
  const usageRows = (usage && !usage.error) ? (usage.skills || []) : [];
  const usageTable = usageRows.length ? uiTable(
    ["Skill", `<span class="lg-num">Loads</span>`, `<span class="lg-num">Went well</span>`,
     `<span class="lg-num">Thumbs down</span>`, `<span class="lg-num">Corrected</span>`, "Last loaded", ""],
    usageRows.map(u => [`<span class="lg-mono">${esc(u.skill)}</span>`,
      `<span class="lg-num">${lgTok(u.loads)}</span>`, `<span class="lg-num">${lgTok(u.went_well)}</span>`,
      `<span class="lg-num">${lgTok(u.thumbs_down)}</span>`, `<span class="lg-num">${lgTok(u.corrected)}</span>`,
      esc(u.last_loaded || "never"),
      u.gone ? lgState("blocked", "no longer on disk")
        : u.unused ? lgState("blocked", `unused ${usage.unused_days}+ days`) : lgState("ok", "in use")]))
    : uiNotice("note", usage ? "No skill is on disk." : "Reading the usage log.");
  return `<div class="lg">${band}
    ${lgSec("Usage", "loads per skill, and how those turns went")}${usageTable}
    ${lgSec("Miss list", "skills flagged as “should have fired”")}<div class="lg-tbl-miss">${missTable}</div>
    ${lgSec("Turns", "open one to see every skill's score")}
    <div><div class="lg-grow is-head"><span class="lg-cap">When</span><span class="lg-cap">Message</span><span class="lg-cap">Result</span>
      <span class="lg-cap">Skills loaded</span><span></span></div>${rows || ""}</div>
    ${turns.length ? "" : uiNotice("note", "No turn is recorded yet.")}</div>`;
});
