# 0250: a redraft replaces the pending card, and speech never waits behind a card

Date: 2026-12-14. Job 74, from the owner's phone call at 05:22 UTC (approvals 87 to 89).

On that call, the owner asked for a text, and Alfred drafted it as card 88. Then the owner asked for a change, and the redraft was queued as card 89. Alfred said "It replaces the earlier draft", but card 88 stayed pending on the phone until the owner declined it by hand. The spoken reply played only after that decline, about a minute late.

## Chosen

1. **A redraft supersedes.** In `Gate.queue`, a pending `send_imessage` card does the following after its row is saved:
   - It finds every other pending `send_imessage` row that has the same recipient, the same signer (`args["agent"]`) and the same conversation, however long it has waited: the conversation is the only bound (Gordon, third pass, dropped the 30 minute window). The conversation is a new `requests.conversation` column: `<source>:<session id>` for one of Alfred's turns (set in `app.respond`), or `<agent> talk:<session id>` for Lucius's or Donna's talk turn (set in `texting.hook`). A card with no conversation never withdraws another, so the phone and the dashboard never cancel each other's cards. The recipient is the `chat_id` when the card has one, and otherwise the handle normalised as `imessage._handle` does it, or else the name lowercased.
   - Each row it finds is declined with the reason "replaced by request N". `redraft.supersede` (in `estate/runtime/redraft.py`, split out so `approvals.py` stays under the size limit) does this with one conditional UPDATE, `WHERE status = 'pending'`, so a verdict that arrives at the same moment still wins cleanly.
   - The tool text the model reads then says so: "It replaces request M, which is withdrawn." Alfred's chat line can only claim what really happened.
   - The `approval_queued` notify carries `replaced: [M]`, and no new notify kind is added. The phone reloads its cards on it (`phLoadApprovals`). The dashboard's chat stream handler in `render.js` now marks its approvals list stale (`lgStale("approvals")`) and recounts the badge, so the next poll, about half a second later, redraws the list without the old card. A card queued on another channel (a phone call, a talk turn) reaches today's trace, and `apSeenQueued` in `diagram.js` does the same on the 450 ms event poll, so it never waits for the approvals view's 4 second refresh. `texting.hook` passes the talk turn's notify to its Gate, so Lucius's and Donna's redrafts notify the phone and the dashboard too.
   - A withdrawn card is the Estate's decline, not the owner's. `approvals.withdrawn(row)` marks it, and the permission ladder's streaks, Gordon's ladder score and the ledger's decline counts all skip it.
   - Two different texts to one person while the first is still pending also replace: the newest card is the one he is asked about. This is by design.
2. **The phone drops a withdrawn ask.** When the phone's ask (`PHC.ask`) is no longer pending after `phLoadApprovals`, `phDropGoneAsk` clears it and the card closes. A batch ask (an interview's) is left to its own flow. The call then asks about the new card, and the speech queue is never left waiting on a dead card.
3. **Only the reply is spoken.** `speak_reply` passes text through `voice.reply_only` before `_speakable`. This cuts the "Waiting for your approval:" or "Drafted for you to send yourself:" note and any "[tools used: ...]" note. The phone already cut the note itself, and the server now cuts it as well.
4. **The speak request is bounded.** `phSay` now waits at most `PH_SPEAK_WAIT_MS` (20 seconds) for a line's WAV, through `phWithin`. After that, the voice is marked down and the line is shown as text, so the call never sits on "Speaking" with no sound. No code that draws or drops a card touches the line playing, so audio plays while a card shows.
5. **Timing is logged on a call.**
   - The phone marks the turn end (`end_turn` or `done`), sends `since_turn_end_ms` with each speak request, and reports a line starting to play through the same endpoint (`/phone/api/voice/speak` with `{played_ms}` and no text).
   - The server logs `call timing` lines: when the TTS was asked for after the turn end, how long it took, its status, and when the line played. The client's numbers are logged as integers only, never as raw text.
   - The next slow line will be measured, not guessed.

## Why

- **The cause of the hang, found by elimination in the code.** A suspended iOS AudioContext cannot be it. `phPlay` waits at most `PH_RESUME_MS` (500 ms) for `resume()` and at most `PH_DECODE_MS` for decoding, and then falls to `phUnheard`, which shows the line. So a hang longer than a second means `phSay` never reached `phPlay`. It was awaiting the speak request, the one wait in a line with no bound. On the Mac, that request can be held behind `SPEECH_LOCK` while another line is made, by the TTS call's own 120 second timeout, or by a cold start of the voice service. When the owner declined card 88, the turn's work ended, the lock freed and the held request answered, which is why the reply played only then. The server's 200s in the log are consistent with this: they mark when each request finished, not when it was asked for.
- No turn holds until a verdict: `Gate.queue` saves the row, notifies and returns the queued text at once (`approvals.py` 563 to 567), and the loop goes on to the reply. The only server hold on a line is `SPEECH_LOCK` around the TTS call (`voice.py` 236 to 238), which makes the speak requests one at a time.
- Left open, because `phone.js` is held by job 56: when the server holds a line past 20 seconds the line is shown as text, not played late; and `phTiming` and `phPlayed` time a line only after `PHC.turnEnd` is set (`phone.js` 869, 899, 923, 1104 to 1111), so a line spoken mid-turn is not timed yet.
- Bounding the request ends the hang whatever holds the server. The timing log (`since_turn_end_ms`, the TTS time and `played_ms`) will show which of the three holds it next time.
- Withdrawing the old card also removes the stale ask, so the call moves on to the new card.
- Filtering on the conversation keeps a redraft from cancelling a card the owner is reading in another channel.
- Superseding on the server, not in the model's prompt, makes the chat line true whatever the model says.

## Second choice

Edit the pending card in place, keeping its id. This was rejected because it is not clean:
- The model and the phone's ask flow both key on a fresh id.
- The summary and the said quote belong to the first request.
- A verdict could land on the old body while the new one is written.

## Amended 15 Dec: parts in one turn are not redrafts

A card queued in the same turn as an earlier card to the same person is a part of one message, such as a report too long for one text. It no longer withdraws that card. Each part keeps its own card, and the tool text says which cards it sits beside. A card queued in a later turn still replaces any pending card to the same person in the same conversation. The owner asked for this on 15 Dec. The night before, requests 126 to 128 withdrew each other and left him only the last part.
