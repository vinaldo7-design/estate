// The pages that are one scrolling column: Donna's (decision 0121) and
// Gordon's (decision 0124). Each page's own file adds itself to PH_PEERS:
//
//   PH_PEERS.<face> = {agent, name, prefix, chat, open(changed), load(), act(button), every()}
//
//   agent    the name the Mac knows the agent by ("oracle" for Donna)
//   prefix   the start of the page's own button acts ("sel-", "gor-")
//   chat     the route that returns his typed talk with the agent
//   open     draw the page: it was opened, or the face switched to it
//   load     fetch the page's data again and redraw if it moved
//   every    milliseconds between reloads while the page is on screen
//   badge    the count shown beside the page's name in the switch (0 shows none),
//            and badgeSays, the words a screen reader adds after it
//
// phone.js loads after the pages and calls the phPeer functions below; they
// call phApi, phEl, phEntry, phToast and the player from phone.js only at run
// time.

const PH_PEERS = {};
const PHP = {timer: 0, badged: 0, said: 0};
const PHP_BADGE_MS = 120000;     // how often the switch's counts are fetched while another page is up

function phPeerIs(face){ return face in PH_PEERS; }
function phPeerAgent(face){ return PH_PEERS[face].agent; }
// phone.js calls this when a typed turn ends, so the new reply gets its button here.
function phPeerLoad(face){ phPeerPlayButtons(); const p = PH_PEERS[face || PH.face]; return p ? p.load() : undefined; }

// A Play button under each reply in the log that has none yet. An error line
// is not something the agent said, so it gets none.
function phPeerPlayButtons(){
  for (const li of phEl("ph-peer-log").querySelectorAll("li.ph-from-agent")){
    if (li.querySelector('[data-act="peer-play"]') || li.querySelector(".ph-text.ph-err")) continue;
    const who = li.querySelector(".ph-who").textContent;
    const p = Object.values(PH_PEERS).find(x => x.name === who);
    if (!p) continue;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ph-link";
    b.style.gridColumn = "2";
    b.style.justifySelf = "start";
    b.dataset.act = "peer-play";
    b.dataset.voice = p.agent;
    b.setAttribute("aria-label", "Play");
    b.textContent = "Play";
    li.appendChild(b);
  }
}

// Read text aloud in one agent's voice (decision 0157). A refusal from the Mac
// is shown as it was said; no other voice is tried.
async function phPeerSpeak(agent, text){
  const mine = ++PHP.said;      // a later tap wins over a slower earlier one
  phStopVoice();
  // iOS plays sound only after a tap. This is that tap: start the player now,
  // before anything is awaited.
  PHC.audio = PHC.audio || new Audio();
  const hush = URL.createObjectURL(phWav([new Float32Array(160)], PH_RATE));
  PHC.audio.src = hush;
  PHC.audio.play().catch(() => {}).finally(() => URL.revokeObjectURL(hush));
  try {
    const res = await phApi("/phone/api/voice/speak", {text, voice: agent});
    if (!res.ok){
      const why = await res.json().then(d => d.error, () => "");
      if (mine === PHP.said) phToast(why || "Could not speak it.");
      return;
    }
    const wav = await res.arrayBuffer();
    if (mine !== PHP.said) return;
    if (!await phPlayElement(wav) && mine === PHP.said) phToast("The phone would not play it. Tap Play again.");
  } catch (e){
    if (e.message !== "refused") phToast("Could not reach the Mac.");
  }
}

function phPeerOpen(face, changed){
  const p = PH_PEERS[face];
  phEl("ph-peer-talk-label").textContent = `Call ${p.name}`;
  phEl("ph-peer-talk").setAttribute("aria-label", `Call ${p.name}`);
  phEl("ph-peer-scr").setAttribute("aria-label", `${p.name}'s page`);
  if (changed){ phEl("ph-peer-scr").innerHTML = ""; phEl("ph-peer-scr").scrollTop = 0; phEl("ph-report").hidden = true; }
  p.open(changed);
  clearInterval(PHP.timer);
  PHP.timer = setInterval(() => {
    if (!phPeerIs(PH.face)){ clearInterval(PHP.timer); return; }
    if (!document.hidden && document.body.dataset.s === "peer") PH_PEERS[PH.face].load().then(() => phPeerBadge(PH.face));
  }, p.every());
}

// His typed talk with the agent, from the Mac's record of it. One list serves
// both pages, so it is read again when the face has changed.
async function phPeerChat(face){
  const list = phEl("ph-peer-log"), p = PH_PEERS[face];
  if (list.dataset.loaded === face) return;
  list.innerHTML = "";
  try {
    const d = await (await phApi(p.chat)).json();
    list.dataset.loaded = face;
    list.innerHTML = "";
    for (const t of d.turns || []) list.appendChild(phEntry(t.role === "user" ? "user" : "assistant", t.text, t.at, p.name));
    phPeerPlayButtons();
    list.scrollTop = list.scrollHeight;
  } catch (e){ /* the line still works; the next open tries again */ }
}

// The counts in the switch. Each page's data is fetched (its load draws only
// when its own page is up), then its count is set beside its name. A page
// that cannot be reached keeps the count it had.
async function phPeerBadges(force){
  if (!force && Date.now() - PHP.badged < PHP_BADGE_MS) return;
  PHP.badged = Date.now();
  for (const [face, p] of Object.entries(PH_PEERS)){
    if (!p.badge) continue;
    await p.load();
    phPeerBadge(face);
  }
}

function phPeerBadge(face){
  const p = PH_PEERS[face], b = document.querySelector(`.ph-seg [data-face="${face}"]`);
  if (!p || !p.badge || !b) return;
  const n = p.badge();
  b.textContent = p.name;
  b.removeAttribute("aria-label");
  if (n > 0){
    const mark = document.createElement("span");
    mark.className = "ph-seg-n";
    mark.textContent = String(n);
    mark.title = `${n} ${p.badgeSays}`;
    b.appendChild(mark);
    b.setAttribute("aria-label", `${p.name}, ${n} ${p.badgeSays}`);
  }
}

// A press on a page's own button: true when a page took it.
function phPeerAct(b){
  const act = b.dataset.act || "";
  if (act === "peer-play"){
    phPeerSpeak(b.dataset.voice, b.closest("li").querySelector(".ph-text").textContent);
    return true;
  }
  for (const p of Object.values(PH_PEERS)){
    if (act.startsWith(p.prefix)){ p.act(b); return true; }
  }
  return false;
}
