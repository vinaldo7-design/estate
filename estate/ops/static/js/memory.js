// estate dashboard — inline Memory/SOUL/skill editing actions.
// Split out of app.js: classic <script>, shared global scope (no build
// step, no modules). Load order + rules: static/README.md.

// Decision 0056: "Your file". Correct writes a new fact that replaces the old
// one, forget closes a fact, confirm marks it right. Nothing is deleted.
function correctFact(id){
  const row = document.getElementById("fact-"+id); if(!row) return;
  editing = true;
  const cell = row.querySelector(".fc"); const cur = cell.textContent;
  cell.innerHTML = `<textarea class="editor" id="ef-${id}">${esc(cur)}</textarea>`;
  const act = row.lastElementChild;
  act.innerHTML = uiButton("save", {level: "primary", size: "sm", onclick: `saveCorrection(${id})`})
    + " " + uiButton("cancel", {level: "tertiary", size: "sm", onclick: "editing=false;refresh()"});
  document.getElementById("ef-"+id).focus();
}
async function saveCorrection(id){
  const v = document.getElementById("ef-"+id).value.trim();
  if (!v) return;
  await postJSON("/api/memory", {action: "correct_fact", id, content: v});
  editing = false; refresh();
}
async function confirmFact(id){
  await postJSON("/api/memory", {action: "confirm_fact", id});
  refresh();
}
async function forgetFact(id){
  if (!confirm("Forget this fact? Alfred stops using it; it stays in History.")) return;
  await postJSON("/api/memory", {action: "forget_fact", id});
  refresh();
}
async function delMem(action, id){
  if(!confirm("Delete this from memory?")) return;
  await postJSON("/api/memory", {action, id});
  refresh();
}
// Decision 0021: confirm or reject a fact that waited for the owner
async function pendingFact(verb, id){
  await postJSON("/api/memory", {action: verb + "_pending", id});
  refresh();
}
// dirty-state: a Save button stays muted until its editor actually changes
function dirty(btnId){ editing = true; const b = document.getElementById(btnId); if (b) b.disabled = false; }
async function saveSoul(){
  const v = document.getElementById("soul").value;
  const r = await postJSON("/api/memory", {action:"save_soul", content:v});
  document.getElementById("soul-msg").textContent = r.error ? ("Error: "+r.error) : "Saved — live next turn.";
  if (!r.error){ const b=document.getElementById("soul-save"); if(b) b.disabled=true; editing=false; }
}
async function saveSkill(i){
  const ta = document.getElementById("sk-"+i);
  const r = await postJSON("/api/memory", {action:"save_skill", path:ta.dataset.path, content:ta.value});
  document.getElementById("skmsg-"+i).textContent = r.error ? ("Error: "+r.error) : "Saved — live next turn.";
  if (!r.error){ const b=document.getElementById("sksave-"+i); if(b) b.disabled=true; editing=false; }
}
