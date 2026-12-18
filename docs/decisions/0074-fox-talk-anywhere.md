# 0074: Talk to Fox anywhere, in his own voice, on his own page

Date: 2026-12-10. Status: built, waiting for the owner's review. Phase 3 of
the Fox plan (`.workshop-input/fox-plan.txt`, "Talk to Fox anywhere, in his
own voice"), approved by the owner on 2026-12-10. Phase 2 (two lanes) is not
built yet, so Fox still runs under the dashboard's one `agent_lock`.

## The task

Mr Nair reaches Fox by name on every door: the dashboard, the phone, the
share sheet and a call. The call screen has a picker (Alfred or Fox), and
"put me through to Fox" hands the line over mid-call. Fox's chats are kept in
his own history, and his talk turns read it. He speaks in a voice cloned from
the owner's own impression, never an actor's clip. Fox has his own page on
the dashboard and on the phone, to chat with him and call him.

Files: `estate/runtime/agents.py` (the route), `estate/runtime/fox.py` (his
talk turn and his history), `estate/runtime/fox_voice.py` (new: the marker,
the two reference variants, the blind A/B and the pick),
`estate/ops/dashboard.py` (the routing everywhere, speak per voice, his
routes), `estate/ops/phone.py` (the phone's pass-through), `estate/gateway/call.py`
(his greeting and the handover lines), the dashboard's `js/call.js`,
`js/main.js`, `js/render.js`, the new `views/fox.js` and `views/fox.css`,
`design/tokens.css` (his gradient), `index.html`, and the phone's
`index.html`, `phone.js` and `phone.css`.

Done means:
- One function, `agents.route(message, picked)`, decides who answers, on
  every door. A deterministic table pins it.
- A call turn to Fox is a talk turn: his persona, a short note on how to talk,
  and his own recent history, with no tools. A typed message to Fox is a build
  turn, as before.
- "Put me through to Fox" (or back to Alfred) on a call switches who answers
  and whose voice speaks, and runs no turn.
- Each speech request names its voice. Fox's voice is refused unless the
  clip's folder holds `RECORDED_BY_OWNER.txt`.
- Two reference variants (the first half of the clip and the whole clip, each
  with its transcript) and a blind A/B of one reply, with the key in a
  separate file. The owner picks by ear on Fox's page.
- Fox's page renders on the dashboard and the phone, from tokens only.

## Chosen

- **The route.** `agents.route(message, picked="")` returns the agent, the
  text and whether it was a handover. A handover phrase ("put me through to
  Fox", "transfer me back to Alfred") wins. Then the name rule of decision
  0072. Then the picked agent (his page, or the call picker's Fox). Anything
  else is Alfred's. `chat_stream` calls it for every source, not only the
  dashboard's typed door.
- **Shared text.** A shared text is someone else's words, so its first word
  never routes it. It reaches Fox only when the Shortcut names him
  (`agent: "fox"`), and then as a talk turn with no tools: untrusted text never
  sits beside his file tools.
- **Talk turns.** `fox.talk` runs on the plan route with his persona, a talk
  note and his last twelve chat rows (source `fox`), no tools, no worktree
  claim and two iterations at most. The rows are logged as his, so the next
  talk turn reads them. Build turns are unchanged and still start fresh: a
  brief is the whole of a job.
- **The voice.** `fox_voice.env_for(voice, home, env)` gives the speech
  request the clip of the voice it names. Alfred's is his existing
  `ALFRED_VOICE_REF`, unchanged. Fox's is `<home>/agents/fox/voice/ref.wav`
  with `ref.txt`, and is refused unless that folder holds the marker.
  `make_variants` converts the owner's mp3 with macOS's own `afconvert`,
  cuts the half at the quietest frame near the middle so no word is split,
  and transcribes each with the local Parakeet. `make_ab` says one reply with
  each variant on decision 0069's steady path (the first sentence alone, then
  pairs, each levelled, temperature 0.15) into `voice-ab/A.wav` and `B.wav`,
  and writes which is which to `voice-ab-key.json` beside the folder, not in
  it. The page plays A and B and its Pick button copies the chosen clip to
  `ref.wav`. Nothing reveals the key on the page until he has picked.
- **The call.** The dashboard's call and the phone's call carry the agent
  they are with. The server answers a handover with `transfer` and the new
  agent's greeting; the page switches its agent and speaks the greeting in
  the new voice. Every speech request carries `voice`.
- **The page.** `views/fox.js` and `views/fox.css` (`fx-` classes) show his
  history, a box that sends to him, Call Fox, and the voice A/B. His gradient
  is a token, `--fox-plate`, mixed from the red, ink and black already in the
  palette. The phone gets a Fox tab with the same parts.

## Why

- One routing function means one table to test, and no door can drift.
- A talk turn with no tools answers in seconds, which a call needs, and keeps
  the build turn's lean, history-free prompt as decision 0070 measured it.
- The marker is a file the owner places by hand, so no code path can make an
  actor's clip look like his own.
- Cutting at a quiet frame keeps each variant's transcript true to its audio,
  which the clone needs.
- Naming the voice in the request, not in a global, lets one speech server
  serve whichever agent holds the call.

## Second choice

- **Route a call turn as a build turn.** One kind of Fox turn, fewer moving
  parts. It lost because a build holds the worktree lock and runs for minutes;
  on a call that is dead air.
- **Send the voice name to the MLX server** in the body, as OpenAI's
  `voice` field. It lost because the Qwen3-TTS base model clones from
  `ref_audio`, and an unknown speaker name may be refused or ignored; the clip
  is the voice, so the request carries the clip.
- **A separate phone app for Fox.** Clear, but two installs; a tab is enough.

## Review

The reviewer subagent found no serious bugs. Three of its points changed the
code: a typed "put me through to Fox" is an ordinary message, since only a
call can be handed over; an earlier shared text in his history is replaced by
a placeholder in the talk prompt, so someone else's words never reach his
system prompt; and each history row is cut at 600 characters.

## Left for later

- A handover returns before the door's once-per-message record, so a resumed
  stream for a handover key gets the "stopped reaching the page" notice. Rare:
  only when the stream stalls.
- On a call with Fox, "Alfred, ..." stays with Fox; "put me back through to
  Alfred" is the way back.

- Phase 2's two lanes: while Fox builds, a call to him waits on the shared
  lock, as Alfred's does.
- The variants' transcripts come from Parakeet; the owner can correct them in
  `ref-half.txt` and `ref-whole.txt` before he picks.
- Making the variants needs `afconvert`, which only macOS has.
