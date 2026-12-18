// estate dashboard: call mode. Press Call once and talk, like a phone call.
// The mic stays open; the page hears when you start and go quiet (a level
// check on the audio), and while you talk sends a piece every 320 ms to the
// local Parakeet (/api/voice/stream), which keeps the running transcript and
// asks Smart Turn whether you have finished once you have been quiet 200 ms
// (decision 0048). The finished words run as a turn on the voice channel, so
// the reply is short and plain. While he works he says what he is doing (/api/call/narrate,
// or his own words before a tool), then speaks the reply. Talk over him and he
// stops. A write that waits for approval is asked for out loud, and a spoken
// yes or no settles it (/api/call/verdict). Loaded before main.js, which owns
// encodeWAV, speakReply, stopVoice and micHint.
let callOn = false, callCtx = null, callStream = null, callNode = null;
let callSpeech = [], callPre = [], callHeard = 0, callQuiet = 0, callFloor = 0.004;
let callAck = null, callBusy = false, callSpeaking = false, callQueue = [], callSay = [], callSaying = false;
let callAsk = null, callAsked = new Set(), callFresh = new Set(), callSince = 0, callCut = false;
// Decision 0046: the reply is spoken a sentence at a time AS it streams.
// callBuf holds streamed text not yet spoken, callTold says some was, and
// callHushed stops the rest of a turn once you have talked over him.
let callBuf = "", callTold = false, callStepTold = false, callHushed = false;
const CALL_CHUNK = 4096;          // samples per level check (~90 ms at 44.1 kHz)
const CALL_MIN_MS = 350;          // shorter than this is a cough, not a sentence
// Decision 0048: the same numbers as estate/gateway/hearing.py.
const CALL_PIECE_MS = 320;        // audio sent to Parakeet at a time
const CALL_ASK_MS = 200;          // quiet before Smart Turn is asked
const CALL_CAP_MS = 2500;         // quiet that ends your turn whatever it says
const CALL_CONFIRM_MS = 1000;     // Smart Turn is asked again here, where its usual bar applies (decision 0069)
const CALL_LOST_MS = 3000;        // the server never answered: end it here
let callId = "", callUtt = 0, callGather = [], callGathered = 0, callLine = Promise.resolve();
// Decision 0074: who the call is with. Every turn and every spoken line names
// it; "put me through to Fox" changes it mid-call. Donna ("oracle") and Gordon
// are called from their command centres (decision 0206); until their voices
// are wired, the speech route refuses them and the call shows the words.
let callAgent = "alfred";
const CALL_AGENTS = ["alfred", "fox", "oracle", "gordon"];
const CALL_HELLO = {alfred: "I'm listening, sir.", fox: "Fox here, Mr Nair.",
  oracle: "Donna here, Vinny.", gordon: "Gordon. Go ahead, Vinay."};

async function toggleCall(){ callOn ? endCall() : await startCall(); }

async function startCall(agent){
  callAgent = CALL_AGENTS.includes(agent) ? agent : "alfred";
  const btn = document.getElementById("call");
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia){
    micHint("a call needs a normal browser tab at localhost:7777"); return;
  }
  try {
    // Echo cancellation keeps his own voice from the speakers out of the mic,
    // which is what lets you talk over him without him hearing himself.
    callStream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true,
      noiseSuppression: true, autoGainControl: true}});
  } catch(e){ micHint("mic blocked: allow the microphone for this tab, then try again"); return; }
  callCtx = new (window.AudioContext || window.webkitAudioContext)();
  const src = callCtx.createMediaStreamSource(callStream);
  callNode = callCtx.createScriptProcessor(CALL_CHUNK, 1, 1);
  callNode.onaudioprocess = e => callChunk(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(callNode); callNode.connect(callCtx.destination);
  callOn = true; callSpeech = []; callPre = []; callHeard = 0; callQuiet = 0;
  callAsk = null; callQueue = []; callSay = []; callGather = []; callGathered = 0;
  callId = "call-" + Date.now(); callUtt = 0; callLine = Promise.resolve();
  // Load Parakeet and Smart Turn now; without the voice extra, say so and stop.
  let warm = null; try { warm = await postJSON("/api/voice/stream", {warm: true}); } catch(e){}
  if (warm && warm.off){ endCall(); micHint(warm.error); return; }
  callSince = await callLatestApproval();
  if (btn){ btn.classList.add("live"); btn.title = "On a call: just talk. Click to hang up."; }
  callStatus("listening");
  callSpeak(CALL_HELLO[callAgent]);
  voiceAudio("One moment.").then(b => { callAck = b; });
}

// The server answered "put me through to ..." with `transfer`: the line is
// his now. The handover line stays on screen; the new voice says hello.
function callTransfer(ev){
  callAgent = ev.transfer === "fox" ? "fox" : "alfred";
  callSay = []; callHushed = true; callAck = null;
  callSpeak(ev.greeting || CALL_HELLO[callAgent]);
  voiceAudio("One moment.").then(b => { callAck = b; });
}

function endCall(){
  callOn = false;
  try { callNode.disconnect(); } catch(e){}
  if (callStream) callStream.getTracks().forEach(t => t.stop());
  if (callCtx) callCtx.close();
  callSay = []; stopVoice();
  const btn = document.getElementById("call");
  if (btn){ btn.classList.remove("live"); btn.title = "Call Alfred: talk hands-free, he answers out loud"; }
  callStatus("");
  callAgent = "alfred";
}

// One chunk of mic audio: is someone talking? The floor follows the room's
// quiet level; while he is speaking the bar is raised, so only you talking
// over him (not the echo of his voice) counts.
function callChunk(chunk){
  if (!callOn) return;
  let sum = 0; for (let i = 0; i < chunk.length; i++) sum += chunk[i] * chunk[i];
  const rms = Math.sqrt(sum / chunk.length), ms = 1000 * chunk.length / callCtx.sampleRate;
  const bar = Math.max(0.012, callFloor * 3) * (callSaying ? 2.5 : 1);
  if (!callHeard){
    if (rms < bar) callFloor = 0.95 * callFloor + 0.05 * rms;
    callPre.push(chunk); if (callPre.length > 4) callPre.shift();   // keep the first syllable
    if (rms > bar){
      callHeard = ms; callQuiet = 0; callSpeech = callPre.slice(); callPre = [];
      if (callSaying){ callSay = []; callCut = true; callHushed = true; stopVoice(); }   // you talked over him
      callStatus("hearing you");
    }
    return;
  }
  callSpeech.push(chunk); callHeard += ms; callGather.push(chunk); callGathered += ms;
  const before = callQuiet;
  callQuiet = rms < bar * 0.6 ? callQuiet + ms : 0;
  if (callSendNow(callGathered, before, callQuiet)) callPiece(callQuiet);
  if (callQuiet >= CALL_LOST_MS){                 // the server never said "end"
    const took = callHeard - callQuiet, audio = callSpeech;
    callTurnOver();
    if (took >= CALL_MIN_MS) callUtterance(audio);
  }
}

// Mirrors hearing.send_now: every CALL_PIECE_MS of audio, and at once when
// the quiet first reaches CALL_ASK_MS, CALL_CONFIRM_MS or CALL_CAP_MS.
function callSendNow(gathered, before, now){
  return gathered >= CALL_PIECE_MS || [CALL_ASK_MS, CALL_CONFIRM_MS, CALL_CAP_MS].some(m => before < m && m <= now);
}

// The listening state, cleared for the next thing you say. If you were
// already talking again when the end came back, what you said since the last
// piece starts the next turn instead of being dropped.
function callTurnOver(resumed){
  callUtt++;
  if (resumed && callGather.length){
    callSpeech = callGather.slice(); callHeard = callGathered; callQuiet = 0;
    return;
  }
  callHeard = 0; callQuiet = 0; callSpeech = []; callGather = []; callGathered = 0;
  callStatus(chatRunning ? "working" : "listening");
}

function callB64(blob){
  return new Promise((ok, no) => {
    const fr = new FileReader();
    fr.onload = () => ok(String(fr.result).split(",")[1] || ""); fr.onerror = no;
    fr.readAsDataURL(blob);
  });
}

// One piece to Parakeet, in order behind the last. The server answers with
// the words so far and "listen", "hold" or "end"; on "end" they are your turn.
function callPiece(quiet){
  const chunks = callGather, rate = callCtx.sampleRate, utt = callUtt, busy = !!chatRunning;
  const took = callHeard - quiet;
  callGather = []; callGathered = 0;
  callLine = callLine.then(async () => {
    if (utt !== callUtt || !callOn) return;          // that turn is already over
    const audio = await callB64(encodeWAV(chunks, rate));
    let r; try { r = await postJSON("/api/voice/stream", {call: callId + "-" + utt, audio,
                                                          silence_ms: quiet, busy}); }
    catch(e){ return; }                              // CALL_LOST_MS still ends the turn
    if (utt !== callUtt || !callOn || !r) return;
    if (r.off){ endCall(); micHint(r.error); return; }
    if (r.decision !== "end") return;
    if (r.timing_ms != null) console.info("call: words ready", r.timing_ms, "ms after you went quiet");
    callTurnOver(callHeard > 0 && callQuiet === 0);
    const text = String(r.text || "").trim();
    if (text && took >= CALL_MIN_MS) callHeardText(text);
  });
}

// The fallback when the stream never answered: the whole turn, transcribed at once.
async function callUtterance(chunks){
  const audio = await callB64(encodeWAV(chunks, callCtx.sampleRate));
  let r; try { r = await postJSON("/api/voice", {audio}); } catch(e){ r = {error: String(e)}; }
  if (r && r.off){ endCall(); micHint(r.error); return; }
  const text = (r && r.text || "").trim();
  if (text) callHeardText(text);
}

// What you said, finished: a yes or no to a waiting write, a stop, a queued
// request while he works, or a new turn.
async function callHeardText(text){
  if (!text || !callOn) return;
  // A waiting write was just asked about: a plain yes or no settles it.
  if (callAsk){
    const id = callAsk; let v = null;
    try { v = await postJSON("/api/call/verdict", {id, text}); } catch(e){}
    if (v && v.verb){ callAsk = null; if (v.line) callSpeak(v.line); await callNextAsk(); return; }
  }
  if (chatRunning){
    if (/^\s*(stop|cancel|hang on|wait)\b/i.test(text)){ stopChat(); callSpeak("Stopping."); return; }
    callQueue.push(text); return;   // sent with the rest when the turn ends; no spoken "Noted" each time
  }
  callSend(text);
}

async function callSend(text){
  const input = document.getElementById("dmsg");
  if (!input) return;
  if (callAck) playVoice(callAck);   // ready before you spoke, so it plays at once
  callBuf = ""; callTold = false; callStepTold = false; callHushed = false;
  input.value = text; autogrow(input);
  callStatus("working");
  await sendChat(input);
}

// Streamed text in; out, the finished sentences (ready) and the rest. A
// sentence ends at . ! or ? and a space, or at a line break, so "29.6" is
// not cut. phone.js has the same function as phSpeechCut (decision 0046).
function callSpeechCut(text){
  const s = String(text), m = s.match(/^[\s\S]*(?:[.!?]["')\]]*\s|\n)/);
  return m ? {ready: m[0], rest: s.slice(m[0].length)} : {ready: "", rest: s};
}

// One streamed piece for the call: each finished sentence is spoken at once.
function callTell(text){
  if (!text.trim()) return;
  callTold = true; callStepTold = true;
  if (/^\s*(?:\d+[.)]|[-*+])\s*$/.test(text)) return;   // a bare list marker is not a sentence
  if (!callHushed) callSpeak(text);
}

// What he says while a call turn runs: each sentence as it streams (his plan
// before a tool, or the reply), else the tool's line; the rest of the reply
// when the loop's last call ends, not when the stream closes after memory.
function callWatcher(ev){
  if (!callOn) return;
  if (ev.kind === "done" && ev.transfer){ callTransfer(ev); return; }
  if (ev.kind === "text" && typeof ev.delta === "string"){
    const cut = callSpeechCut(callBuf + ev.delta);
    callBuf = cut.rest;
    callTell(cut.ready);
  } else if (ev.kind === "step" && ev.tool){
    const plan = callBuf; callBuf = "";
    callTell(plan);
    const said = callStepTold; callStepTold = false;
    if (said) return;
    postJSON("/api/call/narrate", {tool: ev.tool}).then(r => { if (r && r.line) callSpeak(r.line); }).catch(() => {});
  } else if (ev.kind === "approval_queued"){
    if (ev.id) callFresh.add(ev.id);   // his reply describes it, so the ask is the question alone (0208)
  } else if (ev.kind === "llm" && ev.stop_reason === "end_turn" && ev.iteration != null){
    const rest = callBuf; callBuf = "";
    callTell(rest);
  } else if (ev.kind === "turn_end"){
    const last = CHAT[CHAT.length - 1], rest = callBuf; callBuf = "";
    const reply = last && last.role === "alfred" ? String(last.reply || "") : "";
    if (callTold || rest.trim()){                    // streamed: only what is left
      callTell(rest);
      if (/^Error\b/.test(reply) && !callHushed) callSpeak(reply);   // an error still gets said
    } else if (!callHushed){
      callSay = [];                                  // the reply replaces any line still waiting
      if (reply) callSpeak(callBeforeNote(reply));
    }
    callTold = false; callStepTold = false;
    callAfterTurn();
  }
}
turnWatchers.push(callWatcher);

// Decision 0069: the approval lines appended under a reply are for the eye;
// the call asks for the yes itself (callNextAsk), so they are never spoken.
// The same cut as phone.js's phBeforeNote.
function callBeforeNote(text){
  const s = String(text ?? ""), at = s.search(/(?:^|\n)[ \t]*(?:Waiting for your approval:|Drafted for you to send yourself:)/);
  return at < 0 ? s : s.slice(0, at);
}

async function callAfterTurn(){
  await callNextAsk();
  if (!callAsk && callQueue.length) callSend(callQueue.splice(0).join(" "));
  else callStatus("listening");
}

// Writes queued since the call began, asked for one at a time.
async function callLatestApproval(){
  try { const d = await (await fetch("/api/approvals")).json();
        return Math.max(0, ...(d.requests || []).map(r => r.id || 0)); } catch(e){ return 0; }
}
async function callNextAsk(){
  if (!callOn || callAsk) return;
  let d; try { d = await (await fetch("/api/approvals")).json(); } catch(e){ return; }
  const next = (d.requests || []).filter(r => r.status === "pending" && r.id > callSince && !callAsked.has(r.id))
                                 .sort((a, b) => a.id - b.id)[0];
  if (!next) return;
  callAsk = next.id; callAsked.add(next.id);
  let r; try { r = await postJSON("/api/call/narrate", {approval: {id: next.id, summary: next.detail || next.summary, tool: next.tool},
                                       fresh: callFresh.has(next.id)}); } catch(e){}
  callSpeak((r && r.line) || "This one needs your yes. Shall I go ahead?");
  callStatus("waiting for your yes");
}

// Lines are spoken in order, a sentence at a time, and the next sentence is
// fetched while this one plays: he starts talking after the first sentence is
// ready (about a second) instead of after the whole reply (five or more).
function callSentences(text){
  const parts = String(text).replace(/\s+/g, " ").match(/[^.!?]+[.!?]+["')\]]*\s*|[^.!?]+$/g) || [];
  const out = [];
  for (const p of parts.map(x => x.trim()).filter(Boolean)){
    if (out.length && out[out.length - 1].length < 40) out[out.length - 1] += " " + p;
    else out.push(p);
  }
  return out;
}
function callSpeak(text){
  if (!text) return;
  callSentences(text).forEach(s => callSay.push(s));
  if (!callSaying){ callCut = false; callDrain(); }
}
// Decision 0069: the first line of a reply is spoken alone, so the first word
// is not delayed; each later request takes two lines when two are waiting,
// which keeps the voice steadier (pitch spread 10.45 Hz against 17.38).
function callTake(say){
  const a = say.shift();
  return say.length ? `${a} ${say.shift()}` : a;
}
async function callDrain(){
  callSaying = true;
  let next = callSay.length ? voiceAudio(callSay.shift()) : null;
  while (callOn && next){
    const blob = await next;
    next = callSay.length ? voiceAudio(callTake(callSay)) : null;   // fetch ahead, two to a request
    if (!callOn) break;
    if (callCut){ callCut = false; break; }   // you talked over him: drop what was fetched
    await playVoice(blob);
    if (callCut){ callCut = false; break; }
    if (!callSay.length && !next) break;
  }
  callSaying = false;
  if (callOn && callSay.length) callDrain();   // lines queued while the last one played
}

function callStatus(state){
  const b = document.getElementById("call");
  if (b) b.dataset.state = state || "";
  const i = document.getElementById("dmsg");
  if (i) i.placeholder = state ? "On a call: " + state : "Message Alfred…";
}
function wireCall(){ const b = document.getElementById("call"); if (b) b.onclick = toggleCall; }
