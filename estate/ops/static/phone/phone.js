// estate phone: a hands-free call with Alfred, the waiting writes as case
// files, and the log, through /phone/api/ only (decisions 0009 and 0028).
// The key is pasted once and kept in this browser's localStorage; every call
// sends it in X-Alfred-Phone-Key. Nothing is fetched from outside this server.
// Top-level names start with ph or PH.
//
// The call works as the dashboard's does (static/js/call.js): the mic stays
// open, a level check on the audio hears when you start and stop, and while
// you talk a piece goes every 320 ms to the Mac's Parakeet
// (/phone/api/voice/stream), which keeps the running transcript and asks
// Smart Turn whether you have finished once you have been quiet 200 ms
// (decision 0049). The finished words run as a turn on the voice channel. He says what he is doing as each tool starts, speaks
// the reply (on Speaker the mic is not heard while he does, decision 0032;
// on Handset your voice cuts him off, decision 0047; a tap on the circle
// always stops him), and asks out loud before a write;
// a spoken yes or no settles it (/phone/api/call/verdict).

const PH_STORE = "alfred-phone-key";
const PH_LABELS = {idle: "Standing by", listening: "Listening", thinking: "Thinking", speaking: "Speaking"};
const PH_CHUNK = 4096;      // samples per level check (about 90 ms)
const PH_PRE = 6;           // chunks kept from before the voice crossed the bar, about half a second (decision 0066)
// Decision 0049: the same numbers as estate/gateway/hearing.py and call.js.
const PH_PIECE_MS = 320;    // audio sent to Parakeet at a time
const PH_ASK_MS = 200;      // quiet before Smart Turn is asked
const PH_CAP_MS = 2500;     // quiet that ends your turn whatever it says
const PH_CONFIRM_MS = 1000; // Smart Turn is asked again here, where its usual bar applies (decision 0069)
const PH_LOST_MS = 3000;    // the Mac never said "end": the whole sentence goes to /phone/api/voice
const PH_MIN_MS = 350;      // shorter than this is a cough, not a sentence
const PH_RATE = 16000;      // what Parakeet wants; the WAV is sent at this rate
const PH_PEER_SCALE = {donna: 1.38, gordon: 0.9};   // their call cores, against Alfred's 0.29 of the box
const PH_SWIPE = 96;        // how far a card moves before a swipe counts, in px

const PH = {tab: "home", face: "estate", busy: false, approvals: null, home: null, link: true, sel: null, openJob: null,
            label: "Standing by", dim: "", flash: false, poll: 0};
// Decision 0083: what the canvas keeps between frames, and the two analysers.
const PHV = {ctx: null, g: null, face: "", hk: 1, ck: 0, last: 0, raf: 0, pal: null, loud: 0, high: 0, mic: 0,
             ripple: null, bpos: [], words: 0, bands: [], blink: 0, blinkSt: {was: false, t0: -1e9}};
const PHA = {voice: null, mic: null, time: null, freq: null, onset: {hist: [], last: 0}};
const PH_REDUCE = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const PH_HOME_MS = 30000;   // how often the header's data is fetched again
const PH_FIRST_STORE = "alfred-phone-first-word";
const PHC = {on: false, ctx: null, stream: null, src: null, node: null, audio: null, clock: null,
             speech: [], pre: [], heard: 0, quiet: 0, floor: 0.004, pending: 0, muted: false,
             saying: false, say: [], queue: [], ask: null, asked: new Set(), fresh: new Set(), since: 0, started: 0,
             voiceOff: "", shown: "", steps: [], finished: false, replied: false, starting: false, cut: 0, tailUntil: 0,
             chunks: 0, live: 0, stuck: false, watch: null, voice: null, voiceEnd: null, unheard: null,
             released: false, reopening: false, handset: false, barge: null,
             gather: [], gathered: 0, utt: 0, turn: "", line: null, barged: false,
             interview: null, lastReply: ""};
const PH_WAKE = "Tap the circle to wake the microphone.";
const PH_HEAR = "Tap the circle to hear Alfred.";   // a line he could not play (decision 0030)
const PH_VOICE_OFF = "Voice is off. The reply is shown as text.";   // decision 0053: a 409 only
// Decision 0276: one slow or failed line is not the voice off; the next is asked for.
const PH_VOICE_SLOW = "That line is shown as text. The voice is tried again on the next one.";
const PH_VERDICT_HOLD_MS = 2500;   // a yes still running by now (the tool runs on the Mac): say so
const PH_HOLD_LINE = "One moment, sir.";
// Decision 0069: on Speaker the mic is closed while he speaks (0033), so say so.
// Handset: your voice should cut in, and a tap anywhere always does (Mr Nair
// found the voice cut-in did not stop either agent on his iPhone, 2026-12-10).
const PH_STALL_MS = 2000;   // a line this far past its length has stalled: the context stopped
const PH_DECODE_MS = 5000;
const PH_AHEAD = 2;          // lines made ahead of the one playing (2026-12-11)  // older Safari's decodeAudioData may never call back
const PH_WATCH_MS = 2500;   // no sound from the mic by now: iOS has suspended it
const PH_SILENT = 0.00001;  // a suspended iOS context hands over buffers of zeros
const PH_RESUME_MS = 500;   // iOS may leave resume() pending until a tap: wait this long
const PH_SPEAK_WAIT_MS = 20000;   // a line's WAV not back by now: show it as text (decision 0250)
const PH_TAIL_MS = 700;     // after his last line the mic stays ignored this long, for the echo (decision 0032)
const PH_HANDSET_TAIL_MS = 250;   // the same in Handset, whose echo canceller is on (decision 0066)
// While he speaks the mic is closed and he plays as media, not through iOS's
// voice-processing call path. False keeps the mic open, as in 0032 (decision 0033).
const PH_RELEASE_MIC = true;
const PH_MIC = {audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true}};
// Handset or Speaker, remembered on this phone (decision 0047). Speaker is the
// half-duplex call above; Handset keeps the mic open while he speaks, and your
// voice cuts him off (barge-in). Untested on a real iPhone, so Speaker is the default.
const PH_ROUTE_STORE = "alfred-phone-route";
// Barge-in, Handset only: each reply's first PH_BARGE_LEARN_MS set the echo
// level (what the mic still hears of him after echo cancellation). After that,
// the mic held above max(PH_BARGE_MIN, PH_BARGE_RATIO x echo) for PH_BARGE_MS
// in a row stops him and hands you the floor. Raise the ratio or the window if
// he cuts himself off; lower them if he will not stop for you.
const PH_BARGE_LEARN_MS = 300;
const PH_BARGE_RATIO = 3;
const PH_BARGE_MIN = 0.02;
const PH_BARGE_MS = 250;
const PHS = {card: null, x: 0, y: 0, lock: null, swallow: false, touch: false, tid: undefined};

function phKey(){ return localStorage.getItem(PH_STORE) || ""; }
function phEl(id){ return document.getElementById(id); }
function phEsc(s){
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}
function phWhen(iso){
  if (!iso) return "";
  const d = new Date(String(iso).includes("T") ? iso : String(iso).replace(" ", "T") + "Z");
  return isNaN(d) ? String(iso) : d.toLocaleString([], {dateStyle: "short", timeStyle: "short"});
}
function phToolName(tool){ return String(tool || "a change").replace(/_/g, " "); }

function phLock(note){
  if (PHC.on) phCallEnd();
  phEl("ph-app").hidden = true;
  phEl("ph-lock").hidden = false;
  phEl("ph-lock-note").textContent = note || "";
}

async function phApi(path, body){
  const opts = {headers: {"X-Alfred-Phone-Key": phKey()}, cache: "no-store"};
  if (body !== undefined){
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 401){
    phLock("That key was refused: it is wrong, or it has been revoked.");
    throw new Error("refused");
  }
  return res;
}

// One turn, its events handed to onEvent as they stream in.
// `stopped`, when given, is asked before each chunk: once it says yes the
// stream is cancelled and nothing more of it is read (a tap on a call).
async function phStream(body, onEvent, stopped){
  const res = await phApi("/phone/api/chat", body);
  if (!res.ok || !res.body){ onEvent({kind: "done", error: `The Mac answered ${res.status}.`}); return; }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;){
    if (stopped && stopped()){ reader.cancel().catch(() => {}); break; }
    const {value, done} = await reader.read();
    if (done || (stopped && stopped())){ if (!done) reader.cancel().catch(() => {}); break; }
    buf += dec.decode(value, {stream: true});
    let cut;
    while ((cut = buf.indexOf("\n\n")) >= 0){
      const line = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
    }
  }
}

// ---- the core's state ---------------------------------------------------------
// The core itself is drawn on the canvas (core.js, decision 0083). This keeps
// its state for screen readers and writes it on the measured line.

function phCoreState(){
  const s = !PHC.on ? "idle" : PHC.saying ? "speaking" : ((PH.busy && !PHC.replied) || PHC.pending) ? "thinking" : "listening";
  const core = phEl("ph-core");
  core.dataset.state = s;
  const label = PHC.on && PHC.muted && s === "listening" ? "Muted"
    : s === "listening" && PHC.heard > 0 ? "Hearing you"
    // Decision 0066: until the mic is back he is not heard, so it never says Listening
    : s === "listening" && (PHC.released || PHC.reopening || Date.now() < PHC.tailUntil) ? "One moment"
    : PH_LABELS[s];
  core.setAttribute("aria-label", `${PH.face === "fox" ? "Fox" : "Alfred"}, ${label.toLowerCase()}`);
  PH.label = label;
  phDimLine();   // the measured line carries the state
  phEl("ph-stop").hidden = !(PHC.on && (PHC.saying || PHC.say.length));   // a button to stop him, while he speaks
  phHintNow();   // the Speaker hint follows whether he is speaking
}

// The measured line under the core. Home: the agent's own summary. On a call:
// the state, and how long the call has run.
function phDimLine(){
  const el = phEl("ph-dim");
  if (!PHC.on){ el.textContent = PH.dim || ""; return; }
  const s = Math.floor((Date.now() - PHC.started) / 1000);
  el.textContent = `${PH.label} · ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// ---- the call ------------------------------------------------------------------

// The transcript, one span per word. `dimmed` leaves the words unlit until the
// line plays, when phLightWords lights them one by one.
function phCaption(text, dimmed){
  clearTimeout(PHV.words);
  phEl("ph-caption").innerHTML = String(text || "").split(/\s+/).filter(Boolean)
    .map(w => `<span${dimmed && !PH_REDUCE ? "" : ' class="ph-on"'}>${phEsc(w)} </span>`).join("");
}

// Light the transcript word by word over the line's `seconds`, and send a
// ripple across the orb as each word starts. The voice gives no word timings,
// so the starts are spread by word length (phWordTimes). With no length to go
// on, or under reduced motion, the whole line is lit at once.
function phLightWords(seconds){
  clearTimeout(PHV.words);
  const spans = [...phEl("ph-caption").children];
  if (PH_REDUCE || !(seconds > 0)){ spans.forEach(s => s.classList.add("ph-on")); return; }
  const words = spans.map(s => s.textContent.trim()), at = phWordTimes(words, seconds), t0 = performance.now();
  let i = 0;
  const step = () => {
    const now = (performance.now() - t0) / 1000;
    while (i < spans.length && at[i] <= now){
      spans[i].classList.add("ph-on");
      PHV.ripple = {t0: performance.now(), st: phWordStress(words[i])};
      i++;
    }
    if (i < spans.length) PHV.words = setTimeout(step, Math.max(16, (at[i] - now) * 1000));
  };
  spans.forEach(s => s.classList.remove("ph-on"));
  step();
}

// Decision 0083: two analysers on the call's own context. His voice feeds
// PHA.voice as it plays and the mic feeds PHA.mic; the core is drawn from
// their levels (phListen). Safari may not run an analyser that nothing pulls,
// so both drain into a silent gain that reaches the destination. If any of
// this fails the call goes on and the core only breathes.
function phTaps(ctx){
  PHA.voice = PHA.mic = null;
  PHA.onset = {hist: [], last: 0};
  try {
    const sink = ctx.createGain();
    sink.gain.value = 0;
    sink.connect(ctx.destination);
    for (const name of ["voice", "mic"]){
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      an.smoothingTimeConstant = 0;
      an.connect(sink);
      PHA[name] = an;
    }
    PHA.time = new Uint8Array(512);
    PHA.freq = new Uint8Array(256);
  } catch (e){ PHA.voice = PHA.mic = null; }
  phTapMic();
}

// Why a call could not start, said on home, where the owner still is: the
// transcript is on the call screen, which never opened.
function phCallNote(text){
  const el = phEl("ph-note");
  el.textContent = text || "";
  el.hidden = !text;
}

// The mic's source is made again each time the mic reopens (decision 0033).
function phTapMic(){
  try { if (PHA.mic && PHC.src) PHC.src.connect(PHA.mic); } catch (e){ /* the ring stays still */ }
}

// Decision 0083: how long he took to start answering, measured on this phone:
// from sending a typed turn to its first text, or from a spoken turn going to
// the Mac to his first sound. Kept on the phone; the header shows the latest.
function phFirstWord(since){
  const t0 = since || PHC.t0;
  if (!t0) return;
  PHC.t0 = 0;
  try { localStorage.setItem(PH_FIRST_STORE, String(Math.round(performance.now() - t0))); } catch (e){ /* private mode */ }
  phHeaderDraw();
}
// The hint line under the caption: wake the mic, or hear a line again. The
// caption itself keeps what he said.
function phHintNow(){
  const el = phEl("ph-tap"), text = !PHC.on ? "" : PHC.stuck ? PH_WAKE : PHC.unheard ? PH_HEAR
    : PHC.voiceOff === "off" ? PH_VOICE_OFF : PHC.voiceOff ? PH_VOICE_SLOW : "";
  // No hint about stopping him while he speaks: Mr Nair does not want it (2026-12-11).
  el.textContent = text;
  el.hidden = !text;
}
function phHeard(text){
  const el = phEl("ph-heard");
  el.textContent = text ? `You: ${text}` : "";
  el.hidden = !text;
}

// A 16-bit mono WAV at PH_RATE, averaged down from the mic's own rate.
function phWav(chunks, rate){
  const n = chunks.reduce((s, c) => s + c.length, 0), all = new Float32Array(n);
  let at = 0;
  for (const c of chunks){ all.set(c, at); at += c.length; }
  const step = Math.max(1, rate / PH_RATE), len = Math.floor(n / step);
  const view = new DataView(new ArrayBuffer(44 + len * 2));
  const word = (p, s) => { for (let i = 0; i < s.length; i++) view.setUint8(p + i, s.charCodeAt(i)); };
  word(0, "RIFF"); view.setUint32(4, 36 + len * 2, true); word(8, "WAVE"); word(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, Math.round(rate / step), true); view.setUint32(28, Math.round(rate / step) * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); word(36, "data"); view.setUint32(40, len * 2, true);
  for (let i = 0; i < len; i++){
    const a = Math.floor(i * step), b = Math.max(a + 1, Math.min(n, Math.floor((i + 1) * step)));
    let sum = 0;
    for (let j = a; j < b; j++) sum += all[j];
    const v = Math.max(-1, Math.min(1, sum / (b - a)));
    view.setInt16(44 + i * 2, v < 0 ? v * 32768 : v * 32767, true);
  }
  return new Blob([view], {type: "audio/wav"});
}

function phB64(blob){
  return new Promise((ok, no) => {
    const fr = new FileReader();
    fr.onload = () => ok(String(fr.result).split(",")[1] || "");
    fr.onerror = no;
    fr.readAsDataURL(blob);
  });
}

// Decision 0074: the call screen's picker. `agent` is the page's face:
// "alfred", "fox", "donna" or "gordon"; every turn and every spoken line of the
// call names that agent (phCallVoice), and "put me through to Fox" changes it
// mid-call (phTransfer). Donna and Gordon are called from their own pages.
async function phCallStart(agent){
  if (PHC.on || PHC.starting) return;   // a second tap while the mic prompt is up
  PHC.agent = PH_FACES[agent] ? agent : "alfred";
  phWho();
  phCallNote("");
  PHC.starting = true;
  try { await phCallOpen(); } finally { PHC.starting = false; }
}

async function phCallOpen(){
  const md = navigator.mediaDevices;
  if (!md || !md.getUserMedia){
    phCallNote("A call needs the microphone, and the phone allows it only over HTTPS.");
    return;
  }
  // With the mic open iOS sends sound to the quiet earpiece unless the
  // session says it plays and records (Safari 16.4 and later, decision 0030).
  if (navigator.audioSession){
    try { navigator.audioSession.type = "play-and-record"; } catch (e){ /* older Safari */ }
  }
  // iOS plays sound only after a tap. This is that tap: start the player now,
  // before anything is awaited.
  PHC.audio = PHC.audio || new Audio();
  PHC.audio.setAttribute("playsinline", "");
  const hush = URL.createObjectURL(phWav([new Float32Array(160)], PH_RATE));
  PHC.audio.src = hush;
  PHC.audio.play().catch(() => {}).finally(() => URL.revokeObjectURL(hush));
  let stream;
  try {
    // Echo cancellation keeps most of his voice from the speaker out of the
    // mic; not all of it, so the call is also half-duplex (decision 0032).
    stream = await md.getUserMedia(PH_MIC);
  } catch (e){
    phCallNote("The microphone was blocked. Allow it for this page, then call again.");
    return;
  }
  // The audio context comes only now. On iOS, opening the mic switches the
  // audio session, which suspends a context made before it, and then no
  // sound ever reaches onaudioprocess (decision 0029).
  const Ctx = window.AudioContext || window.webkitAudioContext;
  let ctx;
  try { ctx = new Ctx(); } catch (e){
    stream.getTracks().forEach(t => t.stop());
    phCallNote("This browser could not open its audio. Try typing instead.");
    return;
  }
  try { await ctx.resume(); } catch (e){ /* the watchdog asks for a tap */ }
  Object.assign(PHC, {ctx, stream, on: true, muted: false, speech: [], pre: [], heard: 0, quiet: 0,
                      pending: 0, say: [], queue: [], ask: null, steps: [], finished: false, started: Date.now(),
                      chunks: 0, live: 0, stuck: false, unheard: null, voiceOff: "", shown: "",
                      released: false, reopening: false, handset: phRoute() === "handset", barge: null,
                      gather: [], gathered: 0, barged: false, turn: "ph-" + Date.now(), line: Promise.resolve()});
  ctx.onstatechange = phCtxState;
  PHC.src = ctx.createMediaStreamSource(stream);
  PHC.node = ctx.createScriptProcessor(PH_CHUNK, 1, 1);
  PHC.node.onaudioprocess = e => phChunk(new Float32Array(e.inputBuffer.getChannelData(0)));
  PHC.src.connect(PHC.node);
  PHC.node.connect(ctx.destination);
  phTaps(ctx);
  phWatch();
  phCallView(true);
  PHC.clock = setInterval(phClock, 1000);
  phClock();
  phHeard("");
  phSpeak(await phGreeting());
  PHC.since = await phLatestApproval();
}

// The name the Mac knows the agent on the call by: Donna is "oracle".
function phCallVoice(){
  // peers.js may not be loaded (the evals run phone.js alone): then no page is a peer's
  return typeof phPeerIs === "function" && phPeerIs(PHC.agent) ? phPeerAgent(PHC.agent) : PHC.agent;
}

// Said when the Mac's greeting is slow or fails, in each agent's own manner.
const PH_HELLO = {alfred: "At your service, sir.", fox: "Fox here, Mr Nair.", donna: "Donna here, Vinny.",
                  gordon: "Gordon. Go ahead, Vinay."};

// His opening line, picked on the Mac for the phone's own hour and never
// the one heard last call. A slow or failed fetch gets a plain line.
const PH_GREETING_MS = 1500;
async function phGreeting(){
  const last = localStorage.getItem("alfred-phone-greeting") || "";
  let line = "";
  try {
    const res = await Promise.race([phApi("/phone/api/call/greeting", {hour: new Date().getHours(), last, agent: phCallVoice()}),
      new Promise((_, no) => setTimeout(() => no(new Error("timeout")), PH_GREETING_MS))]);
    line = (await res.json()).line || "";
  } catch (e){ /* the plain line below */ }
  line = line || PH_HELLO[PHC.agent] || PH_HELLO.alfred;
  try { localStorage.setItem("alfred-phone-greeting", line); } catch (e){ /* private mode */ }
  return line;
}

// The context stopped running mid-call (a phone call, Siri, the screen
// locking): try to resume it, and if the phone refuses, ask for a tap.
function phCtxState(){
  const ctx = PHC.ctx;
  if (!PHC.on || !ctx || ctx.state === "closed") return;
  if (ctx.state === "running"){ if (PHC.stuck) phWatch(); return; }   // back: check it hears again
  ctx.resume().catch(() => {});
  // Not awaited: an interrupted iOS context can leave resume() pending for ever.
  setTimeout(() => { if (PHC.on && PHC.ctx === ctx && ctx.state !== "running") phWake(); }, PH_RESUME_MS);
}

function phWake(){
  if (!PHC.on) return;
  PHC.stuck = true;
  phHintNow();
}

// A tap on the core is a fresh gesture, which iOS lets restart the audio:
// resume the context now, inside the tap, then play the line he missed.
function phResume(){
  // A tap while he speaks stops him and hands you the floor (decision 0032).
  if (PHC.on && !PHC.stuck && !PHC.unheard && (PHC.saying || PHC.say.length)) return phInterrupt();
  if (!PHC.on || !PHC.ctx || (!PHC.stuck && !PHC.unheard)) return;
  const ctx = PHC.ctx, line = PHC.unheard;
  if (PHC.released && PHC.stuck && !PHC.saying && !PHC.say.length){
    // The mic did not come back after his reply: reopen it inside this tap (decision 0033).
    ctx.resume().catch(() => {});
    phReopen();
  } else ctx.resume().then(() => {
    if (!PHC.on || PHC.ctx !== ctx || ctx.state !== "running" || !PHC.stuck) return;
    PHC.stuck = false;
    phHintNow();
    phWatch();
  }).catch(phWake);
  if (line){
    PHC.unheard = null;
    phHintNow();
    phSpeak(line.text, line.wav);   // the kept WAV: no second trip to the Mac
  }
}

// No chunk, or only silent ones, a while after the call opens: the mic is
// not reaching us, so say so rather than sit on "Listening" for ever.
function phWatch(){
  clearTimeout(PHC.watch);
  PHC.chunks = 0; PHC.live = 0;
  PHC.watch = setTimeout(() => {
    if (PHC.on && !PHC.muted && !PHC.released && (!PHC.chunks || !PHC.live)) phWake();
  }, PH_WATCH_MS);
}

// He takes the floor: close the mic so iOS plays him as media, not through
// its voice-processing call path, which it keeps while the mic is captured,
// whatever the session type says. The context and the node stay (decision 0033).
function phRelease(){
  // Handset: the mic stays open, so play-and-record and its echo cancellation stay (decision 0047).
  if (!PH_RELEASE_MIC || PHC.handset || !PHC.on || PHC.released || !PHC.stream) return;
  PHC.released = true;
  clearTimeout(PHC.watch);
  try { if (PHC.src) PHC.src.disconnect(); } catch (e){ /* already gone */ }
  PHC.stream.getAudioTracks().forEach(t => t.stop());
  PHC.src = null;
  if (navigator.audioSession){
    try { navigator.audioSession.type = "playback"; } catch (e){ /* older Safari */ }
  }
}

// The floor is yours again: play-and-record first, then the mic, on the same
// context and node. A failure keeps the call and asks for a tap.
async function phReopen(){
  if (!PHC.on || !PHC.released || PHC.reopening) return;
  const ctx = PHC.ctx;
  PHC.reopening = true;
  if (navigator.audioSession){
    try { navigator.audioSession.type = "play-and-record"; } catch (_){ /* older Safari */ }
  }
  let stream, src;
  try {
    stream = await navigator.mediaDevices.getUserMedia(PH_MIC);
    if (!PHC.on || PHC.ctx !== ctx) throw new Error("call ended");
    src = ctx.createMediaStreamSource(stream);
    src.connect(PHC.node);
  } catch (e){
    if (stream) stream.getTracks().forEach(t => t.stop());
    if (PHC.ctx === ctx) PHC.reopening = false;
    if (PHC.on && PHC.ctx === ctx) phWake();
    // the mic is still closed: stay media, except in Handset, which stays play-and-record (decision 0047)
    if (PHC.on && PHC.ctx === ctx && !PHC.handset && navigator.audioSession){
      try { navigator.audioSession.type = "playback"; } catch (_){ /* older Safari */ }
    }
    return;
  }
  Object.assign(PHC, {stream, src, released: false, reopening: false, stuck: false});
  phTapMic();
  PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = [];
  PHC.gather = []; PHC.gathered = 0; PHC.utt++; PHC.barged = false;
  ctx.resume().catch(() => {});   // the mic opening may have suspended it; phCtxState follows up
  phHintNow();
  phCoreState();                  // the mic is live: now it says Listening
  phWatch();
  if (PHC.saying) phRelease();    // a reply began while the mic was reopening
}

// After a reply: the mic comes back once the echo tail is over, or at once
// after a tapped stop, unless another reply has taken the floor by then.
function phFloorBack(tail){
  if (!PHC.released) return;
  if (!tail) return phReopen();
  setTimeout(() => { if (PHC.on && !PHC.saying && !PHC.say.length) phReopen(); }, PH_TAIL_MS);
}

function phCallEnd(){
  PHC.on = false;
  clearTimeout(PHC.watch);
  PHC.stuck = false;
  PHC.unheard = null;
  phStopVoice();   // before the context closes, so the line in flight ends
  if (PHC.ctx) PHC.ctx.onstatechange = null;
  try { if (PHC.node) PHC.node.disconnect(); if (PHC.src) PHC.src.disconnect(); } catch (e){ /* already gone */ }
  // The mic may already be released (decision 0033): stopping a stopped track is harmless.
  try { if (PHC.stream) PHC.stream.getTracks().forEach(t => t.stop()); } catch (e){ /* already stopped */ }
  if (PHC.ctx) PHC.ctx.close().catch(() => {});
  if (navigator.audioSession){
    try { navigator.audioSession.type = "auto"; } catch (e){ /* older Safari */ }
  }
  Object.assign(PHC, {node: null, src: null, stream: null, ctx: null, say: [], queue: [], ask: null, interview: null, tailUntil: 0,
                      released: false, reopening: false, gather: [], gathered: 0, utt: PHC.utt + 1, barged: false,
                      agent: PH.face});   // the page stays on whoever the call was with
  PHA.voice = PHA.mic = null;
  phWho();
  clearInterval(PHC.clock);
  phCallView(false);
  phCaption("");
  phHintNow();
  phHeard("");
  phWaiting();
}

// Speaker or Handset, as last chosen on this phone. Anything else is Speaker.
function phRoute(){
  try { return localStorage.getItem(PH_ROUTE_STORE) === "handset" ? "handset" : "speaker"; }
  catch (e){ return "speaker"; }
}

function phRouteView(){
  const route = phRoute();
  document.querySelectorAll("[data-route]").forEach(b =>
    b.setAttribute("aria-pressed", String(b.dataset.route === route)));
}

// The toggle, a tap: kept on the phone, and applied to a call in progress.
// To Handset, a mic closed for his reply reopens inside this tap; to
// Speaker, it closes if he is speaking (decision 0047).
function phSetRoute(route){
  route = route === "handset" ? "handset" : "speaker";
  try { localStorage.setItem(PH_ROUTE_STORE, route); } catch (e){ /* private mode: this call only */ }
  PHC.handset = route === "handset";
  phRouteView();
  if (!PHC.on) return;
  // A fresh slate: no echo learned under the other mode, no half a sentence.
  PHC.barge = null; PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = [];
  PHC.gather = []; PHC.gathered = 0; PHC.utt++; PHC.barged = false;
  if (PHC.handset && PHC.released) phReopen();
  else if (!PHC.handset && (PHC.saying || PHC.say.length)) phRelease();
}

function phCallView(on){
  phState(on ? "call" : "home");
  phEl("ph-mute").setAttribute("aria-pressed", "false");
  phRouteView();
  phRail();
  phAskCard();
  phCoreState();
}

// Once a second on a call: the measured line's clock.
function phClock(){ phDimLine(); }

// Mute silences only you: phChunk drops the mic's chunks. The stream, the
// context and his voice are left alone, so iOS keeps its play-and-record
// session and he goes on talking (decision 0032).
function phMute(){
  PHC.muted = !PHC.muted;
  PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = [];
  PHC.gather = []; PHC.gathered = 0; PHC.utt++; PHC.barged = false;
  phEl("ph-mute").setAttribute("aria-pressed", String(PHC.muted));
  if (PHC.on && !PHC.muted) phWatch();   // the watchdog skipped the muted time
  phCoreState();
}

// Half-duplex (decision 0032): while he speaks, has lines waiting, or his
// last line ended under PH_TAIL_MS ago, the floor is his and the mic is not
// heard. The loudspeaker's echo of his own voice once cut him off mid-reply.
function phHoldsFloor(){
  return PHC.saying || PHC.say.length > 0 || Date.now() < PHC.tailUntil;
}

// A tap on the circle while he speaks: stop him and listen at once.
// A tap or the Stop button: his voice stops, and so does the turn behind it.
// Its stream is dropped and the floor is free at once, so what Mr Nair says
// or types next goes straight in, not into a queue (Mr Nair, 2026-12-10).
function phInterrupt(){
  PHC.say = []; PHC.cut++; PHC.tailUntil = 0;
  phStopVoice();
  if (PH.busy && PHC.turn){ PHC.turn = 0; PH.busy = false; PHC.finished = true; PHC.queue = []; phRail(); }
  if (PHC.released) phReopen();   // inside the tap, so iOS lets the mic open (decision 0033)
  phCoreState();
}

// One chunk of mic audio: is someone talking? The floor follows the room's
// quiet level. Muted, or while he holds the floor, the chunk only counts
// towards the mic's health, and listening resumes from a clean slate.
function phChunk(chunk){
  if (!PHC.on || PHC.muted) return;
  let sum = 0;
  for (let i = 0; i < chunk.length; i++) sum += chunk[i] * chunk[i];
  const rms = Math.sqrt(sum / chunk.length), ms = 1000 * chunk.length / PHC.ctx.sampleRate;
  PHC.chunks++;
  if (rms > PH_SILENT){
    PHC.live++;
    if (PHC.stuck){ PHC.stuck = false; phHintNow(); }   // sound again: the mic woke
  }
  // Handset: once you have cut in, the rest of your sentence is heard even
  // while his last line is still winding down (decision 0047).
  // Only a barge-in passes: half a sentence from before he took the floor is
  // dropped, so his echo never continues it to Parakeet (decision 0049).
  if (phHoldsFloor() && !(PHC.handset && PHC.barged)){
    if (PHC.handset) return phBargeChunk(chunk, rms, ms);
    PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = [];
    if (PHC.gathered || PHC.gather.length){ PHC.gather = []; PHC.gathered = 0; PHC.utt++; }
    return;
  }
  const bar = Math.max(0.012, PHC.floor * 3);
  if (!PHC.heard){
    if (rms < bar) PHC.floor = 0.95 * PHC.floor + 0.05 * rms;
    PHC.pre.push(chunk);
    if (PHC.pre.length > PH_PRE) PHC.pre.shift();     // keep the first syllable
    if (rms > bar){
      PHC.heard = ms; PHC.quiet = 0; PHC.speech = PHC.pre.slice(); PHC.pre = [];
      // the first syllable goes to Parakeet too, in the first piece
      PHC.gather = PHC.speech.slice(); PHC.gathered = PHC.speech.length * ms;
      phCoreState();                                   // "Hearing you"
    }
    return;
  }
  PHC.speech.push(chunk); PHC.gather.push(chunk);
  PHC.heard += ms; PHC.gathered += ms;
  const before = PHC.quiet;
  PHC.quiet = rms < bar * 0.6 ? PHC.quiet + ms : 0;
  if (phSendNow(PHC.gathered, before, PHC.quiet)) phPiece(PHC.quiet);
  if (PHC.quiet >= PH_LOST_MS){                        // the Mac never said "end"
    const took = PHC.heard - PHC.quiet, audio = PHC.speech;
    phTurnOver();
    if (took >= PH_MIN_MS) phUtterance(audio);
  }
}

// Mirrors hearing.send_now: every PH_PIECE_MS of audio, and at once when
// the quiet first reaches PH_ASK_MS, PH_CONFIRM_MS or PH_CAP_MS (decisions 0049, 0069).
function phSendNow(gathered, before, now){
  return gathered >= PH_PIECE_MS || [PH_ASK_MS, PH_CONFIRM_MS, PH_CAP_MS].some(m => before < m && m <= now);
}

// Decision 0069: what you were saying when he took the floor is kept, never
// dropped. It was recorded before he spoke, so it holds none of his echo; it
// is transcribed whole and becomes your next turn, queued behind his reply.
// A barge-in is still being heard, and a cough is not a sentence.
function phKeepUnfinished(){
  // shown as text only, the mic stays open and nothing is dropped anyway (decision 0053)
  if (!PHC.heard || PHC.barged || PHC.voiceOff === "off" || PHC.heard - PHC.quiet < PH_MIN_MS) return false;
  const audio = PHC.speech;
  phTurnOver();
  phUtterance(audio);
  return true;
}

// The listening state, cleared for the next thing you say, as a new
// utterance. If you were already talking again when the end came back, what
// you said since the last piece starts the next one instead of being dropped.
function phTurnOver(resumed){
  PHC.utt++; PHC.barged = false;
  if (resumed && PHC.gather.length){
    PHC.speech = PHC.gather.slice(); PHC.heard = PHC.gathered; PHC.quiet = 0;
    return;
  }
  PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.gather = []; PHC.gathered = 0;
  phCoreState();
}

// One piece to Parakeet, in order behind the last. The Mac answers with the
// words so far and "listen", "hold" or "end"; on "end" they are your turn.
// An answer for an utterance that is already over (a barge-in, a reset) is ignored.
function phPiece(quiet){
  const chunks = PHC.gather, rate = PHC.ctx ? PHC.ctx.sampleRate : PH_RATE, utt = PHC.utt;
  const busy = !!PH.busy, took = PHC.heard - quiet, call = PHC.turn + "-" + utt;
  PHC.gather = []; PHC.gathered = 0;
  PHC.line = PHC.line.then(async () => {
    if (utt !== PHC.utt || !PHC.on) return;            // that utterance is already over
    let r;
    try {
      const audio = await phB64(phWav(chunks, rate));
      r = await (await phApi("/phone/api/voice/stream", {call, audio, silence_ms: quiet, busy})).json();
    } catch (e){ return; }                             // PH_LOST_MS still ends the turn
    if (utt !== PHC.utt || !PHC.on || !r) return;
    if (r.off){ phCaption(r.error); phTurnOver(); return; }
    if (r.decision !== "end") return;
    phTurnOver(PHC.heard > 0 && PHC.quiet === 0);
    const text = String(r.text || "").trim();
    if (text && took >= PH_MIN_MS) phHeardText(text);
  });
}

// Barge-in, as a pure function of the levels (decision 0047). `st` is
// {t, echo, over}: ms into the reply, the echo level, and ms above the bar in
// a row. Returns the next state and whether you have cut in. The echo level is
// the loudest chunk while learning, then only rises, so a pause between his
// sentences never lowers the bar under his own voice.
function phBargeFresh(floor){ return {t: 0, echo: floor || 0, over: 0, barge: false}; }
function phBargeStep(st, rms, ms){
  const t = st.t + ms;
  if (t <= PH_BARGE_LEARN_MS) return {t, echo: Math.max(st.echo, rms), over: 0, barge: false};
  const bar = Math.max(PH_BARGE_MIN, st.echo * PH_BARGE_RATIO);
  if (rms > bar){
    const over = st.over + ms;
    return {t, echo: st.echo, over, barge: over >= PH_BARGE_MS};
  }
  return {t, echo: Math.max(st.echo, 0.9 * st.echo + 0.1 * rms), over: 0, barge: false};
}

// One chunk heard while he holds the floor, in Handset. The last few chunks
// are kept, so the words that cut him off start your sentence.
// Until a line is actually playing there is no echo to learn (the WAV may
// still be on its way from the Mac), so no barge-in either.
// Only the chunks over the bar in a row are kept: one at or under it is his
// echo, and his echo never reaches Parakeet (decision 0049).
function phBargeChunk(chunk, rms, ms){
  if (PHC.heard || PHC.gathered){                      // he took the floor mid-sentence: drop it, as Speaker does
    PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.gather = []; PHC.gathered = 0; PHC.utt++;
  }
  PHC.pre.push(chunk);
  if (PHC.pre.length > 4) PHC.pre.shift();
  if (!PHC.barge) return;
  const st = phBargeStep(PHC.barge, rms, ms);
  PHC.barge = st;
  if (!st.over) PHC.pre = [];
  if (!st.barge) return;
  const speech = PHC.pre;
  phInterrupt();   // stops his playback at once, as a tap does
  PHC.barge = null;
  PHC.speech = speech; PHC.pre = []; PHC.heard = st.over; PHC.quiet = 0;
  // a new utterance, with a Hearing of its own on the Mac
  PHC.utt++; PHC.gather = speech.slice(); PHC.gathered = st.over; PHC.barged = true;
  phCoreState();
}

// A line starts playing now: its first PH_BARGE_LEARN_MS learn the echo afresh.
function phBargeLine(){ PHC.barge = phBargeFresh(PHC.floor); PHC.pre = []; }

// The fallback when the stream never answered: the whole sentence, transcribed at once.
async function phUtterance(chunks){
  const rate = PHC.ctx ? PHC.ctx.sampleRate : PH_RATE;
  PHC.pending++;
  phCoreState();
  let text = "";
  try {
    const r = await (await phApi("/phone/api/voice", {audio: await phB64(phWav(chunks, rate))})).json();
    text = String(r.text || "").trim();
    if (!text && r.error) phCaption(r.error);
  } catch (e){
    if (e.message !== "refused") phCaption(`Could not reach the Mac: ${e.message}`);
  } finally {
    PHC.pending--;
    phCoreState();
  }
  await phHeardText(text);
}

// What you said, finished: a yes or no to a waiting write, a request queued
// while he works, or a new turn.
async function phHeardText(text){
  if (!text || !PHC.on) return;
  phHeard(text);
  // A waiting write was just asked about: a plain yes or no settles it.
  if (PHC.ask){
    let v = null;
    // a batch ask sends only the ids still waiting: some may be settled on the Files sheet by now
    const ids = PHC.ask.ids ? phHeldIds(await phLoadApprovals(), 0).filter(id => PHC.ask.ids.includes(id)) : undefined;
    // Decision 0276: the yes runs the tool on the Mac, which may be slow; the
    // call says so rather than sit silent, and speech never waits on it.
    const hold = setTimeout(() => { if (PHC.on) phSpeak(PH_HOLD_LINE); }, PH_VERDICT_HOLD_MS);
    try { v = await (await phApi("/phone/api/call/verdict", {id: PHC.ask.id, ids, text})).json(); } catch (e){ /* left for Alfred */ }
    clearTimeout(hold);
    // not a plain yes or no to a batch: the answers stay on the Files sheet, and the call goes on
    if (PHC.ask && PHC.ask.ids && !(v && v.verb)){ PHC.ask = null; phAskCard(); }
    if (v && v.verb){
      PHC.ask = null;
      phAskCard();
      if (v.line) phSpeak(v.line);
      phLoadApprovals();
      await phAfterTurn();
      return;
    }
  }
  // Decision 0069: "stop" ends an interview at once, with no model turn, and
  // its held answers are asked for in one go.
  if (PHC.interview && phStopsInterview(text)){ await phEndInterview(true); return; }
  if (!PHC.interview && phStartsInterview(text)){ PHC.lastReply = ""; PHC.interview = {since: await phLatestApproval()}; }
  // Said while a turn runs: kept, shown, and sent with anything else added, as
  // one message when the turn ends. No spoken "Noted" each time (Mr Nair, 2026-12-10).
  if (PH.busy){ PHC.queue.push(text); phHeard(PHC.queue.join(" ")); return; }
  phCallSend(text);
}

// Decision 0069: the first interview on a call. While it runs, the writes it
// queues are not asked for one by one; at its end there is one ask for all.
function phStartsInterview(text){
  const t = String(text || "").toLowerCase();
  return /\b(start|begin|continue|resume)\b.*\b(first|onboarding|intake)\s+interview\b/.test(t)
    || /\b(start|begin|continue|resume)\s+(the|my)\s+interview\b/.test(t);
}

function phStopsInterview(text){
  const t = String(text || "").toLowerCase().replace(/’/g, "'").replace(/[^a-z' ]/g, " ")
    .replace(/\s+/g, " ").trim()
    .replace(/^(?:(?:alfred|ok|okay|right|um|uh|well|so)\s+)+/, "").replace(/(?:\s+(?:please|alfred|thanks|now))+$/, "");
  return /\bend the interview\b/.test(t)
    || /^(stop|stop it|stop there|stop the interview|stop here|enough|that's enough|that is enough|that's done|that is done|thats done|end it)$/.test(t);
}

// Alfred's own last line closes a finished interview (skills/first-interview).
function phInterviewOver(reply){
  return /\bthat's the interview done\b/i.test(String(reply || "").replace(/’/g, "'"));
}

// The one ask, short: how many answers wait for his single yes.
function phInterviewAsk(n, stopped){
  const head = stopped ? "Interview stopped. " : "";
  if (!n) return head + "Nothing is waiting for your yes.";
  return head + (n === 1 ? "One answer is waiting for your yes. Shall I keep it?"
    : `${n} answers are waiting for your one yes. Shall I keep them all?`);
}

// Only memory writes ride the one yes (approvals.MEMORY_TOOLS): a draft
// message, a calendar write or a move to the Bin is always asked on its own.
const PH_MEMORY_TOOLS = ["save_note", "manage_memory", "update_soul"];

function phIsMemory(r){
  return PH_MEMORY_TOOLS.includes(r && r.tool);
}

function phHeldIds(d, since){
  return ((d && d.requests) || []).filter(r => r.status === "pending" && r.id > since && phIsMemory(r))
    .map(r => r.id).sort((a, b) => a - b);
}

async function phEndInterview(stopped){
  const since = PHC.interview ? PHC.interview.since : PHC.since;
  PHC.interview = null; PHC.lastReply = "";
  if (stopped && PH.busy) phInterrupt();   // the question he was about to ask is not spoken
  const ids = phHeldIds(await phLoadApprovals(), since);
  ids.forEach(id => PHC.asked.add(id));
  if (ids.length){ PHC.ask = {id: ids[0], ids, status: "pending"}; phAskCard(); }
  phSpeak(phInterviewAsk(ids.length, stopped));
}

// Decision 0069: the lines the Mac appends under a reply that queued a write
// (approvals.waiting_note) are for the eye. The call asks for the yes itself,
// once, so they are never spoken.
function phBeforeNote(text){
  const s = String(text ?? ""), at = s.search(/(?:^|\n)[ \t]*(?:Waiting for your approval:|Drafted for you to send yourself:)/);
  return at < 0 ? s : s.slice(0, at);
}

async function phCallSend(text){
  PH.busy = true;
  const turn = PHC.turn = (PHC.turnSeq = (PHC.turnSeq || 0) + 1);
  const dropped = () => PHC.turn !== turn;   // a tap gave up this turn
  PHC.told = new Set();   // each tool's line is said once a turn
  PHC.t0 = performance.now();   // for the header's first-word time (decision 0083)
  PHC.steps = []; PHC.finished = false; PHC.replied = false; PHC.lastReply = ""; PHC.turnEnd = 0;
  phRail();
  phCoreState();
  // Decision 0046: `said` is streamed text not yet spoken. Each finished
  // sentence is spoken as soon as it streams; `told` says some was, and a
  // tap (PHC.cut moves) stops the rest of this turn being spoken.
  // `hushed`: the approval note has begun, and nothing after it is spoken (0069).
  let said = "", reply = "", told = false, stepTold = false, hushed = false;
  const cut0 = PHC.cut;
  const tell = whole => {
    if (hushed) return;
    const piece = phBeforeNote(whole);
    if (piece !== whole) hushed = true;
    if (!piece.trim()) return;
    told = true; stepTold = true;
    if (PHC.on && PHC.cut === cut0) phSpeakReply(piece);
  };
  try {
    await phStream({message: text, channel: "voice", agent: phCallVoice()}, ev => {
      if (dropped()) return;
      if (ev.kind === "done" && ev.transfer){ phTransfer(ev); hushed = true; return; }
      if (ev.kind === "text" && typeof ev.delta === "string"){
        const cut = phSpeechCut(said + ev.delta);
        said = cut.rest;
        tell(cut.ready);
      } else if (ev.kind === "llm" && ev.stop_reason === "end_turn" && ev.iteration != null){
        // The loop's last call has answered: speak the rest now, not after
        // memory consolidation (a minute, decision 0031). The stream stays open.
        const rest = said;
        said = "";
        PHC.turnEnd = PHC.turnEnd || Date.now();
        if ((!rest.trim() && !told) || PHC.replied || !PHC.on) return;
        PHC.replied = true;
        PHC.finished = true;
        tell(rest);
        phRail();
        phCoreState();
      } else if (ev.kind === "step" && ev.tool){
        PHC.steps.push(ev.tool);
        phRail();
        // His own words before a tool are his plan; else the tool's line.
        const plan = said;
        said = "";
        tell(plan);
        const spoke = stepTold;
        stepTold = false;
        if (!PHC.on || spoke || PHC.told.has(ev.tool)) return;
        PHC.told.add(ev.tool);
        phApi("/phone/api/call/narrate", {tool: ev.tool}).then(r => r.json())
          .then(r => { if (r.line) phSpeak(r.line); }).catch(() => {});
      } else if (ev.kind === "approval_queued"){
        if (ev.id) PHC.fresh.add(ev.id);   // his reply describes it, so the ask is the question alone (0208)
        phLoadApprovals();
      } else if (ev.kind === "done"){
        PHC.turnEnd = PHC.turnEnd || Date.now();
        // Already spoken as it streamed: say it again only to report an error.
        // A tap hushed this turn: nothing more of it is spoken.
        PHC.lastReply = String(ev.reply ?? "");
        reply = ev.error ? `That went wrong: ${ev.error}` : PHC.replied || hushed ? "" : PHC.cut !== cut0 ? ""
          : phBeforeNote(told ? said : String(ev.reply ?? said));
      }
    }, dropped);
  } catch (e){
    if (e.message !== "refused") reply = `I could not reach the Mac: ${e.message}`;
  }
  if (dropped()) return;   // given up by a tap: the floor was freed then
  PHC.turn = 0;
  PH.busy = false;
  PHC.finished = true;
  phRail();
  phCount();
  if (!PHC.on){ phCoreState(); return; }
  if (reply){
    if (!told) PHC.say = [];         // the reply replaces any line still waiting
    phSpeakReply(reply);
  }
  phCoreState();
  await phAfterTurn();
}

// Markdown is for the eye: the voice would read the stars and dashes aloud.
// A line with no closing mark gets a full stop, so a list item is a sentence.
function phPlain(text){
  return String(text)
    .replace(/!?\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, "")
    .replace(/^[ \t]*(?:[-*+]|\d+[.)])[ \t]+/gm, "")
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/[*`]+/g, "")
    .replace(/^(.*[^.!?:;,\s])[ \t]*$/gm, "$1.");
}

// A sentence at a time, as call.js does: the first one plays while the next
// is fetched. A full stop inside a number (29.6) does not end a sentence.
function phSentences(text){
  const parts = String(text).replace(/([.!?]["')\]]*)\s+/g, "$1\n").split("\n");
  const out = [];
  for (const p of parts.map(x => x.replace(/\s+/g, " ").trim()).filter(Boolean)){
    if (out.length && out[out.length - 1].length < 40) out[out.length - 1] += " " + p;
    else out.push(p);
  }
  return out;
}

// Streamed text in; out, the finished sentences (ready) and the rest. A
// sentence ends at . ! or ? and a space, or at a line break, so "29.6" is
// not cut. call.js has the same function as callSpeechCut (decision 0046).
function phSpeechCut(text){
  const s = String(text), m = s.match(/^[\s\S]*(?:[.!?]["')\]]*\s|\n)/);
  return m ? {ready: m[0], rest: s.slice(m[0].length)} : {ready: "", rest: s};
}

function phSpeakReply(text){
  phSentences(phPlain(text)).forEach(s => phSpeak(s));
}

async function phAfterTurn(){
  // Decision 0069: an interview holds its asks for one yes at its end.
  // Its memory writes are held; any other write is asked for at once.
  if (PHC.interview && phInterviewOver(PHC.lastReply)) await phEndInterview(false);
  await phNextAsk();
  if (PHC.on && !PHC.ask && !PH.busy && PHC.queue.length) phCallSend(PHC.queue.splice(0).join(" "));
}

// Writes queued since the call began are asked for one at a time.
async function phLatestApproval(){
  try {
    const d = await (await phApi("/phone/api/approvals")).json();
    return Math.max(0, ...(d.requests || []).map(r => r.id || 0));
  } catch (e){ return 0; }
}

async function phNextAsk(){
  if (!PHC.on || PHC.ask) return;
  const d = await phLoadApprovals();
  const held = r => PHC.interview && phIsMemory(r) && r.id > PHC.interview.since;   // for the one yes at its end
  const next = ((d && d.requests) || []).filter(r => r.status === "pending" && r.id > PHC.since && !PHC.asked.has(r.id) && !held(r))
    .sort((a, b) => a.id - b.id)[0];
  if (!next) return;
  PHC.ask = next;
  PHC.asked.add(next.id);
  phAskCard();
  let line = "";
  try {
    line = (await (await phApi("/phone/api/call/narrate", {approval: {id: next.id, summary: next.detail || next.summary, tool: next.tool},
      fresh: PHC.fresh.has(next.id)})).json()).line;
  } catch (e){ /* the plain line below */ }
  phSpeak(line || "This one needs your yes. Shall I go ahead?");
}

function phAskCard(){
  const box = phEl("ph-ask");
  // one ask for many (an interview's answers) has no single card: each is on the Files sheet
  box.innerHTML = PHC.on && PHC.ask && !PHC.ask.ids ? phFileCard(PHC.ask) : "";
}

// The steps of this turn, as one readout line: how many, and the tool in hand.
function phRail(){
  const steps = PHC.steps, running = PH.busy && !PHC.finished;
  phEl("ph-rail-now").textContent = !PHC.on ? "" : steps.length
    ? `Step ${steps.length}${running ? "" : ", done"} · ${phToolName(steps[steps.length - 1])}`
    : (running ? "Thinking" : "");
}

// Lines are spoken one at a time, in order, in the one voice: the clone from
// the Mac. When it is off (409) or down, the lines gather in the caption as
// text and the hint says so (decision 0053). A line already fetched (one
// replayed on a tap) carries its WAV.
function phSpeak(text, wav){
  if (!text) return;
  PHC.say.push({text, wav});
  if (!PHC.saying) return phDrain();
  // A line that arrives while he speaks is made at once, not when the line
  // before it ends: that wait was heard as a pause of 0.4 to 1.2 s between
  // sentences (Mr Nair, 2026-12-11). Two lines are kept ready ahead.
  PHC.say.slice(0, PH_AHEAD).forEach(phAhead);
}

async function phDrain(){
  // A new reply learns the echo afresh; a line inside the last one's tail keeps it.
  if (Date.now() >= PHC.tailUntil) PHC.barge = null;
  phKeepUnfinished();   // before the floor is his, what you were saying is kept (decision 0069)
  PHC.saying = true;
  phCoreState();
  // Once per reply, the greeting included, the mic is released so he plays
  // as media, at the phone's own volume (decision 0033, amended 0038).
  // A reply that will only be shown as text keeps the mic (decision 0053).
  if (PHC.voiceOff !== "off") phRelease();
  let cut = PHC.cut;
  PHC.shown = "";   // a reply shown as text starts its caption afresh
  while (PHC.on && PHC.say.length){
    const line = PHC.say.shift();
    phCaption(line.text, PHC.voiceOff !== "off");   // unlit until it plays, then word by word
    cut = PHC.cut;   // a line queued after a tap still gets its tail
    phPair(PHC.say);   // the first line plays alone; later ones go two to a request (0069)
    PHC.say.slice(0, PH_AHEAD).forEach(phAhead);
    await phSay(line.text, line.wav, line.ahead);
  }
  // The room's echo dies out before the mic is heard again; a tapped stop
  // hands the floor over at once (decision 0032).
  // Shown as text, nothing played: no echo to wait out, the floor is his at once.
  // Decision 0066: with the mic released (Speaker) nothing was recorded while
  // he spoke, and reopening it outlasts any echo, so it reopens at once. In
  // Handset the echo canceller is on, so a short tail is enough.
  const wait = PHC.released ? 0 : PHC.handset ? PH_HANDSET_TAIL_MS : PH_TAIL_MS;
  const tail = cut === PHC.cut && !PHC.voiceOff && wait > 0;
  PHC.tailUntil = tail ? Date.now() + wait : 0;
  PHC.saying = false;
  phCoreState();
  if (tail) setTimeout(phCoreState, wait);   // "Listening" only once he is heard
  phFloorBack(tail);
}

// Decision 0069: the voice drifts less with two sentences to a request
// (pitch spread 10.45 Hz against 17.38). The line about to be fetched ahead
// takes the one queued behind it, if it is there already and neither has
// been fetched. The first line of a reply never waits for a second.
function phPair(say){
  const [a, b] = say;
  if (!a || !b || a.wav || b.wav || a.ahead || b.ahead || a.paired) return;
  a.text = `${a.text} ${b.text}`;
  a.paired = true;
  say.splice(1, 1);
}

// Decision 0065: the next line's voice is asked for while this one plays,
// so the Mac's 0.4 to 1.5 s of speech-making is never a gap between lines.
function phAhead(line){
  if (!line || line.wav || line.ahead || PHC.voiceOff === "off") return;
  line.ahead = phApi("/phone/api/voice/speak", {text: line.text, voice: phCallVoice(), ...phTiming()});
  line.ahead.catch(() => {});   // a line dropped by a tap is never awaited
}

// Decision 0250: how long after the turn ended each line is asked for, and
// played, so the Mac's log can show where a slow line waited.
function phTiming(){
  return PHC.turnEnd ? {since_turn_end_ms: Math.round(Date.now() - PHC.turnEnd)} : {};
}

function phPlayed(){
  if (!PHC.turnEnd) return;
  phApi("/phone/api/voice/speak", {played_ms: Math.round(Date.now() - PHC.turnEnd)}).catch(() => {});
}

// A promise that rejects with "slow" if `p` has not settled within `ms`.
function phWithin(p, ms){
  let timer;
  const slow = new Promise((_, no) => { timer = setTimeout(() => no(new Error("slow")), ms); });
  return Promise.race([p, slow]).finally(() => clearTimeout(timer));
}

async function phSay(text, wav, ahead){
  const cut = PHC.cut;    // stopped by a tap while the WAV was on its way: drop it
  if (!wav && PHC.voiceOff !== "off"){
    try {
      // Decision 0250: the speak request was the one unbounded wait in a line
      // (phPlay caps resume and decode), so a held server hung "Speaking".
      const ask = ahead || phApi("/phone/api/voice/speak", {text, voice: phCallVoice(), ...phTiming()});
      const res = await phWithin(ask, PH_SPEAK_WAIT_MS);
      if (res.ok){ wav = await res.arrayBuffer(); PHC.voiceOff = ""; }
      // 409: off on the Mac, so not asked again this call; anything else
      // (the server down) is tried again on the next line.
      else PHC.voiceOff = res.status === 409 ? "off" : "down";
    } catch (e){
      if (e.message === "refused") return;
      PHC.voiceOff = "down";
    }
  }
  if (cut !== PHC.cut || !PHC.on) return;
  if (!wav) return phShowAsText(text);
  phHintNow();
  const heard = await phPlay(wav, cut);
  if (!heard && cut === PHC.cut && PHC.on) phUnheard(text, wav);
}

// No voice: the line joins the caption, so the whole reply stays readable,
// and the hint says the voice is off. No other voice is tried (decision 0053).
function phShowAsText(text){
  PHC.shown = PHC.shown ? `${PHC.shown} ${text}` : text;
  phCaption(PHC.shown);
  phHintNow();
}

// He could not be heard: say so, keep the line for a tap, never go quiet.
function phUnheard(text, wav){
  PHC.unheard = {text, wav};
  phCaption(text);
  phHintNow();
}

// The WAV through the call's own running context, the one iOS already lets
// sound on with the mic open (decision 0030). Resolves true once heard, or
// once the line no longer matters (talked over, call ended).
async function phPlay(wav, cut){
  const ctx = PHC.ctx;
  if (!ctx) return phPlayElement(wav);
  const gone = () => cut !== PHC.cut || !PHC.on || PHC.ctx !== ctx;
  const within = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error("timeout")), ms))]);
  if (ctx.state !== "running"){
    // Bounded: an interrupted iOS context can leave resume() pending for ever.
    try { await within(ctx.resume(), PH_RESUME_MS); } catch (e){ /* checked below */ }
    if (gone()) return true;
    if (ctx.state !== "running") return false;
  }
  let buf;
  try {
    // The callback form also works on older Safari, which may never call back;
    // slice keeps the WAV whole for a replay.
    buf = await within(new Promise((ok, no) => ctx.decodeAudioData(wav.slice(0), ok, no)), PH_DECODE_MS);
  } catch (e){ return gone(); }
  if (gone()) return true;
  return new Promise(ok => {
    const src = ctx.createBufferSource();
    let over = false;
    const end = heard => {
      if (over) return;
      over = true;
      clearTimeout(stall);
      if (PHC.voice === src){ PHC.voice = null; PHC.voiceEnd = null; }
      ok(heard);
    };
    PHC.voiceEnd = end;   // phStopVoice ends the line even if a closing context never fires onended
    // A context that stops mid-line never fires onended: past its length, ask.
    const stall = setTimeout(() => {
      if (ctx.state === "running") return end(true);
      try { src.stop(); } catch (e){ /* never started */ }
      end(false);
    }, buf.duration * 1000 + PH_STALL_MS);
    src.buffer = buf;
    src.connect(ctx.destination);
    // Decision 0083: the core moves with this sound. A failed tap never costs the line.
    try { if (PHA.voice) src.connect(PHA.voice); } catch (e){ /* the core only breathes */ }
    src.onended = () => end(true);
    PHC.voice = src;
    phBargeLine();
    src.start();
    phPlayed();
    phFirstWord();
    phLightWords(buf.duration);
  });
}

// Only when there is no context: the plain element, and a refusal counts.
function phPlayElement(wav){
  const a = PHC.audio || (PHC.audio = new Audio());
  const url = URL.createObjectURL(new Blob([wav], {type: "audio/wav"}));
  return new Promise(ok => {
    let over = false;
    const done = heard => {
      if (over) return;
      over = true;
      a.onended = a.onerror = a.onpause = null;
      URL.revokeObjectURL(url);
      ok(heard);
    };
    a.onended = a.onpause = () => done(true);
    a.onerror = () => done(false);
    a.src = url;
    phBargeLine();
    phLightWords(0);   // no context, so no length to time the words by: lit at once
    a.play().catch(() => done(false));
  });
}

function phStopVoice(){
  if (PHC.voice){
    try { PHC.voice.stop(); } catch (e){ /* already ended */ }
  }
  if (PHC.voiceEnd) PHC.voiceEnd(true);
  if (PHC.audio) PHC.audio.pause();
}

// ---- typed chat (the keyboard button) ------------------------------------------

// One line of the log: the time, who spoke, and the text. Both speakers get
// the same markup and the same size; only the label's colour differs.
function phEntry(role, text, at, who){
  const li = document.createElement("li"), mine = role === "user";
  li.className = `ph-ln ph-from-${mine ? "user" : "agent"}`;
  li.innerHTML = `<time class="ph-time" title="${phEsc(at ? phWhen(at) : "")}">${phEsc(phClockTime(at))}</time>`
    + `<b class="ph-who">${mine ? "You" : phEsc(who || "Alfred")}</b><p class="ph-text"></p>`;
  li.querySelector(".ph-text").textContent = text;
  return li;
}

// HH:MM for the log's time gutter; now, when no time is given.
function phClockTime(iso){
  const d = iso ? new Date(String(iso).includes("T") ? iso : String(iso).replace(" ", "T") + "Z") : new Date();
  return isNaN(d) ? "" : `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// One typed turn, to Alfred or (agent "fox") to Fox, in that agent's log.
// After a dropped stream: wait for the Mac's chat log to hold an answer to
// `message`, for up to a minute. Returns the answer's text, or "".
const PH_RECOVER_TRIES = 20, PH_RECOVER_MS = 3000;
async function phRecover(message){
  for (let i = 0; i < PH_RECOVER_TRIES; i++){
    await new Promise(r => setTimeout(r, PH_RECOVER_MS));
    try {
      const turns = ((await (await phApi("/phone/api/history")).json()).turns) || [];
      const at = turns.map(t => t.role === "user" && t.text === message).lastIndexOf(true);
      const reply = at >= 0 ? turns.slice(at + 1).find(t => t.role === "assistant") : null;
      if (reply && reply.text) return reply.text;
    } catch (e){ /* still unreachable: try again */ }
  }
  return "";
}

async function phSend(message, agent){
  if (PH.busy || !message) return;
  PH.busy = true;
  phEl("ph-send").disabled = true;
  const fox = agent === "fox", peer = phPeerIs(agent), who = (PH_FACES[agent] || PH_FACES.alfred)[0];
  const thread = phEl(fox ? "ph-fox-log" : peer ? "ph-peer-log" : "ph-thread");
  thread.querySelectorAll(".ph-note").forEach(n => n.remove());
  thread.appendChild(phEntry("user", message));
  const li = phEntry("assistant", fox ? "Fox is on it..." : "Thinking...", null, who);
  thread.appendChild(li);
  const out = li.querySelector(".ph-text");
  li.scrollIntoView({block: "end"});
  let text = "";
  const sent = performance.now();
  try {
    await phStream(fox ? {message, agent: "fox"} : peer ? {message, agent: phPeerAgent(agent)} : {message}, ev => {
      if (ev.kind === "text" && typeof ev.delta === "string"){
        if (!text) phFirstWord(sent);
        text += ev.delta; out.textContent = text;
      }
      else if (ev.kind === "done"){
        if (ev.error){ out.textContent = ev.error; out.classList.add("ph-err"); }
        else out.textContent = ev.reply ?? text;
      }
    });
  } catch (e){
    if (e.message !== "refused"){
      // The send usually reached the Mac and only the streamed answer was cut
      // off on the way back (2026-12-12: two turns ran in full on the Mac while
      // the phone said "Load failed"). Read the reply from the chat log instead.
      out.textContent = "The line dropped. Fetching the answer from the Mac...";
      const got = !fox && !peer ? await phRecover(message) : "";
      if (got) out.textContent = got;
      else { out.textContent = `Could not reach the Mac: ${e.message}`; out.classList.add("ph-err"); }
    }
  } finally {
    PH.busy = false;
    phEl("ph-send").disabled = false;
    li.scrollIntoView({block: "end"});
    phCount();
    phHome();                    // a turn may have moved the diary or the job board
    if (peer) phPeerLoad(agent); // or filed a request, or a thumb
    if (PHC.on) phAfterTurn();   // a sentence said meanwhile waits in the call's queue
  }
}

// ---- case files: the waiting writes ----------------------------------------------

// Decision 0213: a merge card Gordon blocked says why, in his plain words, with
// his whole verdict one tap away. The server wrote both (gate_card.annotate).
function phGordon(r){
  const g = r && r.gordon;
  if (!g) return "";
  if (g.pending) return `<p class="ph-gordon-why"><span class="ph-tag">Gordon is still reviewing</span> You can approve it before he finishes.</p>`;
  if (g.headline && typeof bdVerdict === "function") return `<div class="ph-gordon-why">${bdVerdict(g)}</div>`;  // decision 0272
  const rows = (g.lines || []).map(l => `<li><b class="ph-gv-${phEsc(l.verdict)}">${phEsc(l.word)}</b> ${phEsc(l.what)}: ${phEsc(l.reason)}</li>`).join("");
  return `<p class="ph-gordon-why"><span class="ph-tag">Gordon blocked this</span> ${phEsc(g.reason)}</p>`
    + (rows ? `<details class="ph-gordon-all"><summary>See Gordon's full verdict</summary><ul>${rows}</ul></details>` : "");
}

function phRequest(id){
  return ((PH.approvals && PH.approvals.requests) || []).find(r => r.id === id) || null;
}

// Job 98: a card that is not a build opens with its headline, then the
// reason, then the quoted body (phHeadline); a build keeps its merge sentence.
function phFileLead(r){
  if (r.headline && r.headline.text) return phHeadline(r);
  return `<p class="ph-file-sum">${phEsc(phTidy(r.summary || r.tool))}</p>`;
}

function phFileCard(r){
  const waiting = r.status === "pending";
  const act = waiting
    ? `<div class="ph-row">
      <button type="button" class="ph-b ph-line" data-act="decline" data-id="${r.id}">Decline</button>
      <button type="button" class="ph-b ph-fill ph-cut" data-act="approve" data-id="${r.id}">Approve</button></div>
    <p class="ph-hint">Swipe right to approve, left to decline${PHC.ask && PHC.ask.id === r.id ? ", or say yes or no" : ""}</p>`
    : `<p class="ph-hint">${r.status === "held" ? "Approved, runs when Alfred's turn ends" : phEsc(r.status)}${r.result ? `: ${phEsc(phTidy(r.result).slice(0, 200))}` : ""}</p>`;
  return `<li class="ph-file ph-brk${waiting ? " ph-swipe" : ""}" data-id="${r.id}">
    <div class="ph-file-head"><span class="ph-tag">File ${String(r.id).padStart(3, "0")}</span>
    <span class="ph-file-tool">${phEsc(phToolName(r.tool))}</span><time class="ph-time">${phEsc(phWhen(r.created_at))}</time></div>
    ${phFileLead(r)}${phPrLink(r)}${waiting ? phGordon(r) : ""}${act}</li>`;
}

// A card's text, readable on a phone (Mr Nair, 2026-12-11): a link becomes its
// site and a short path, and the marker that opens fetched page text, with
// everything after it, is dropped.
// A merge card's number, small, linking to the change on GitHub; the card's
// sentence says what the change does (approvals.merge_sentence).
function phPrLink(r){
  const a = r.args || {}, url = String(a.url || "");
  return /^https:\/\/github\.com\//.test(url) && a.pr != null
    ? `<p class="ph-hint"><a href="${phEsc(url)}" target="_blank" rel="noopener">PR ${phEsc(String(a.pr))} on GitHub</a></p>` : "";
}

function phTidy(text){
  return String(text).split("<<<")[0]
    .replace(/https?:\/\/(?:www\.)?([^\s/"']+)(\/[^\s"']*)?/g, (m, host, path) => {
      const p = (path || "").replace(/\/$/, "");
      return host + (p.length > 24 ? p.slice(0, 22) + "..." : p);
    })
    .replace(/\s+/g, " ").trim();
}

async function phLoadApprovals(){
  try {
    PH.approvals = await (await phApi("/phone/api/approvals")).json();
  } catch (e){
    return null;
  }
  phDropGoneAsk(PH.approvals);
  phWaiting();
  if (PH.tab === "files") phFiles();
  if (PH.face === "donna" && typeof selDraw === "function") selDraw();   // her texts wait on her page
  // Decision 0232: the Approvals sheet's count, and the sheet itself if open.
  // Decision 0273: builds are Fox's, so the link and its count are his face's only.
  const builds = typeof bdShownOn === "function" ? bdShownOn(PH.face, PH.approvals.requests).length : 0;
  phEl("ph-bd-count").textContent = builds ? String(builds) : "";
  phEl("ph-bd-link").hidden = PH.face !== "fox";
  if (PH.tab === "builds" && typeof phBuilds === "function") phBuilds();
  return PH.approvals;
}

// Decision 0250: the card a call is asking about was withdrawn (a redraft
// replaced it) or settled elsewhere. The ask closes at once, so nothing
// waits on a dead card, and the call asks about the new one.
function phDropGoneAsk(d){
  const ask = PHC.ask;
  if (!ask || ask.ids) return false;   // a batch ask is phHeardText's to end
  if ((d.requests || []).some(r => r.id === ask.id && r.status === "pending")) return false;
  PHC.asked.add(ask.id);
  PHC.ask = null;
  phAskCard();
  if (PHC.on && !PH.busy) phNextAsk();
  return true;
}

// The waiting writes changed: the card and the header's NEEDS YOU follow.
function phWaiting(){
  phCounts();
  phCard();
  phHeaderDraw();
}

// The top of a sheet (Files, Log): its name, a note, and the way back.
function phSheetHead(name, note){
  return `<div class="ph-sheet-head"><h1 class="ph-wm">${phEsc(name)}</h1><span class="ph-mono">${phEsc(note || "")}</span>`
    + `<button type="button" class="ph-b ph-line ph-next" data-tab="home">Close</button></div>`;
}

function phFiles(){
  const pane = phEl("ph-files");
  if (!PH.approvals){ pane.innerHTML = phSheetHead("Files") + `<p class="ph-note">Fetching the files from the Mac.</p>`; return; }
  // decision 0269: this face's files only; the Estate's are everyone's
  const all = PH.face === "estate";
  const rows = (PH.approvals.requests || []).filter(r => all || phOwner(r) === PH.face);
  const waiting = phPending();
  const done = rows.filter(r => r.status !== "pending").slice(0, 10);
  pane.innerHTML = phSheetHead("Files", waiting.length ? `${waiting.length} waiting${all ? " across everyone" : ""}` : "")
    + (PH.approvals.enabled === false ? `<p class="ph-note">Approvals are off on the Mac, so writes run at once.</p>` : "")
    + (waiting.length ? `<ol class="ph-files">${waiting.map(phFileCard).join("")}</ol>` : `<p class="ph-note">Nothing waits for you.</p>`)
    + (done.length ? `<h2 class="ph-h">Decided</h2><ol class="ph-files">${done.map(phFileCard).join("")}</ol>` : "");
}

async function phVerdict(id, verb){
  const reason = verb === "decline" ? await phWhy() : "";
  if (reason === null) return;
  // decision 0213: Approve on a card Gordon blocked asks first, then goes with an explicit override
  const blocked = verb === "approve" && phRequest(id) && phRequest(id).gordon;
  if (blocked && !(await phSure(phRequest(id).gordon.pending ? "Gordon hasn't finished reviewing this."
                                                              : `Gordon blocked this because ${phRequest(id).gordon.reason}`))) return;
  try {
    const out = await (await phApi(`/phone/api/approvals/${id}/${verb}`, blocked ? {reason, override: true} : {reason})).json();
    if (!out.ok) phToast(out.error || "Refused.");
    else { PH.flash = true; phToast(verb === "approve" ? "Approved" : "Declined"); }
  } catch (e){
    if (e.message !== "refused") phToast(`Could not reach the Mac: ${e.message}`);
  }
  // a batch ask (decision 0069) is over once any of its requests is settled by hand
  if (PHC.ask && (PHC.ask.id === id || (PHC.ask.ids || []).includes(id))){
    PHC.ask = null;
    phAskCard();
    phAfterTurn();
  }
  phLoadApprovals();
  phHome();   // a merge card settled moves its job on the radar
}

async function phCount(){ await phLoadApprovals(); }

// The "Approve anyway?" sheet: true on yes, false on Cancel.
function phSure(said){
  const sheet = phEl("ph-sure");
  phEl("ph-sure-t").textContent = `${said} Approve anyway?`;
  sheet.hidden = false;
  return new Promise(done => {
    const close = value => { sheet.hidden = true; sheet.removeEventListener("click", pick); done(value); };
    const pick = e => {
      const b = e.target.closest("[data-sure]");
      if (b) close(b.dataset.sure === "yes");
      else if (e.target === sheet) close(false);
    };
    sheet.addEventListener("click", pick);
  });
}

// The reason for a decline, from the app's own sheet: the text (maybe empty)
// on Decline, null on Cancel. The browser's own prompt box looked like iOS, not Alfred.
function phWhy(){
  const sheet = phEl("ph-why"), box = phEl("ph-why-in"), form = phEl("ph-why-form");
  box.value = "";
  sheet.hidden = false;
  box.focus();
  return new Promise(done => {
    const close = value => {
      sheet.hidden = true;
      form.removeEventListener("submit", ok);
      sheet.removeEventListener("click", cancel);
      done(value);
    };
    const ok = e => { e.preventDefault(); close(box.value.trim()); };
    const cancel = e => { if (e.target === sheet || e.target.closest("[data-act='why-cancel']")) close(null); };
    form.addEventListener("submit", ok);
    sheet.addEventListener("click", cancel);
  });
}

// Swipe a waiting card right to approve or left to decline. The buttons on
// the card do the same, for anyone who would rather tap.
// Decision 0236: a drag is a swipe only when it is mostly sideways; anything
// else is a scroll and the browser's (touch-action:pan-y), so nothing is posted.
// Decision 0261: "mostly sideways" is 1.2 times wider than tall after 12 px, a
// swipe may start on a button, and the card follows the finger at once.
function phSwipeAxis(dx, dy){
  if (Math.abs(dx) + Math.abs(dy) <= 12) return null;
  return Math.abs(dx) >= 1.2 * Math.abs(dy) ? "x" : "y";
}

function phSwipeReset(card){
  card.classList.remove("ph-dragging");
  card.style.transform = "";
  card.dataset.swipe = "";
  card.dataset.lean = "";
}

function phSwipeStart(e){
  PHS.swallow = false;
  const card = e.target.closest(".ph-swipe");
  if (!card) return;   // buttons included: most of a tall card is buttons (decision 0261)
  if (PHS.card) phSwipeReset(PHS.card);   // a second finger: the first card goes back
  PHS.card = card; PHS.x = e.clientX; PHS.y = e.clientY; PHS.lock = null;
}

function phSwipeMove(e){
  const card = PHS.card;
  if (!card) return;
  const dx = e.clientX - PHS.x, dy = e.clientY - PHS.y;
  if (PHS.lock === null){
    PHS.lock = phSwipeAxis(dx, dy);
    if (PHS.lock === "y"){ phSwipeReset(card); return; }
    if (PHS.lock === "x"){
      card.classList.add("ph-dragging");
      if (e.pointerId !== undefined) try { card.setPointerCapture?.(e.pointerId); } catch (err){ /* a touch event has no pointer */ }
    }
    else if (Math.abs(dx) <= Math.abs(dy)) return;   // not yet decided, and not sideways: stay still
  }
  if (PHS.lock === "y") return;
  card.classList.add("ph-dragging");   // no transition: the card keeps up with the finger
  card.style.transform = `translateX(${dx}px)`;
  card.dataset.lean = dx > PH_SWIPE / 2 ? "approve" : dx < -PH_SWIPE / 2 ? "decline" : "";
  card.dataset.swipe = PHS.lock === "x" && dx > PH_SWIPE ? "approve" : PHS.lock === "x" && dx < -PH_SWIPE ? "decline" : "";
}

function phSwipeEnd(){
  const card = PHS.card;
  if (!card) return;
  PHS.card = null;
  const verb = PHS.lock === "x" ? card.dataset.swipe : "";
  PHS.swallow = PHS.lock === "x";   // the click that follows a swipe is not a tap on the button under it
  if (PHS.swallow) setTimeout(() => { PHS.swallow = false; }, 400);   // nor is a key press long after it
  phSwipeReset(card);
  if (verb === "approve" || verb === "decline") phVerdict(Number(card.dataset.id), verb);
}

// Decision 0267: iOS sends a cancel when it takes a touch for itself. A cancel
// during a sideways swipe already past the line is the end of that swipe.
function phSwipeCancel(){
  const card = PHS.card;
  if (!card) return;
  if (PHS.lock === "x" && (card.dataset.swipe === "approve" || card.dataset.swipe === "decline")){
    phSwipeEnd();
    return;
  }
  PHS.card = null;
  // a sideways drag cut short is still not a tap on the button under it
  if (PHS.lock === "x"){ PHS.swallow = true; setTimeout(() => { PHS.swallow = false; }, 400); }
  phSwipeReset(card);
}

// Decision 0267: the opt-in swipe trace. Each event on a swipe card, as its
// type, pointer type, x, y, lock, whether it was prevented and whether a cancel
// came; no text, no id, no user agent. On until the date, or by
// localStorage["ph-swipe-trace"] = "1" after it.
const PH_SWIPE_TRACE_UNTIL = "2026-12-17T00:00:00Z";
const PHT = {events: [], t0: 0, cancel: false, timer: null};

function phSwipeTraceOn(){
  if (Date.now() < Date.parse(PH_SWIPE_TRACE_UNTIL)) return true;
  try { return localStorage.getItem("ph-swipe-trace") === "1"; } catch (err){ return false; }
}

function phSwipeTrace(type, pointerType, x, y, prevented){
  if (!phSwipeTraceOn() || (!PHS.card && !PHT.events.length && !/start|down/.test(type))) return;
  if (!PHT.events.length) PHT.t0 = Date.now();
  if (/cancel/.test(type)) PHT.cancel = true;
  if (PHT.events.length >= 120) return;
  PHT.events.push({t: type, p: pointerType || "", x: Math.round(x || 0), y: Math.round(y || 0),
                   lock: PHS.lock, prevented: !!prevented, ms: Date.now() - PHT.t0});
}

function phSwipeTraceFlush(){
  if (!PHT.events.length || PHT.timer) return;
  PHT.timer = setTimeout(() => {   // a pointerup and its touchend land in one batch
    const body = {events: PHT.events, cancel: PHT.cancel};
    PHT.events = []; PHT.cancel = false; PHT.timer = null;
    phApi("/phone/api/swipe-trace", body).catch(() => {});
  }, 300);
}

function phSwipePointerDown(e){
  phSwipeStart(e);
  if (PHS.card) phSwipeTrace("pointerdown", e.pointerType, e.clientX, e.clientY, false);
}

function phSwipePointerMove(e){
  if (!PHS.card) return;
  phSwipeMove(e);
  phSwipeTrace("pointermove", e.pointerType, e.clientX, e.clientY, false);
}

function phSwipePointerUp(e){
  phSwipeTrace("pointerup", e.pointerType, e.clientX, e.clientY, false);
  phSwipeEnd();
  phSwipeTraceFlush();
}

function phSwipePointerCancel(e){
  phSwipeTrace("pointercancel", e.pointerType, e.clientX, e.clientY, false);
  if (!(e.pointerType === "touch" && PHS.touch)) phSwipeCancel();   // touch events carry this finger on
  phSwipeTraceFlush();
}

// Decision 0267: iOS decides to scroll from the first touchmoves, before a
// pointer handler can object, and then cancels the pointer. These run beside
// the pointer handlers on the same state; the swipe functions are idempotent,
// so the same finger seen twice posts once.
// The finger that began the swipe, found by its identifier: a second finger
// never moves or ends the first one's swipe.
function phSwipeFinger(list){
  for (const t of Array.from(list || [])) if (t.identifier === PHS.tid) return t;
  return null;
}

function phSwipeTouchStart(e){
  if (PHS.touch && PHS.card) return;
  const t = (e.changedTouches || e.touches || [])[0];
  if (!t) return;
  phSwipeStart({target: e.target, clientX: t.clientX, clientY: t.clientY});
  if (!PHS.card) return;
  PHS.touch = true;
  PHS.tid = t.identifier;
  phSwipeTrace("touchstart", "touch", t.clientX, t.clientY, false);
}

function phSwipeTouchMove(e){
  const t = phSwipeFinger(e.touches) || phSwipeFinger(e.changedTouches);
  if (!PHS.card || !t) return;
  phSwipeMove({clientX: t.clientX, clientY: t.clientY});
  const dx = t.clientX - PHS.x, dy = t.clientY - PHS.y;
  // locked sideways, or not yet locked but clearly sideways: not a scroll. A
  // small wobble at the start of a scroll is never prevented.
  const early = PHS.lock === null && Math.abs(dx) >= 4 && Math.abs(dx) >= 2 * Math.abs(dy);
  const mine = !!PHS.card && (PHS.lock === "x" || early);
  if (mine && e.cancelable !== false) e.preventDefault();
  phSwipeTrace("touchmove", "touch", t.clientX, t.clientY, mine);
}

function phSwipeTouchEnd(e){
  if (!PHS.touch) return;
  const t = phSwipeFinger(e.changedTouches);
  if (!t) return;
  phSwipeTrace(e.type || "touchend", "touch", t.clientX, t.clientY, false);
  PHS.touch = false;
  if (e.type === "touchcancel") phSwipeCancel(); else phSwipeEnd();
  phSwipeTraceFlush();
}

// Runs first, in the capture phase: after a sideways swipe the one click the
// browser sends is dropped, so a swipe that began on Approve never also taps it.
function phSwipeClick(e){
  if (!PHS.swallow) return false;
  PHS.swallow = false;
  e.preventDefault(); e.stopPropagation();
  return true;
}

// ---- Fox (decision 0074) ---------------------------------------------------------

PHC.agent = "alfred";
// Whose page: the name said and the wordmark. Donna's page is donna.js (decision 0121), Gordon's gordon.js (0124).
const PH_FACES = {estate: ["Estate", "THE ESTATE"], alfred: ["Alfred", "ALFRED"], fox: ["Fox", "LUCIUS FOX"], donna: ["Donna", "DONNA"],
                  gordon: ["Gordon", "GORDON"]};

// Who the call is with: the page takes that agent's face.
function phWho(){
  phFace(PHC.agent, true);
}

// Decision 0083: whose page this is. One skeleton: the palette, the name, the
// header, the core, the card and the typed line follow the agent, with no
// reload. `wipe` plays the accent line when the agent changed.
function phFace(agent, wipe){
  const face = PH_FACES[agent] ? agent : "alfred", fox = face === "fox", peer = phPeerIs(face);
  const [name, mark] = PH_FACES[face], changed = PH.face !== face;
  PH.face = face;
  document.body.dataset.agent = PH.face;
  phEl("ph-wm").textContent = phEl("ph-chat-name").textContent = mark;
  document.querySelectorAll("[data-face]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.face === PH.face)));
  phCounts();   // the Files count is this face's own
  phEl("ph-bd-link").hidden = !fox;   // decision 0273: builds live on Fox's face
  if (!fox && PH.tab === "builds") phShow("home");
  if (face === "estate"){
    // Decision 0161: the Estate has no call of its own, no typed thread and no card; its layer shows by CSS.
    PHV.pal = null;
    if (changed && wipe) phWipe();
    phEstateOpen();
    return;
  }
  phEl("ph-call-label").textContent = `Call ${name}`;
  phEl("ph-call").setAttribute("aria-label", `Call ${name}`);
  phEl("ph-msg").placeholder = `Type to ${name}`;
  phEl("ph-msg").setAttribute("aria-label", `Type to ${name}`);
  phEl("ph-thread").hidden = face !== "alfred";
  phEl("ph-fox-log").hidden = !fox;
  phEl("ph-peer-log").hidden = !peer;
  phEl("ph-core").setAttribute("aria-label", `${name}, ${PH.label.toLowerCase()}`);
  PHV.pal = null;   // the canvas reads the new palette
  PHV.estPal = null;
  if (changed){
    PH.sel = null;
    if (wipe) phWipe();
  }
  phHeaderDraw();
  phCard();
  if (fox) phFox();
  if (peer) phPeerOpen(face, changed);
}

// The Estate page (decision 0161). The data is read here; the chat is estate_chat.js's.
const PH_EST_DATA_MS = 15000;
async function phEstateLoad(){
  try {
    const res = await phApi("/phone/api/estate");
    if (!res.ok) throw new Error(String(res.status));
    PH.estate = await res.json();
  } catch (e){
    if (e.message === "refused") return;
  }
  const line = (PH.estate || {}).status;
  phEl("ph-est-status").textContent = typeof line === "string" ? line : "";
  phRepaint();
}

function phEstateOpen(){
  phEstateLoad();
  if (typeof phEstChatLoad === "function") phEstChatLoad();
}

// While the face is the Estate and the page is visible: the data and the chat, again.
function phEstatePoll(){
  clearInterval(PH.estPoll);
  const ms = typeof PH_EST_CHAT_MS === "number" ? PH_EST_CHAT_MS : PH_EST_DATA_MS;
  PH.estPoll = setInterval(() => {
    if (PH.face !== "estate" || document.hidden || !phKey()) return;
    phEstateLoad();
    if (typeof phEstChatLoad === "function") phEstChatLoad();
  }, ms);
}

// The hologram's colours, from the --ph-est-* tokens.
function phEstPalette(){
  const cs = getComputedStyle(document.body), v = n => cs.getPropertyValue(n).trim();
  return {alfred: v("--ph-est-alfred"), fox: v("--ph-est-fox"), donna: v("--ph-est-donna"), gordon: v("--ph-est-gordon"),
          line: v("--ph-est-line"), dim: v("--ph-est-dim"), glow: v("--ph-est-glow"), warn: v("--ph-est-warn"),
          holo: v("--ph-est-holo"), lawn: v("--ph-est-lawn"), water: v("--ph-est-water"), bm: v("--ph-est-bm"),
          bl: v("--ph-est-bl"), gh: v("--ph-est-gh"), ink0: v("--ph-est-ink0"), plate: v("--ph-est-plate"),
          text: v("--ph-est-text"), g0: v("--ph-est-g0"), g1: v("--ph-est-g1"), g2: v("--ph-est-g2"),
          white: v("--ph-white"), mono: v("--face-mono"), sans: v("--face-sans"), display: v("--face-display")};
}

// One frame of the hologram on the one canvas. It turns by itself unless reduced motion is asked for or a finger holds it.
function phPaintEstate(c, app, now){
  const e = PHV.est || (PHV.est = {yaw: 0, last: now, sim: null, drag: false});
  const dt = Math.min(0.1, Math.max(0, (now - e.last) / 1000));
  e.last = now;
  if (typeof phDrawEstate !== "function") return;
  if (!PH_REDUCE && !e.drag && typeof PH_EST_SPIN === "number") e.yaw += PH_EST_SPIN * dt;
  if (!e.sim && typeof phEstSim === "function") e.sim = phEstSim(Math.random);
  const data = PH.estate || {};
  if (e.sim && typeof phEstTick === "function") phEstTick(e.sim, PH_REDUCE ? 0 : dt, typeof phEstAgents === "function" ? phEstAgents(data) : data.agents, now, Math.random);
  const a = phEl("ph-app").getBoundingClientRect(), r = phEl("ph-est-holo").getBoundingClientRect();
  c.save();
  c.translate(r.left - a.left, r.top - a.top);
  c.beginPath();
  c.rect(0, 0, r.width, r.height);
  c.clip();
  phDrawEstate(c, {w: r.width, h: r.height, t: now / 1000, yaw: e.yaw, pal: PHV.estPal || (PHV.estPal = phEstPalette()),
                   grounds: data.grounds, sim: e.sim, still: PH_REDUCE});
  c.restore();
}

// Drag on the holo box turns it.
function phEstateDrag(){
  const box = phEl("ph-est-holo");
  let x = 0;
  const e = () => PHV.est || (PHV.est = {yaw: 0, last: 0, sim: null, drag: false});
  box.addEventListener("pointerdown", ev => { e().drag = true; x = ev.clientX; });
  box.addEventListener("pointermove", ev => {
    if (!e().drag) return;
    e().yaw += (ev.clientX - x) * 0.012;
    x = ev.clientX;
    phRepaint();
  });
  const end = () => { e().drag = false; };
  box.addEventListener("pointerup", end);
  box.addEventListener("pointercancel", end);
}

function phWipe(){
  if (PH_REDUCE) return;
  const app = phEl("ph-app");
  app.classList.remove("ph-wipe");
  void app.offsetWidth;   // restart the animation
  app.classList.add("ph-wipe");
}

// The switch at the top right. A call stays with whoever it is with.
function phPick(face){
  if (face === PH.face) return;
  if (PHC.on){ phToast("End the call first, or ask to be put through."); return; }
  phFace(face, true);
  phShow(PH.tab === "chat" && face !== "estate" ? "chat" : "home");
}

function phToast(text){
  const el = phEl("ph-toast");
  el.textContent = text;
  el.classList.add("ph-on");
  clearTimeout(PH.toast);
  PH.toast = setTimeout(() => el.classList.remove("ph-on"), 1800);
}

// The words for each state of a job (estate/runtime/jobs.py WORDS).
const PH_JOB_WORDS = {queued: "Queued", building: "Building", in_review: "Gordon checking", awaiting_mr: "Awaits your ship",
  merging: "Merging", restarting: "Restarting", live: "Live", needs_you: "Needs you", interrupted: "Interrupted",
  failed: "Failed", cancelled: "Cancelled", drafted: "Drafted", confirmed: "Confirmed"};

// The Mac answered "put me through to ..." with `transfer`: the line is his
// now, and he says hello in his own voice.
function phTransfer(ev){
  PHC.agent = ev.transfer === "fox" ? "fox" : "alfred";
  phWho();
  phCaption(ev.reply || "");
  PHC.say = [];
  phSpeak(ev.greeting || (PHC.agent === "fox" ? "Fox here, Mr Nair." : "At your service, sir."));
}

// Fox's typed line: his own chats with the owner, newest last.
async function phFox(){
  if (PH.busy) return;   // a turn is streaming into this log: leave it be
  const list = phEl("ph-fox-log");
  let d;
  try { d = await (await phApi("/phone/api/fox")).json(); }
  catch (e){
    if (e.message !== "refused") list.innerHTML = `<li class="ph-note ph-err">Could not reach the Mac: ${phEsc(e.message)}</li>`;
    return;
  }
  const rows = d.history || [];
  list.innerHTML = "";
  if (!rows.length){ list.innerHTML = `<li class="ph-note">No conversation with Fox yet.</li>`; return; }
  for (const r of rows) list.appendChild(phEntry(r.role, r.text, r.at, "Fox"));
  list.scrollTop = list.scrollHeight;
}

// ---- log -------------------------------------------------------------------------

async function phLog(){
  const pane = phEl("ph-log");
  let d;
  try { d = await (await phApi("/phone/api/history")).json(); }
  catch (e){
    if (e.message !== "refused") pane.innerHTML = phSheetHead("Log") + `<p class="ph-note ph-err">Could not reach the Mac: ${phEsc(e.message)}</p>`;
    return;
  }
  const turns = d.turns || [];
  pane.innerHTML = phSheetHead("Log", turns.length ? `${turns.length} lines` : "");
  if (!turns.length){ pane.insertAdjacentHTML("beforeend", `<p class="ph-note">No conversation yet.</p>`); return; }
  const list = document.createElement("ol");
  list.className = "ph-log";
  let day = "";
  for (const t of turns){
    const on = phWhen(t.at).split(",")[0];   // the gutter holds only the time, so each day gets a heading
    if (on !== day){
      day = on;
      const h = document.createElement("li");
      h.className = "ph-h";
      h.textContent = on;
      list.appendChild(h);
    }
    list.appendChild(phEntry(t.role, t.text, t.at));
  }
  pane.appendChild(list);
  list.lastElementChild?.scrollIntoView({block: "end"});
}

// ---- the header box and the card (decision 0083) -----------------------------------

// What the Mac knows for the home screen: the diary, today's tokens and the
// job board. It reads and writes nothing. A poll that fails turns the
// header's link reading off; the next one that lands turns it on again.
async function phHome(){
  try {
    const res = await phApi("/phone/api/home");
    if (!res.ok) throw new Error(String(res.status));
    PH.home = await res.json();
    PH.link = true;
  } catch (e){
    if (e.message === "refused") return;
    PH.link = false;
  }
  phHeaderDraw();
  phCard();
}

function phJobs(){ return ((PH.home || {}).fox || {}).jobs || []; }
// Waiting asks, oldest first as the Mac sends them, with the shelved ones moved
// to the back in the order they were shelved (the owner, 12 Dec: send a card to
// the back so the others can be approved first, without declining it).
const PH_SHELF = "estate-phone-shelf";
function phShelf(){ try { return JSON.parse(localStorage.getItem(PH_SHELF) || "[]"); } catch (e){ return []; } }
// Decision 0269: whose a waiting request is, decided here and nowhere else
// (the owner, 15 Dec: Fox's ship card and Alfred's seven waited on Donna's
// page). Fox's tools first, then the signer, then Alfred. Gordon has no write
// tools, so nothing is his.
const PH_FOX_TOOLS = new Set(["merge_pr", "pass_to_fox"]);
const PH_SIGNERS = {oracle: "donna", donna: "donna", fox: "fox", lucius: "fox"};
function phOwner(r){
  if (PH_FOX_TOOLS.has(r && r.tool)) return "fox";
  const a = r && r.args && typeof r.args === "object" ? r.args : {};
  // the signer in the call, else the agent whose turn queued it (Donna's standing brief)
  return PH_SIGNERS[String(a.agent || "").toLowerCase()] || PH_SIGNERS[String((r && r.origin) || "").toLowerCase()] || "alfred";
}
// One face's waiting requests; the Estate's are everyone's. Oldest first, so
// the parts of one message are asked in the order they were written (15 Dec:
// part 2 came first and the texts went out reversed), the shelved at the back.
function phPendingFor(face){
  const all = ((PH.approvals && PH.approvals.requests) || [])
    .filter(r => r.status === "pending" && (face === "estate" || phOwner(r) === face)).sort((a, b) => a.id - b.id);
  const shelf = phShelf().filter(id => all.some(r => r.id === id));
  return all.filter(r => !shelf.includes(r.id)).concat(shelf.map(id => all.find(r => r.id === id)));
}
function phPending(){ return phPendingFor(PH.face); }
// Every count on the page: the Files link, the header and the tab badges.
function phCountFor(face){ return phPendingFor(face).length; }
const PH_SEG_SAYS = {estate: "waiting across everyone", alfred: "waiting for you", fox: "waiting for you"};
function phCounts(){
  const n = phCountFor(PH.face);
  phEl("ph-count").textContent = n ? String(n) : "";
  for (const [face, says] of Object.entries(PH_SEG_SAYS)){
    const b = document.querySelector(`.ph-seg [data-face="${face}"]`);
    if (!b) continue;
    const k = phCountFor(face), name = b.firstChild ? b.firstChild.textContent : face;
    b.textContent = name;
    b.removeAttribute("aria-label");
    if (k > 0){
      const mark = document.createElement("span");
      mark.className = "ph-seg-n";
      mark.textContent = String(k);
      mark.title = `${k} ${says}`;
      b.appendChild(mark);
      b.setAttribute("aria-label", `${name}, ${k} ${says}`);
    }
  }
}
function phShelve(id){
  const shelf = phShelf().filter(x => x !== id).concat([id]);
  localStorage.setItem(PH_SHELF, JSON.stringify(shelf.slice(-50)));
  PH.openAsk = null;
  const pool = phPending();
  PH.sel = pool.length ? pool[0].id : null;
  phToast("Shelved: it waits at the back.");
  phCard();
}
function phOpenAsk(id){
  PH.openAsk = PH.openAsk === id ? null : id;
  phCard();
}

// The whole ask, opened in place: every argument in full, and Gordon's
// whole verdict on a merge card (the owner, 12 Dec: "i want to see what the
// full card says").
function phAskFull(r){
  const a = r.args && typeof r.args === "object" ? r.args : {};
  const skip = new Set(["review", "gate", "notes", "override", "head", "job", "tests", "summary"]);
  const rows = Object.entries(a).filter(([k, v]) => !skip.has(k) && v !== null && v !== "" && typeof v !== "object")
    .map(([k, v]) => `<dt>${phEsc(k.replace(/_/g, " "))}</dt><dd>${phEsc(String(v))}</dd>`).join("");
  // decision 0273: opened, a card still leads with its headline, reason and quote
  const lead = r.headline && r.headline.text ? phHeadline(r) : `<p class="ph-job-brief">${phEsc(r.summary || r.tool)}</p>`;
  return `<div class="ph-job-full ph-ask-full">${lead}`
    + (rows ? `<dl>${rows}</dl>` : "") + `</div>`;
}

// What phHeader (core.js) is given: the Mac's data and what the phone measured.
function phHeaderData(){
  const home = PH.home || {}, a = home.alfred || {}, f = home.fox || {};
  if (PH.face === "fox") return {jobs: f.jobs, builders: f.builders, suite: f.suite};
  let first = 0;
  try { first = Number(localStorage.getItem(PH_FIRST_STORE)) || 0; } catch (e){ /* private mode */ }
  return {events: a.events, tokens: a.tokens, link: PH.link, firstWordMs: first, approvals: phCountFor(PH.face)};
}

function phHeaderDraw(){
  const head = phHeader(PH.face, phHeaderData(), new Date());
  phEl("ph-tb").innerHTML = head.rows.map(r => `<span class="ph-k">${phEsc(r[0])}</span><span>${phEsc(r[1])}</span>`).join("")
    + (head.strip.length ? `<span class="ph-strip">${head.strip.map(x => `<em><i>${phEsc(x[0])}</i> ${phEsc(x[1])}</em>`).join("")}</span>` : "");
  PH.dim = head.dim;
  phDimLine();
  phRepaint();
}

// A merge card is an approval row: the id to approve for this job, or 0 when
// the job is not waiting for the owner's ship or its card is no longer pending.
function phMergeId(job){
  if (!job || job.status !== "awaiting_mr" || !job.card) return 0;
  return phPendingFor("fox").some(r => r.id === job.card) ? job.card : 0;
}

// The one card. On Alfred's face: the waiting writes, one at a time. On
// Fox's: the job the radar is locked on. Approve and Decline post to the
// approvals route the phone already had, and a merge card's Approve is the
// owner's ship through that same route. Nothing here is a new way to write.
function phCard(){
  const box = phEl("ph-card"), fox = PH.face === "fox";
  const pool = fox ? phRadarPlace(phJobs()).dots : phPending();
  box.classList.remove("ph-swipe");
  delete box.dataset.id;
  if (fox ? !PH.home : !PH.approvals){   // not heard from the Mac yet: say so, never "all clear"
    box.innerHTML = `<p class="ph-card-head"><span class="ph-tag">One moment</span></p>`
      + `<p class="ph-card-t">${PH.link ? "Fetching from the Mac." : "The Mac is not answering."}</p>`;
  } else if (!pool.length){
    PH.sel = null;
    box.innerHTML = `<p class="ph-card-head"><span class="ph-tag">All clear</span></p>`
      + `<p class="ph-card-t">${fox ? "No jobs on the board." : "Nothing waiting for you."}</p>`;
  } else {
    let x = pool.find(y => y.id === PH.sel);
    if (!x){ x = (fox && pool.find(d => d.sec === 1)) || pool[0]; PH.sel = x.id; }
    const next = pool.length > 1 ? `<button type="button" class="ph-b ph-next" data-act="next">Next</button>` : "";
    const id = fox ? phMergeId(x.job) : x.id;
    const verdict = id ? `<button type="button" class="ph-b ph-line" data-act="decline" data-id="${id}">Decline</button>`
      + `<button type="button" class="ph-b ph-fill ph-cut" data-act="approve" data-id="${id}">Approve</button>` : "";
    box.innerHTML = fox ? phJobCard(x, verdict, next) : phWriteCard(x, pool.indexOf(x) + 1, pool.length, verdict, next);
    if (id){ box.classList.add("ph-swipe"); box.dataset.id = String(id); }   // swipe right to approve, left to decline
  }
  if (PH.flash){
    PH.flash = false;
    box.classList.remove("ph-flash");
    void box.offsetWidth;
    box.classList.add("ph-flash");
  }
  phRepaint();
}

// Decision 0273: who asked and what approving does, built by code; then the
// agent's reason, then the body quoted exactly as it will go.
function phHeadline(r){
  const h = r && r.headline;
  if (!h || !h.text) return `<p class="ph-card-t">${phEsc(r.summary || r.tool)}</p>`;
  return `<p class="ph-card-t ph-card-hl">${phEsc(h.text)}</p>`
    + (h.reason ? `<p class="ph-card-why">${phEsc(h.reason)}</p>` : "")
    + (h.quote ? `<blockquote class="ph-card-q">${phEsc(h.quote)}</blockquote>` : "");
}

function phWriteCard(r, n, of, verdict, next){
  const open = PH.openAsk === r.id, shelved = phShelf().includes(r.id);
  // decision 0236: on the card Gordon's reason is cut to two lines; opened, it is whole
  const gordon = open ? phGordon(r).replace("<details ", "<details open ").replace('class="ph-gordon-why"', 'class="ph-gordon-why ph-whole"')
                      : phGordon(r);
  return `<p class="ph-card-head"><span class="ph-tag">${phEsc(phToolName(r.tool))}</span><span>${n} of ${of}${shelved ? ", shelved" : ""}</span></p>`
    + (open ? phAskFull(r) : phHeadline(r)) + `${phPrLink(r)}${gordon}`
    + `<p class="ph-card-b">File ${String(r.id).padStart(3, "0")}, ${phEsc(phWhen(r.created_at))}. Tap the card to read it all. Swipe right to approve, left to decline.</p>`
    + `<div class="ph-row"><button type="button" class="ph-b ph-line" data-act="open-ask" data-id="${r.id}" aria-expanded="${open}">${open ? "Less" : "Read it all"}</button>`
    + (of > 1 ? `<button type="button" class="ph-b ph-line" data-act="shelve" data-id="${r.id}">Shelve</button>` : "") + `${next}</div>`
    + `<div class="ph-row ph-verdict">${verdict}</div>`;
}

function phJobCard(dot, verdict, next){
  const j = dot.job;
  const meta = [`Job ${j.id}`, phModelName(j.model), j.steps ? `step ${j.steps}` : "", j.pr ? `PR ${j.pr}` : ""].filter(Boolean).join(", ");
  const reply = !verdict && j.status === "needs_you" ? `<button type="button" class="ph-b ph-line" data-tab="chat">Reply</button>` : "";
  const open = PH.openJob === j.id;
  return `<p class="ph-card-head"><span class="ph-tag">${phEsc(PH_JOB_WORDS[j.status] || j.status)}</span>`
    + `<span>${phEsc(PH_SECTORS[dot.sec].toLowerCase())}, ${phEsc(PH_RINGS[dot.ring])}</span></p>`
    + `<p class="ph-card-t">${phEsc(phJobTitle(j))}</p>`
    + `<p class="ph-card-b">${phEsc(meta)}.${verdict ? " Approve is your ship." : ""}</p>`
    + (verdict ? (open ? phGordon(phRequest(phMergeId(j))).replace('class="ph-gordon-why"', 'class="ph-gordon-why ph-whole"')
                       : phGordon(phRequest(phMergeId(j)))) : "")
    + (open ? phJobFull(j) : "")
    + `<div class="ph-row ph-verdict">${verdict}${reply}<button type="button" class="ph-b ph-line" data-act="expand" `
    + `aria-expanded="${open}">${open ? "Less" : "More"}</button>${next}</div>`;
}

// The whole job, opened in place on the card (Mr Nair, 2026-12-11: "it should
// expand when i click on the card so i can see what fox is working on").
function phJobFull(j){
  const when = j.updated_at ? phWhen(j.updated_at) : "";
  const rows = [["Stage", PH_JOB_WORDS[j.status] || j.status], ["Model", phModelName(j.model)],
                ["Steps", j.steps ? String(j.steps) : ""], ["Pull request", j.pr ? `PR ${j.pr}` : ""],
                ["Last change", when]].filter(r => r[1]);
  return `<div class="ph-job-full"><dl>${rows.map(([k, v]) => `<dt>${phEsc(k)}</dt><dd>${phEsc(v)}</dd>`).join("")}</dl>`
    + phJobCheck(j.gordon) + `<p class="ph-job-brief">${phEsc(j.brief)}</p></div>`;
}

// Gordon's check of the job as he logs it (decision 0247): what he ran, what he
// found, and his verdict last, so the owner watches the check happen.
function phJobCheck(steps){
  if (!Array.isArray(steps) || !steps.length) return "";
  const rows = steps.map(r => `<li>${phEsc(r.said || "")}${r.ok === false ? " (failed)" : r.ok === true ? " (passed)" : ""}</li>`).join("");
  return `<p class="ph-job-brief">Gordon's check, round ${phEsc(steps[steps.length - 1].round)}:</p><ol class="ph-job-brief">${rows}</ol>`;
}

function phExpand(){
  const dot = phRadarPlace(phJobs()).dots.find(d => d.id === PH.sel);
  if (!dot) return;
  PH.openJob = PH.openJob === dot.job.id ? null : dot.job.id;
  phCard();
}

function phNext(){
  const pool = PH.face === "fox" ? phRadarPlace(phJobs()).dots : phPending();
  if (!pool.length) return;
  PH.sel = pool[(pool.findIndex(x => x.id === PH.sel) + 1) % pool.length].id;
  phCard();
}

// ---- the canvas: one loop for both cores (decision 0083) ----------------------------

function phPalette(){
  const cs = getComputedStyle(document.body), v = n => cs.getPropertyValue(n).trim();
  // The cores glow in the lighter shade (--ph-acct): the deeper fills are for
  // buttons with white text (Mr Nair, 2026-12-10: keep the orb's glow, and
  // Fox's sonar as it was).
  return {acc: v("--ph-acct"), ink: v("--ph-ink"), white: v("--ph-white"), ground: v("--ph-ground"), mono: v("--face-mono")};
}

// Where the core sits and how big it is: in the space the page leaves it on
// home and on a call, and beside the name in typed chat.
function phGeo(){
  const fox = PH.face === "fox", chat = document.body.dataset.s === "chat";
  const b = phEl(chat ? "ph-mini" : "ph-core").getBoundingClientRect(), a = phEl("ph-app").getBoundingClientRect();
  const size = Math.min(b.width, b.height) * (PH_PEER_SCALE[PH.face] || 1);   // the eye is wide, the sight sits in a shield
  return [b.left - a.left + b.width / 2, b.top - a.top + b.height / 2, chat ? (fox ? 19 : 13) : size * (fox ? 0.43 : 0.29)]   // bigger, Mr Nair 2026-12-11;
}

// The sound, once a frame. His voice: loudness, the low and the high band,
// and an onset when loudness jumps. The owner's voice: the mic's level, only
// while he is being heard. With no call or no analyser the core only breathes.
function phListen(now){
  let loud = PHC.on ? 0.05 : 0.06 + (PH_REDUCE ? 0 : 0.03 * Math.sin(now / 1000 * 1.6)), high = 0, mic = 0, speech = 0, spec = null;
  if (PHC.on && PHC.ctx && PHA.voice && PHC.voice){
    PHA.voice.getByteTimeDomainData(PHA.time);
    PHA.voice.getByteFrequencyData(PHA.freq);
    const lv = phLevelsOf(PHA.time, PHA.freq, PHC.ctx.sampleRate);
    speech = Math.min(1, lv.loud * 0.7 + lv.low * 0.6);
    loud = Math.max(loud, speech);
    high = lv.high;
    spec = phBands(PHA.freq, PHC.ctx.sampleRate, PH_SIGHT_SEGS);
    const hit = phOnset(PHA.onset, lv.loud, now);
    if (hit) PHV.ripple = {t0: now, st: hit};
  }
  if (PHC.on && PHC.ctx && PHA.mic && PHC.heard > 0 && !PHC.muted && !PHC.released){
    PHA.mic.getByteTimeDomainData(PHA.time);
    PHA.mic.getByteFrequencyData(PHA.freq);
    mic = phLevelsOf(PHA.time, PHA.freq, PHC.ctx.sampleRate).loud;
  }
  PHV.loud = phSmooth(PHV.loud, loud);
  PHV.high = phSmooth(PHV.high, high);
  PHV.mic = phSmooth(PHV.mic, mic);
  // Donna's and Gordon's faces: a smoothed spectrum, zeros when he is not speaking
  PHV.bands = Array.from({length: PH_SIGHT_SEGS}, (_, i) => phSmooth(PHV.bands[i] || 0, spec ? spec[i] : 0));
  PHV.blink = PH_REDUCE ? 0 : phBlink(PHV.blinkSt, speech, now);
}

function phPaint(now){
  const cv = phEl("ph-canvas"), app = phEl("ph-app").getBoundingClientRect();
  if (!cv || !app.width) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = Math.round(app.width * dpr), h = Math.round(app.height * dpr);
  if (cv.width !== w || cv.height !== h){ cv.width = w; cv.height = h; PHV.ctx = null; }
  const c = PHV.ctx || (PHV.ctx = cv.getContext("2d"));
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  const s = document.body.dataset.s, f = PH_REDUCE ? 1 : 0.09, t = PH_REDUCE ? 2 : now / 1000;
  const peer = PH.face === "donna" || PH.face === "gordon";
  if (peer && s !== "call"){ PHV.g = null; c.clearRect(0, 0, app.width, app.height); return; }   // their pages draw no core
  const to = phGeo();
  if (!PHV.g || PHV.face !== PH.face){ PHV.g = to.slice(); PHV.face = PH.face; }
  for (let i = 0; i < 3; i++) PHV.g[i] += (to[i] - PHV.g[i]) * f;   // the core travels between states
  PHV.hk += ((s === "home" ? 1 : 0) - PHV.hk) * f;
  PHV.ck += ((s === "call" ? 1 : 0) - PHV.ck) * f;
  phListen(now);
  PHV.pal = PHV.pal || phPalette();
  c.clearRect(0, 0, app.width, app.height);
  if (PH.face === "estate") return phPaintEstate(c, app, now);   // no Alfred core here
  const state = phEl("ph-core").dataset.state;
  if (peer){
    const draw = PH.face === "donna" ? phDrawDonna : phDrawGordon;
    draw(c, {g: PHV.g, t, pal: PHV.pal, state, still: PH_REDUCE, loud: PHV.loud, mic: PHV.mic, bands: PHV.bands, blink: PHV.blink,
             ripple: PHV.ripple ? {age: (now - PHV.ripple.t0) / 1000, st: PHV.ripple.st} : null});
  } else if (PH.face === "fox"){
    const jobs = phJobs();
    PHV.bpos = phDrawFox(c, {g: PHV.g, t, pal: PHV.pal, ck: PHV.ck, hk: PHV.hk, place: phRadarPlace(jobs),
                             sweep: phSweepOn(jobs), still: PH_REDUCE, sel: PH.sel, loud: PHV.loud, mic: PHV.mic});
  } else {
    const at = new Date(), a = (PH.home || {}).alfred || {};
    phDrawAlfred(c, {g: PHV.g, w: app.width, t, pal: PHV.pal, now: at, ck: PHV.ck,
                     events: phDialEvents(a.events, at.getTime()), quiet: phQuietBand(at, a.quiet),
                     share: phTokenShare(a.tokens), loud: PHV.loud, high: PHV.high, mic: PHV.mic,
                     ripple: PHV.ripple ? {age: (now - PHV.ripple.t0) / 1000, st: PHV.ripple.st} : null});
  }
}

// One requestAnimationFrame loop: 60 frames a second on a call, 30 otherwise.
// The bars sit a little under 1000/60 and 1000/30 ms, so a frame that lands a
// hair early is not dropped.
function phFrame(now){
  PHV.raf = requestAnimationFrame(phFrame);
  if (now - PHV.last < (PHC.on ? 14 : 28)) return;
  PHV.last = now;
  phPaint(now);
}

// Start or stop the loop. A hidden tab stops it. Under reduced motion there
// is no loop: one still frame is drawn whenever what it shows changes.
function phLoop(){
  cancelAnimationFrame(PHV.raf);
  PHV.raf = 0;
  if (document.hidden) return;
  if (PH_REDUCE) return phRepaint();
  PHV.raf = requestAnimationFrame(phFrame);
}

function phRepaint(){
  if (PH_REDUCE && !document.hidden) requestAnimationFrame(phPaint);
}

// A tap on the core. On a call it wakes the mic or stops him (phResume). On
// Fox's home it locks on to the nearest job. On Alfred's home it calls him.
function phCoreTap(e){
  if (PHC.on) return phResume();
  if (PH.face !== "fox") return phCallStart("alfred");
  const a = phEl("ph-app").getBoundingClientRect(), x = e.clientX - a.left, y = e.clientY - a.top;
  let best = null, near = 40;   // a finger, not a pointer (was 26)
  for (const b of PHV.bpos || []){
    const d = Math.hypot(b.x - x, b.y - y);
    if (d < near){ near = d; best = b; }
  }
  if (best){ PH.sel = best.id; PH.flash = true; phCard(); }
}

// ---- wiring ----------------------------------------------------------------------

function phState(s){
  // Donna's and Gordon's faces have no home layer: their page is the peer layer.
  // A call ending, or anything else asking for "home", lands on their page, not
  // on the shared card with nothing to scroll (15 Dec: her research was hidden).
  if (s === "home" && typeof phPeerIs === "function" && phPeerIs(PH.face)) s = "peer";
  document.body.dataset.s = s;
  phRepaint();
}

// Where the owner is: home (or the call), the typed line, or a sheet (Files,
// Log) over the page. Files and Log were tabs until decision 0083.
function phShow(tab){
  if (tab !== "chat" && tab !== "files" && tab !== "log" && tab !== "builds") tab = "home";
  if (tab === "builds" && PH.face !== "fox") tab = "home";   // decision 0273
  PH.tab = tab;
  phEl("ph-files").hidden = tab !== "files";
  phEl("ph-builds").hidden = tab !== "builds";
  phEl("ph-log").hidden = tab !== "log";
  phState(tab === "chat" ? "chat" : PHC.on ? "call" : phPeerIs(PH.face) ? "peer" : "home");
  if (tab === "files") phFiles();
  if (tab === "builds" && typeof phBuilds === "function"){ PHB.open = null; phBuilds(); }
  if (tab === "files" || tab === "builds" || tab === "home") phLoadApprovals();
  if (tab === "log") phLog();
  if (tab === "chat"){
    if (PH.face === "fox") phFox();
    if (phPeerIs(PH.face)) phPeerChat(PH.face);
    phEl("ph-msg").focus();
  }
}

function phStart(){
  if (!phKey()){ phLock(""); return; }
  phEl("ph-lock").hidden = true;
  phEl("ph-app").hidden = false;
  phFace(PH.face);
  phShow("home");
  phHome();
  clearInterval(PH.poll);
  PH.poll = setInterval(() => { if (!document.hidden && phKey()){ phHome(); phPeerBadges(); } }, PH_HOME_MS);
  phPeerBadges(true);
  phEstatePoll();
  phLoop();
}

document.addEventListener("DOMContentLoaded", () => {
  phCoreState();
  phEl("ph-lock-form").addEventListener("submit", e => {
    e.preventDefault();
    const key = phEl("ph-key").value.trim();
    if (!key) return;
    localStorage.setItem(PH_STORE, key);
    phEl("ph-key").value = "";
    phStart();
  });
  // The typed line: the message goes to whoever's face the page wears.
  phEl("ph-form").addEventListener("submit", e => {
    e.preventDefault();
    if (PH.busy) return;          // a turn is running: keep the text for later
    const box = phEl("ph-msg");
    const message = box.value.trim();
    box.value = "";
    phSend(message, PH.face);
  });
  phEl("ph-core").addEventListener("click", phCoreTap);
  // On a call, a tap anywhere that is not a button stops whoever is speaking,
  // in Speaker and Handset alike: the sure way to cut in.
  phEl("ph-app").addEventListener("click", e => {
    if (document.body.dataset.s !== "call" || e.target.closest("button, a, input, [data-face]")) return;
    if (PHC.on && (PHC.saying || PHC.say.length)) phInterrupt();
  });
  phEl("ph-est-form").addEventListener("submit", e => {
    e.preventDefault();
    const box = phEl("ph-est-msg"), text = box.value.trim();
    if (!text || typeof phEstSend !== "function") return;
    box.value = "";
    phEstSend(text);
  });
  phEstateDrag();
  document.addEventListener("click", e => {
    // The Estate's own buttons first: the sheet, the chips, Call. True means it was taken.
    if (PH.face === "estate" && typeof phEstClick === "function" && phEstClick(e.target)) return;
    const b = e.target.closest("button");
    if (!b) return;
    const act = b.dataset.act;
    if (b.dataset.face) phPick(b.dataset.face);
    else if (b.dataset.tab) phShow(b.dataset.tab);
    else if (act === "call") phCallStart(PH.face);
    else if (act === "end") phCallEnd();
    else if (act === "stop") phInterrupt();
    else if (act === "mute") phMute();
    else if (act === "route") phSetRoute(b.dataset.route);
    else if (act === "keys") phShow("chat");
    else if (act === "peer-jump") phEl("ph-peer-scr").querySelector("[data-jump]")?.scrollIntoView({block: "start"});
    else if (act === "bd-open" || act === "bd-list") phBuildsAct(act, Number(b.dataset.id));   // decision 0232
    else if (act && phPeerAct(b)){ /* a peer page's own button */ }   // it used to take every act, so Next and Approve did nothing
    else if (act === "next") phNext();
    else if (act === "expand") phExpand();
    else if (act === "open-ask") phOpenAsk(Number(b.dataset.id));
    else if (act === "shelve") phShelve(Number(b.dataset.id));
    else if (act === "forget"){ localStorage.removeItem(PH_STORE); phLock("Key forgotten on this phone."); }
    else if (act === "approve" || act === "decline") phVerdict(Number(b.dataset.id), act);
  });
  phEl("ph-card").addEventListener("click", e => {
    if (e.target.closest("button, a, summary") || phEl("ph-card").classList.contains("ph-dragging")) return;
    if (PH.face === "fox") phExpand();
    else if (phEl("ph-card").dataset.id) phOpenAsk(Number(phEl("ph-card").dataset.id));   // tap an ask to read it all
  });
  document.addEventListener("pointerdown", phSwipePointerDown);
  document.addEventListener("pointermove", phSwipePointerMove);
  document.addEventListener("pointerup", phSwipePointerUp);
  document.addEventListener("pointercancel", phSwipePointerCancel);
  // decision 0267: not passive, so a sideways touchmove can stop iOS scrolling
  document.addEventListener("touchstart", phSwipeTouchStart, {passive: false});
  document.addEventListener("touchmove", phSwipeTouchMove, {passive: false});
  document.addEventListener("touchend", phSwipeTouchEnd, {passive: false});
  document.addEventListener("touchcancel", phSwipeTouchEnd, {passive: false});
  document.addEventListener("click", phSwipeClick, true);
  document.addEventListener("visibilitychange", () => {
    phLoop();   // a hidden tab draws nothing
    if (!document.hidden && phKey()){
      phLoadApprovals(); phHome();
      if (PH.face === "estate") phEstateOpen();
    }
  });
  window.addEventListener("resize", phRepaint);
  // iOS: the keyboard shrinks the visual viewport, not 100dvh, and Safari
  // scrolls the page to show the input, so the thread above it went off
  // screen (Mr Nair, 2026-12-10). The app is sized to what is visible, and
  // the newest message is kept just above the input.
  if (window.visualViewport){
    const fit = () => {
      const vv = window.visualViewport;
      document.documentElement.style.setProperty("--ph-vvh", `${Math.round(vv.height)}px`);
      window.scrollTo(0, 0);
      for (const id of ["ph-thread", "ph-fox-log", "ph-peer-log"]){ const log = phEl(id); log.scrollTop = log.scrollHeight; }
    };
    window.visualViewport.addEventListener("resize", fit);
    window.visualViewport.addEventListener("scroll", fit);
    fit();
  }
  phStart();
});
