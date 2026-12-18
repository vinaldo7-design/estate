// estate dashboard — render/refresh loop, resizers/chrome, voice, bootstrap (LOADS LAST).
// Split out of app.js: classic <script>, shared global scope (no build
// step, no modules). Load order + rules: static/README.md.

let activeView = null, activeSub = null;
// The hash keys stay as they are — #settings is linked from graph.js, views.js,
// the README and DEMO-CHECKLIST, and from anyone's bookmark. Only the LABEL
// moved: after the Connections registry took keys, providers and integrations
// out of that page, what remained was two switches that change how a turn runs,
// which is a behaviour, not a setting.
const TITLES = {command:"Command Center", chat:"Chat & watch",
                observability:"Observability — what each turn did, cost and remembered",
                evals:"Evals — whether a turn or a release was good",
                // Decision 0091: the old Overview and Graph pages, at their new addresses.
                harness:"Harness — every pillar on one page",
                workflows:"Graph workflows — structure around the loop",
                // Decision 0092: the Estate's Memory page; the old one keeps #memory.
                memorybook:"Memory — what Alfred and Fox keep, store by store",
                memory:"Memory pillars — skills, facts, episodes and consolidation",
                // Decision 0093: the Estate's Settings page; Behaviour keeps #settings.
                switchboard:"Settings — models, limits, what they may do and the master switch",
                settings:"Behaviour — how a turn runs",
                database:"Database — everything Alfred stores (state.db)",
                // Dashboard v2: the views under static/views/.
                turns:"Turns — open one to see what the model was sent",
                turn:"Turn — every model call, block by block",
                ledger:"Memory ledger — how chat becomes stored memory",
                gate:"Gate audit — when memory was searched, and what a no left out",
                search:"Search — which backend answered each web search, and why",
                skills:"Skill trace — which skills matched, and which you say were missed",
                cost:"Cost by block — where the input tokens go",
                interchange:"Interchange — the routes your turns take through the harness",
                alfred:"Self-memory — what Fox has learned building the house",
                whatsnew:"What's new — the build journal, newest first",
                approvals:"Approvals — every write waits for your verdict",
                inbox:"Inbox — your Gmail, sorted read-only",
                nudges:"Nudges — what the scheduled checks found, on this Mac only",
                people:"People — who Alfred knows about, from facts and promises",
                // Decision 0145: a room's in-depth page (#indepth/<room>).
                indepth:"In depth — what a room did, how it works and what it learned",
                // Decision 0200: a room's command centre (#centre/<room>).
                centre:"Command centre — talk to the room's agent, with his instruments"};
// A view that has no rail link of its own lights the link of the list it opens from.
const NAV_FOR = {turn: "turns"};
function render(){
  if (!D) return;
  // Decision 0088: with no address, the Estate opens on Command.
  let [hashView, subRaw] = (location.hash||"#command").slice(1).split("/");
  // #ops is the Observability page's old name (spec 012); it still opens it.
  // Evals were a tab there and are a page of their own now, so the old
  // #observability/evals link lands on #evals.
  if (hashView === "observability" && subRaw === "evals"){
    history.replaceState(null, "", "#evals");
    hashView = "evals"; subRaw = undefined;
  }
  const v = hashView === "ops" ? "observability" : hashView;
  const sub = subRaw || null;
  // FIRST RUN. With no usable provider, every other page is a page about a
  // loop that cannot run a turn -- and the chat box on Overview looks ready
  // and answers APIConnectionError. The gate sends all of them to setup.
  //
  // There is NO exception, not even #models. An earlier version let that one
  // page through, because it is where a key is entered -- and produced a page
  // with no way back, reachable only from a screen it then hid. The provider
  // modal is a global overlay: setup.js opens the very same one, over the
  // gate, so nothing has to be escaped to configure anything.
  //
  // Nothing is stored and nothing is dismissed: the 5s poll refreshes D, and
  // the moment a provider reads as enabled this branch stops being taken.
  // There is no "I set a key" state to get wrong.
  if (needsSetup(D)){
    document.body.classList.add("first-run");
    document.getElementById("title").textContent = "Set up Alfred";
    document.getElementById("view").innerHTML = VIEWS.setup(D);
    activeView = "setup"; activeSub = null;
    return;
  }
  document.body.classList.remove("first-run");
  const view = VIEWS[v] ? v : "overview";
  const subChanged = sub !== activeSub || view !== activeView;
  // A nav row that names a sub only lights up for that sub.
  const effSub = sub;
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("on",
    a.dataset.v === (NAV_FOR[view] || view) && (!a.dataset.sub || a.dataset.sub === effSub)));
  // The title is "Name — what the page answers". The name is the h1 and the
  // rest sits beside it in a quieter face.
  const [titleName, ...titleRest] = (TITLES[`${view}/${effSub}`] || TITLES[view] || view[0].toUpperCase()+view.slice(1)).split(" — ");
  const titleHtml = esc(titleName) + (titleRest.length ? `<span class="h1-sub">${esc(titleRest.join(" — "))}</span>` : "");
  const titleEl = document.getElementById("title");
  if (titleEl.innerHTML !== titleHtml) titleEl.innerHTML = titleHtml;
  if (view === "harness" || view === "workflows"){
    // don't rebuild mid-animation or the glowing SVG gets wiped
    if (activeView !== view || !animating){ document.getElementById("view").innerHTML = VIEWS[view](D); }
  } else if (typeof lgSelfDrawn === "function" && lgSelfDrawn(view) && !subChanged && !lgWantsDraw()){
    // A v2 view redraws when its data or the address changes, not on every
    // tick, so a selection, a scroll position and a running replay survive.
    lgPoll(view);
  } else if ((view === "memory" || view === "settings" || view === "database" || view === "models" || view === "connections") && editing && !subChanged){
    // don't wipe an in-progress edit on the 5s refresh — but DO switch sub-tabs
  } else {
    editing = false;
    // Rebuilding #view innerHTML resets the scroll. On a same-view refresh (the
    // 5s poll, a sort click) keep the reader where they were — only jump to top
    // on an actual navigation (subChanged), where top is correct.
    const main = document.querySelector("main");
    const keepScroll = !subChanged && main;
    const y = keepScroll ? main.scrollTop : 0;
    document.getElementById("view").innerHTML = VIEWS[view](D, sub);
    if (keepScroll) main.scrollTop = y;
  }
  sonarMark(view, subChanged);
  activeView = view; activeSub = sub;
  document.getElementById("n-gw").textContent = (D.chat_log||[]).length || "";
  document.getElementById("n-loop").textContent = D.stats.turns || "";
  document.getElementById("n-graph").textContent =
    (D.graph && (D.graph.stats.quick + D.graph.stats.full)) || "";
  document.getElementById("n-mem").textContent = (D.facts.length + D.episodes.length) || "";
  document.getElementById("n-tools").textContent = (D.calendar.length + D.outbox.length) || "";
  document.getElementById("n-db").textContent = (D.db && D.db.all_tables.length) || "";
  document.getElementById("n-obs").textContent = D.stats.tool_errors || "";
}
// Sonar (decision 0024): the body names its view, so style.css can drop the
// grid on a dense page; a page change draws the brackets in (design/motion.css);
// and a number that changed since the last draw of the same view flashes once.
// `moved` is a change of view or sub-tab: the numbers there are new, not changed.
let sonarNums = new Map(), sonarPageTimer = null;
function sonarMark(view, moved){
  document.body.dataset.view = view;
  if (moved){
    clearTimeout(sonarPageTimer);
    document.body.classList.add("page-in");
    sonarPageTimer = setTimeout(() => document.body.classList.remove("page-in"), 700);
  }
  const seen = new Map();
  document.querySelectorAll("#view .stat-value, #view .arch .wn").forEach((el, i) => {
    const key = `${view}:${i}`, now = el.textContent;
    if (!moved && sonarNums.has(key) && sonarNums.get(key) !== now){
      el.classList.add("num-flash");
      el.addEventListener("animationend", () => el.classList.remove("num-flash"), {once: true});
    }
    seen.set(key, now);
  });
  sonarNums = seen;
}
let lastFetch = Date.now();
// Marks a request as a timer's poll, not a person doing something — the
// hosted gateway (group E) reads this to decide whether a request counts as
// activity, so a background tab can't hold a container awake forever.
const BG = {"X-Alfred-Background": "1"};
// Set for the duration of a timer-driven refresh() (and reset in its
// `finally`), so a fetch scheduled as a *side effect* of that refresh's
// render() — e.g. a view's deferred load through deferBg — can tell it
// wasn't a person opening a tab, without threading a parameter through
// render()/VIEWS. Read it synchronously (or capture it into a local at
// schedule time); it is only meaningful while that refresh's own synchronous
// call chain is still running.
let bgRefresh = false;
// Defer a load out of a render and carry that render's provenance with it.
// The capture has to happen HERE, synchronously, while the render that
// scheduled it is still on the stack: by the time the timeout runs, refresh()
// has hit its `finally` and bgRefresh is false again, so reading it inside
// the callback would mark every timer-driven load as a person opening a tab.
// Three views made this same capture by hand; one of them getting it wrong is
// silent, so there is one copy of it.
function deferBg(load){
  const bg = bgRefresh;
  setTimeout(() => load(bg), 0);
}
// Decision 0027: the live pill and badges loop only while a turn is in
// progress. The server says so (`working` on /api/data and every events
// poll), so a missed turn_end cannot leave the page moving; diagram.js also
// switches it on at a turn_start, a poll sooner.
function setWorking(on){ document.body.classList.toggle("working", !!on); }
let paused = false, pausedMsg = "";   // set by a "paused" reply; see handleNotOk
function tickLive(){
  if (!D) return;
  if (paused){
    // Keep showing the sentence a "paused" reply sent, not the live/updated
    // line — this 1s tick has no fetch of its own, so it can't overwrite it.
    document.getElementById("sub").innerHTML = `<span class="live paused">${esc(pausedMsg)}</span>`;
    return;
  }
  const ago = Math.round((Date.now()-lastFetch)/1000);
  document.getElementById("sub").innerHTML =
    `<span class="live live-pill"><span class="dot"></span>live</span> · updated ${ago}s ago · ${esc(D.home)}`;
}
let dockRestored = false;
async function restoreDock(background = false){
  // On page load the dock is empty even though the current thread has messages
  // — restore them so a refresh never looks like it lost the chat.
  // `background` is threaded because refresh() below reaches this on the FIRST
  // refresh of any kind, timer-driven included (a 5s poll that lands before
  // the first one finished). Untagged, that request would read as a person
  // opening the dock and hold a hosted container awake.
  dockRestored = true;
  const sid = D && D.current_session;
  if (!sid || CHAT.length || sessionChange) return;   // a new chat is opening: leave it empty
  await loadThreadInto(sid, {setSession: true, background});
}
// A reply whose body is {"code": "paused", "error": "…"} — the hosted
// container went idle and needs a real user action to wake it. Any other
// non-2xx (a 401 from an expired session included) just keeps the last data:
// it used to reassign D unconditionally, so one bad response blanked the
// whole dashboard.
async function handleNotOk(res){
  let body = null;
  try { body = await res.json(); } catch(e){ /* not JSON — nothing to read */ }
  if (body && body.code === "paused"){
    paused = true;
    pausedMsg = body.error || "Paused. Send a message to wake it.";
    stopTimers();
    setWorking(false);   // the polls stop, so nothing else would switch it off
  }
  tickLive();
}
// The ONE place `paused` is cleared, so every route out of the paused state
// is this one. Paused means FROZEN: both polls are stopped and the 1s tick
// re-asserts the sentence, so Memory, Facts, Sessions, Stats, the model chip
// and the harness animation all hold pre-pause data until something clears
// it. Missing one route out is not a cosmetic bug — it shipped once as a
// banner reading "Paused. Send a message to wake it." while the assistant
// was visibly answering the message that was supposed to wake it.
function resumeLive(){
  if (!paused) return;
  paused = false; pausedMsg = "";
  startTimers();
}
async function refresh(background = false){
  bgRefresh = background;
  try {
    const res = await fetch("/api/data", background ? {headers: BG} : undefined);
    if (!res.ok){ await handleNotOk(res); return; }
    D = await res.json(); lastFetch = Date.now();
    setWorking(D.working);
    resumeLive();   // a real reply: whatever paused us is over
    render(); tickLive();
    syncModelChip();  // keep the dock's model pill in sync with the active brain
    applyTele();      // reflect the stats on/off choice (default on)
    syncLiveView(background);   // live-update an opened conversation (e.g. new phone messages)
    if (!dockRestored) restoreDock(background);
  } catch(e){ /* server restarting — keep showing last data */ }
  finally { bgRefresh = false; }
}
// --- resizable columns: drag the thin handle between nav|main and main|dock.
// Width lives in a CSS var + localStorage, so it survives refreshes.
function wireResizer(id, cssVar, key, fromRight, min, max){
  const el = document.getElementById(id);
  if (!el) return;
  el.onmousedown = e => {
    e.preventDefault();
    document.body.classList.add("resizing");
    const move = ev => {
      let w = fromRight ? (window.innerWidth - ev.clientX) : ev.clientX;
      const hi = typeof max === "function" ? Math.max(min, max()) : max;
      w = Math.max(min, Math.min(hi, w));
      document.documentElement.style.setProperty(cssVar, w + "px");
      localStorage.setItem(key, w);
    };
    const up = () => { document.body.classList.remove("resizing");
      document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  };
}
function wireChrome(){
  // The dock keeps its drag handle. The rail collapses instead of resizing,
  // and the collapse is not remembered: a rail that reopens closed hides the
  // navigation from someone coming back (Memory's rule).
  const dw = localStorage.getItem("dockW"); if (dw) document.documentElement.style.setProperty("--dock-w", dw+"px");
  const rail = document.getElementById("nav"), btn = document.getElementById("nav-collapse");
  // The handle stops where main would drop below --main-min: the same limit
  // the dock's CSS clamp holds, so a drag can never squeeze or cover the page.
  // A custom property reads back as its expression ("calc(480px + …)"), not
  // as pixels, so resolve it the way the dock's CSS does: by laying it out.
  const px = v => { const p = document.createElement("div");
    p.style.cssText = `position:absolute;visibility:hidden;width:var(${v})`;
    document.body.appendChild(p); const w = p.getBoundingClientRect().width; p.remove(); return w; };
  const dockMax = () => Math.min(680, window.innerWidth - rail.getBoundingClientRect().width
    - document.getElementById("dock-resizer").getBoundingClientRect().width - px("--main-min"));
  wireResizer("dock-resizer", "--dock-w", "dockW", true, 260, dockMax);
  if (btn) btn.onclick = () => {
    const c = rail.classList.toggle("collapsed");
    btn.setAttribute("aria-expanded", String(!c));
    btn.setAttribute("aria-label", c ? "Expand the sidebar" : "Collapse the sidebar");
    btn.innerHTML = c ? "&#8250;" : "&#8249;";
    // collapsed, the letter alone is on screen, so the name goes in the tooltip
    rail.querySelectorAll(":scope > a").forEach(a => { a.title = c ? a.getAttribute("aria-label") : ""; });
  };
}

// --- voice on the dashboard: record in the browser, transcribe on the server
// with the SAME local Parakeet `make voice` uses (decision 0048). The words are
// sent as your message, and the reply is spoken back (talkTurn) - nothing leaves
// the machine. Voice capture records WAV (uncompressed PCM) via the Web Audio
// API, NOT MediaRecorder's WebM/Opus: WAV is read server-side with the stdlib.
let micCtx = null, micStream = null, micNode = null, micBuf = [], micOn = false;
// The newest hint, kept for pages that hide the dock (views/centre.js says it).
let micLastHint = "";
const micHint = (msg) => { micLastHint = msg || ""; const i = document.getElementById("dmsg");
  if (i){ i.placeholder = msg; setTimeout(()=>{ i.placeholder = "Message Alfred…"; }, 8000); } };

async function toggleMic(){
  const btn = document.getElementById("mic");
  stopVoice();
  if (micOn){ await stopMic(); return; }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia){
    micHint("voice needs a normal browser tab at localhost:7777 — not the IDE preview pane");
    return;
  }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({audio:true});
    micCtx = new (window.AudioContext || window.webkitAudioContext)();
    const source = micCtx.createMediaStreamSource(micStream);
    micNode = micCtx.createScriptProcessor(4096, 1, 1);
    micBuf = [];
    micNode.onaudioprocess = e => micBuf.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    source.connect(micNode); micNode.connect(micCtx.destination);
    micOn = true; btn.classList.add("rec");
  } catch(e){
    console.warn("mic error:", e);
    micHint(e && e.name === "NotAllowedError"
      ? "mic blocked — click the lock icon in the address bar → allow Microphone → reload (macOS: also System Settings ▸ Privacy ▸ Microphone ▸ your browser)"
      : "mic unavailable: " + (e && e.message || e));
  }
}

async function stopMic(){
  const btn = document.getElementById("mic"), input = document.getElementById("dmsg");
  micOn = false; btn.classList.remove("rec");
  try { micNode.disconnect(); } catch(e){}
  micStream.getTracks().forEach(t => t.stop());
  const rate = micCtx.sampleRate;
  micCtx.close();
  const wav = encodeWAV(micBuf, rate);
  const hold = input.placeholder; input.placeholder = "transcribing…";
  // The dashboard's API takes only JSON (decision 0006), so the audio goes as base64.
  let r; try {
    const audio = await new Promise((ok, no) => {
      const fr = new FileReader();
      fr.onload = () => ok(String(fr.result).split(",")[1] || "");
      fr.onerror = no;
      fr.readAsDataURL(wav instanceof Blob ? wav : new Blob([wav]));
    });
    r = await postJSON("/api/voice", {audio});
  }
  catch(e){ r = {error:String(e)}; }
  input.placeholder = hold;
  // Both branches set .value from code, and a textarea never resizes itself -
  // without autogrow a dictated sentence lands in a one-row box, which is the
  // sideways-scrolling bug all over again, reached through the mic.
  if (r.error){ input.value = ""; autogrow(input); micHint("voice: " + r.error); return; }
  if (r.text){ input.value = r.text; autogrow(input); await talkTurn(input); }
}

// --- voice out: a spoken message gets a spoken reply, in the cloned voice
// (POST /api/voice/speak, ESTATE_TTS=mlx). Typed messages stay silent. When the
// voice is off (409) or its server is down, the reply is only shown, and the
// hint says why once.
let voicePlayer = null, voiceHinted = false;
async function talkTurn(input){
  if (chatRunning){ input.focus(); return; }   // a turn is running: the words wait in the box
  await sendChat(input);
  const last = CHAT[CHAT.length - 1];
  if (last && last.role === "alfred" && last.reply && !String(last.reply).startsWith("Error:")) await speakReply(last.reply);
}
// The cloned voice, in two halves so a call can fetch the next sentence while
// this one plays: voiceAudio asks the server for a line (a Blob, or null),
// playVoice plays one and resolves when it ends or is stopped.
// Each request names its voice (decision 0074): Fox's on a call with him.
async function voiceAudio(text){
  const voice = typeof callAgent === "string" ? callAgent : "alfred";
  let res;
  try {
    res = await fetch("/api/voice/speak", {method: "POST",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({text, voice})});
  } catch(e){ return null; }
  if (!res.ok){
    if (!voiceHinted){ voiceHinted = true;
      let body = null; try { body = await res.json(); } catch(e){ /* not JSON */ }
      micHint("voice: " + ((body && body.error) || ("HTTP " + res.status))); }
    return null;
  }
  return await res.blob();
}
async function playVoice(blob){
  if (!blob) return;
  stopVoice();
  const url = URL.createObjectURL(blob), player = new Audio(url);
  voicePlayer = player;
  await new Promise(done => {
    player.onended = player.onpause = player.onerror = done;
    player.play().catch(done);
  });
  URL.revokeObjectURL(url);
  if (voicePlayer === player) voicePlayer = null;
}
async function speakReply(text){ await playVoice(await voiceAudio(text)); }
// Pressing the mic again while he is talking stops him first.
function stopVoice(){ if (voicePlayer){ voicePlayer.pause(); voicePlayer = null; } }

// float32 chunks → 16-bit PCM mono WAV blob
function encodeWAV(chunks, rate){
  let n = 0; chunks.forEach(c => n += c.length);
  const pcm = new Float32Array(n); let off = 0; chunks.forEach(c => { pcm.set(c, off); off += c.length; });
  const buf = new ArrayBuffer(44 + pcm.length * 2), view = new DataView(buf);
  const str = (o, s) => { for (let i=0;i<s.length;i++) view.setUint8(o+i, s.charCodeAt(i)); };
  str(0,"RIFF"); view.setUint32(4, 36 + pcm.length*2, true); str(8,"WAVE"); str(12,"fmt ");
  view.setUint32(16,16,true); view.setUint16(20,1,true); view.setUint16(22,1,true);
  view.setUint32(24,rate,true); view.setUint32(28,rate*2,true); view.setUint16(32,2,true); view.setUint16(34,16,true);
  str(36,"data"); view.setUint32(40, pcm.length*2, true);
  let o = 44; for (let i=0;i<pcm.length;i++){ const s = Math.max(-1, Math.min(1, pcm[i])); view.setInt16(o, s<0 ? s*0x8000 : s*0x7FFF, true); o += 2; }
  return new Blob([view], {type:"audio/wav"});
}
function wireMic(){ const b = document.getElementById("mic"); if (b) b.onclick = toggleMic; }

// --- the two timer-driven polls (5s data, 450ms live-harness animation) —
// stopped while the tab is hidden so a background tab can't hold a hosted
// container awake, and restarted when it's shown again. Named intervals
// (not bare setInterval calls) so stopTimers() has something to clear.
let refreshTimer = null, pollTimer = null;
function startTimers(){
  if (refreshTimer) return;   // idempotent — a rapid hide/show shouldn't double them
  refreshTimer = setInterval(() => refresh(true), 5000);
  pollTimer = setInterval(() => pollEvents(true), 450);
}
function stopTimers(){
  clearInterval(refreshTimer); clearInterval(pollTimer);
  refreshTimer = null; pollTimer = null;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden){ stopTimers(); }
  // Showing a tab is not a user action that may wake a stopped container, so
  // the refresh is timer-driven AND the timers stay stopped while we are
  // paused — restarting them here would fire background polls at a container
  // the pause deliberately stopped talking to. A 2xx from that one refresh
  // resumes them through resumeLive(), which is the only way back.
  else { if (!paused) startTimers(); refresh(true); }
});

window.addEventListener("hashchange", render);
window.__hold = (v)=>{ animating = v; };   // test hook: freeze the diagram
applyTheme(currentTheme());
watchSlots();
wireDock(); wireChrome(); wireMic(); wireCall();
refresh(); pollEvents();   // initial load: a real user action, no header
setInterval(tickLive, 1000);   // status text only, no fetch of its own
startTimers();
