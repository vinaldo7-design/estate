// The talk-model picker: one shared component in every chat composer (decision 0229).
//
// A chip next to Send names the model the next message goes to: the agent's
// saved talk model, or "default (<name>)" when there is none. It never shows the
// model of the last reply; that stays on each reply's receipt line. Pressing
// the chip opens the agent's choices (estate/runtime/talk_models.py CHOICES), and
// a pick posts to POST /api/talk-model. The chip says "Saving..." at once and
// Send is held off until the answer; a good answer names the next model in the
// note under the composer, and a failed one puts the chip back and says why.
//
// A composer uses it in three calls:
//
//   tpkHtml()                -> the chip and its list, placed before Send
//   tpkWire(root, {          -> once, after the composer is built
//     agent() -> the agent the next message goes to
//     talk()  -> the talk payload the page holds (talk_models.payload)
//     keep(t) -> store the server's new talk payload
//     paint() -> redraw the composer (it calls tpkPaint and its own ready check)
//   })
//   tpkPaint(root, talk, agent) -> on every paint
//
// and adds tpkSaving() to its Send check. The composer also holds
// <p class="tpk-note" role="status" hidden></p>, where the note goes.
//
// Used by views/centre.js (each room) and views/command.js (Command).
// Classic script, shared global scope: every top-level name starts with tpk or
// TPK, and every class with tpk-. Its styles are views/talkpick.css.

const TPK = {saving: null, error: null, said: null, wired: false};

// "claude-opus-5-5" as the mockups write it: "Opus 5.5". Any other name is kept.
function tpkName(id){
  const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(String(id));
  return m ? m[1][0].toUpperCase() + m[1].slice(1) + " " + m[2] + "." + m[3] : String(id);
}

function tpkHtml(){
  return `<span class="tpk"><button type="button" class="tpk-chip" aria-haspopup="listbox" aria-expanded="false"></button>`
    + `<span class="tpk-menu" role="listbox" hidden></span></span>`;
}

function tpkMine(talk, agent){
  return talk && talk.agents && agent ? talk.agents[agent] || null : null;
}

// What the chip says: the save in flight, the saved pick, or the default.
function tpkLabel(mine, agent){
  if (TPK.saving && TPK.saving.agent === agent) return "Saving...";
  if (mine.model) return tpkName(mine.model);
  return mine.default ? `default (${tpkName(mine.default)})` : "default";
}

function tpkMenu(mine){
  const saved = mine.model || "";
  const opt = (id, label) => `<button type="button" class="tpk-opt" role="option" data-model="${esc(id)}" aria-selected="${id === saved}">${esc(label)}</button>`;
  const first = `<button type="button" class="tpk-opt" role="option" data-model="" aria-selected="${!saved}">${esc(mine.default ? `default (${tpkName(mine.default)})` : "default")}</button>`;
  return first + (mine.choices || []).map(id => opt(id, tpkName(id))).join("");
}

// The line under the composer: the save, its failure, its result, or the route.
function tpkNote(mine, agent){
  if (TPK.saving && TPK.saving.agent === agent) return {text: "Saving...", bad: false};
  if (TPK.error && TPK.error.agent === agent) return {text: TPK.error.text, bad: true};
  const route = mine.route || "";
  if (TPK.said && TPK.said.agent === agent) return {text: [TPK.said.text, route].filter(Boolean).join(" "), bad: false};
  return {text: route, bad: false};
}

function tpkNext(talk, agent){
  const mine = tpkMine(talk, agent);
  if (!mine) return "";
  const to = mine.model ? tpkName(mine.model) : mine.default ? `the default, ${tpkName(mine.default)}` : "the default";
  return `Next message goes to ${to}.`;
}

function tpkPaint(root, talk, agent){
  if (!root) return;
  const box = root.querySelector(".tpk");
  const noteEl = root.querySelector(".tpk-note");
  const mine = tpkMine(talk, agent);
  if (!box) return;
  box.hidden = !mine;
  if (!mine){ if (noteEl) noteEl.hidden = true; return; }
  root.dataset.tpkAgent = agent;
  const chip = box.querySelector(".tpk-chip");
  const menu = box.querySelector(".tpk-menu");
  const label = tpkLabel(mine, agent);
  const saving = !!TPK.saving;
  if (chip.textContent !== label) chip.textContent = label;
  chip.disabled = saving;
  chip.setAttribute("aria-busy", String(saving));
  chip.setAttribute("aria-label", `Talk model for ${mine.name || agent}: ${label}. Press to change.`);
  const items = tpkMenu(mine);
  if (menu.dataset.html !== items){ menu.dataset.html = items; menu.innerHTML = items; }
  if (noteEl){
    const note = tpkNote(mine, agent);
    if (noteEl.textContent !== note.text) noteEl.textContent = note.text;
    noteEl.hidden = !note.text;
    noteEl.classList.toggle("tpk-bad", note.bad);
  }
}

function tpkClose(box){
  const menu = box.querySelector(".tpk-menu");
  const chip = box.querySelector(".tpk-chip");
  if (menu) menu.hidden = true;
  if (chip) chip.setAttribute("aria-expanded", "false");
}

function tpkWire(root, hooks){
  root.addEventListener("click", e => {
    const chip = e.target.closest(".tpk-chip");
    const opt = e.target.closest(".tpk-opt");
    if (chip && root.contains(chip)){
      const box = chip.closest(".tpk");
      const menu = box.querySelector(".tpk-menu");
      const open = menu.hidden;
      menu.hidden = !open;
      chip.setAttribute("aria-expanded", String(open));
      if (open){ const on = menu.querySelector('[aria-selected="true"]') || menu.querySelector(".tpk-opt"); if (on) on.focus(); }
    } else if (opt && root.contains(opt)){
      tpkClose(opt.closest(".tpk"));
      // the chip is disabled while the save runs, so focus goes back to it after
      tpkSave(hooks, hooks.agent(), opt.dataset.model).then(() => {
        const back = root.querySelector(".tpk-chip");
        if (back && document.activeElement === document.body) back.focus();
      });
    }
  });
  root.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    const box = e.target.closest && e.target.closest(".tpk");
    if (!box) return;
    tpkClose(box);
    const chip = box.querySelector(".tpk-chip");
    if (chip) chip.focus();
  });
  if (!TPK.wired){
    TPK.wired = true;
    document.addEventListener("click", e => {
      document.querySelectorAll(".tpk").forEach(box => { if (!box.contains(e.target)) tpkClose(box); });
    });
  }
}

// Save one agent's pick; "" means the default. The talk data is replaced only
// on a good answer, so on a failure the chip falls back to what was saved.
async function tpkSave(hooks, agent, model){
  const mine = tpkMine(hooks.talk(), agent);
  if (!mine || TPK.saving) return;
  TPK.saving = {agent, model}; TPK.error = null; TPK.said = null; hooks.paint();
  let out;
  try { out = await postJSON("/api/talk-model", {agent, model}); }
  catch (e) { out = {error: "The dashboard server did not answer."}; }
  TPK.saving = null;
  if (out && out.ok && out.talk){
    hooks.keep(out.talk);
    TPK.said = {agent, text: tpkNext(out.talk, agent)};
  } else {
    TPK.error = {agent, text: `Not saved, still ${tpkLabel(mine, agent)}: ${(out && out.error) || "the server refused it."}`};
  }
  hooks.paint();
}

const tpkSaving = () => !!TPK.saving;
