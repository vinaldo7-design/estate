// estate dashboard: Fox's page (#fox), decision 0074. Lucius Fox, the
// house's builder: his own chats with the owner, a box that sends to him,
// Call Fox, and his voice, cloned from the owner's own impression and picked
// by ear from a blind A/B. The server decides everything (estate/ops/
// dashboard.py fox_data, estate/runtime/fox_voice.py); this file only draws.
// Data: GET /api/fox. The voice buttons POST /api/fox/voice. A message sent
// here goes through the chat dock with agent "fox", so it is one of his.
// Top-level names start with fx or FX.

const FX = {busy: "", note: ""};

function fxEntry(r){
  const you = r.role === "user";
  return `<li class="fx-entry${you ? "" : " fx-from-fox"}">
    <span class="fx-who">${you ? "You" : "Fox"}</span><time class="fx-time">${esc(r.at || "")}</time>
    <p class="fx-text">${esc(r.text || "")}</p></li>`;
}

// Send what is in Fox's box as a message to him, through the dock's own
// sendChat, so it streams, stops and resumes like any other turn.
async function fxSend(){
  const box = document.getElementById("fx-msg"), input = document.getElementById("dmsg");
  const text = (box && box.value || "").trim();
  if (!text || !input || chatRunning) return;
  input.value = text; autogrow(input); box.value = ""; autogrow(box);
  chatAgentNext = "fox";
  await sendChat(input);
  lgStale("fox"); lgRedraw();
}

function fxCall(){ if (callOn) endCall(); else startCall("fox"); }

async function fxVoiceDo(what, pick){
  FX.busy = what; FX.note = ""; lgRedraw();
  let r = null;
  try { r = await postJSON("/api/fox/voice", {do: what, pick}); } catch(e){ r = {ok: false, error: String(e)}; }
  FX.busy = "";
  FX.note = r && r.ok ? (what === "pick" ? `Kept. Fox speaks with the ${esc(r.variant)} clip from now on.` : "Done.")
                      : esc((r && r.error) || "That failed.");
  lgStale("fox"); lgRedraw();
}

function fxVoice(v){
  if (!v.clip || !v.marker){
    return uiNotice("note", `Fox's voice waits for your own recording. Put <code>fox-impression.mp3</code> and
      <code>RECORDED_BY_OWNER.txt</code> in <code>${esc(v.folder)}</code>. A clip without that file is refused.`);
  }
  const words = Object.entries(v.variants || {}).map(([name, text]) =>
    `<li class="fx-variant"><span class="fx-who">${esc(name)}</span><p class="fx-text">${esc(text)}</p></li>`).join("");
  const make = uiButton(FX.busy === "variants" ? "Making the variants…" : "Make the two variants",
                        {size: "sm", onclick: "fxVoiceDo('variants')"});
  const ab = Object.keys(v.variants || {}).length === 2
    ? uiButton(FX.busy === "ab" ? "Making the A/B…" : "Make the blind A/B", {size: "sm", onclick: "fxVoiceDo('ab')"}) : "";
  const listen = v.ab ? `<div class="fx-ab">
      <div class="fx-side"><span class="fx-who">A</span><audio controls preload="none" src="/api/fox/voice/a" data-slot="audio"></audio>
        ${uiButton("Keep A", {size: "sm", onclick: "fxVoiceDo('pick', 'A')"})}</div>
      <div class="fx-side"><span class="fx-who">B</span><audio controls preload="none" src="/api/fox/voice/b" data-slot="audio"></audio>
        ${uiButton("Keep B", {size: "sm", onclick: "fxVoiceDo('pick', 'B')"})}</div></div>` : "";
  const chosen = v.chosen ? `<p class="fx-meta">Picked ${esc(v.chosen.pick)}, the ${esc(v.chosen.variant)} clip, ${esc(v.chosen.at)}.</p>` : "";
  return `${words ? `<ul class="fx-list">${words}</ul><p class="fx-meta">Transcripts by Parakeet. Correct them in the .txt files if a word is wrong.</p>` : ""}
    <div class="fx-row">${make}${ab}</div>${listen}${chosen}
    ${FX.note ? `<p class="fx-meta">${FX.note}</p>` : ""}`;
}

// Decision 0084: one recipe and the joined graph of the builds that used it.
// The spine is the steps most runs share, in order; a detour hangs under the
// spine step it followed. Every line states a count and the jobs it came from.
function fxJobs(ids){ return (ids || []).map(j => `job ${Number(j)}`).join(", "); }
function fxRecipe(r){
  const g = r.graph || {runs: 0, spine: [], detours: []};
  const hung = after => g.detours.filter(d => d.after === after).map(d =>
    `<li class="fx-detour"><span class="fx-text">${esc(d.step)}</span>
      <span class="fx-meta">detour, ${Number(d.runs)} of ${Number(g.runs)} runs: ${esc(fxJobs(d.jobs))}</span></li>`).join("");
  const branch = after => { const rows = hung(after); return rows ? `<ul class="fx-detours">${rows}</ul>` : ""; };
  const spine = g.spine.map(s => `<li class="fx-spine"><span class="fx-text">${esc(s.step)}</span>
      <span class="fx-meta">${Number(s.runs)} of ${Number(g.runs)} runs</span>${branch(s.step)}</li>`).join("");
  const drawn = g.runs ? `${branch("")}<ol class="fx-graph">${spine}</ol>`
    : `<p class="fx-meta">No build with a kept trace has used it yet, so there is no graph to draw.</p>`;
  return `<section class="fx-recipe"><span class="fx-who">${esc(r.name)} · ${esc(r.status)}${r.stale ? " · stale, not offered" : ""}</span>
    <p class="fx-text">${esc(r.when_to_use)}</p>${drawn}</section>`;
}
function fxRecipes(items){
  if (!items.length) return `<p class="lg-lede">No recipe yet. A build that goes live with every check passed leaves the first one.</p>`;
  return items.map(fxRecipe).join("");
}

VIEWS.fox = lgView(() => {
  const d = lgFetch("fox", "/api/fox", 15000);
  if (!d) return `<div class="lg">${lgLoading("Fox's page")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const rows = d.history || [];
  const talk = rows.length ? `<ol class="fx-list">${rows.map(fxEntry).join("")}</ol>`
    : `<p class="lg-lede">No conversation with Fox yet. Start a message with "Fox," anywhere, or write here.</p>`;
  return `<div class="lg fx">
    <header class="fx-hero"><span class="fx-name">Lucius Fox</span>
      <span class="fx-meta">The house's builder. Calls you Mr Nair. Builds in the workshop copy, never on main.</span>
      <div class="fx-row">${uiButton(typeof callOn !== "undefined" && callOn ? "Hang up" : "Call Fox", {level: "primary", onclick: "fxCall()"})}</div></header>
    ${lgSec("Talk to Fox", `${rows.length} lines`)}
    ${talk}
    <div class="fx-compose"><textarea id="fx-msg" rows="1" data-slot="textarea" placeholder="Message Fox&hellip;" aria-label="Message Fox"
        oninput="autogrow(this)" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();fxSend()}"></textarea>
      ${uiButton("Send", {level: "primary", onclick: "fxSend()"})}</div>
    ${lgSec("Recipes that worked", `${(d.recipes || []).length} learned from live builds`)}
    ${fxRecipes(d.recipes || [])}
    ${lgSec("His voice", d.voice && d.voice.ready ? "ready" : "not yet")}
    ${fxVoice(d.voice || {})}</div>`;
});
