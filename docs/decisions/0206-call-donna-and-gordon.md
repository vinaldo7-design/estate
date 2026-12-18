# 0206: Donna and Gordon can be called from their command centres

Date: 2026-12-11. Written by Claude Code, not Fox. Part of the command centres the owner approved on 11 Dec ("each agent's command centre", spec agent-command-centres-spec.md): "the phone animation appears ONLY when Call is pressed, using the existing call pipeline and voices".

## Chosen

- **`startCall(agent)` in `js/call.js` takes "oracle" (Donna) and "gordon" as well as "alfred" and "fox".** The list is `CALL_AGENTS`; anything else is still Alfred. Each has a hello line in `CALL_HELLO`.
- **No new route.** A call turn already carries `agent`, and `agents.route` already sends a picked peer his own talk turn (decision 0141's talk by name), so the turn and its transcript land in that agent's chat.
- **Their voices are not faked.** `/api/voice/speak` refuses a voice it does not have (`fox_voice.env_for`), so until Donna's and Gordon's clips are wired the call shows the words and the hint says why. Alfred's voice is never used for them.

## Why

The shell's Call button (decision 0200) calls `startCall(d.agent)`. Without this, a call from the Library or the Precinct would silently become a call with Alfred.

## Second choice

- **Speak them in Alfred's voice until theirs exist.** Rejected: a voice that is not theirs misleads, and the owner chose each voice himself.
