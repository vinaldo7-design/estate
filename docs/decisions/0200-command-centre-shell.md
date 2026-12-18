# 0200: Each room opens on its command centre, built on one shared shell

Date: 2026-12-11. Written by Claude Code, not Fox. The owner approved the command-centre designs (canvas row 3 of each agent's page, spec `alfred-ui/agent-command-centres-spec.md`) and asked for them built, the Manor and the Wing in one thread and the Library and the Precinct in another.

## Chosen

- **A room's link in the top bar opens its command centre**, `#centre/<room>`; `/estate/<room>` redirects there. "In depth" in its head opens the in-depth page (decision 0145). A room whose centre is not built yet goes straight to its in-depth page, so no link ever lands on an empty page.
- **One shell, four rooms.** `views/centre.js` draws what every room shares: the head (the agent, the room, his line, In depth, Call), the chat with that one agent, and the "When you press Call" frame. A room registers itself with `ctrRoom(room, spec)` and draws the rest from its own script and stylesheet. `estate/ops/centre.py` answers `GET /api/centre/<room>` with the shared frame and imports each room's panels from its own module (`centre_manor.py`, `centre_wing.py`, `centre_library.py`, `centre_precinct.py`), so the two threads never edit the same function.
- **The chat is the dock's own.** Sending goes through `sendChat` with `chatAgentNext` set to the room's agent, so a message streams, stops and resumes like any other turn; the dock is hidden on these pages, as on Command.
- **Call is the existing pipeline.** The Call button runs `startCall(agent)`; the frame shows the agent's animation, a live transcript from the dock's own turns (kept in chat_log like any call), Mute, End call and Switch to typing. In the Manor the page dims under it; in the Wing it takes the chat column and the bench stays half lit.
- **The page is built once and kept**, as Command is, so a typed message, the caret and each scroll survive the 5 s poll.

## Why

One shell keeps the send, stream, stop and call logic in one place for four rooms, and the stores stay the only source of every figure, as on the in-depth pages. Two threads build the rooms at once, so each room's code lives in its own files.

## Second choice

- **A separate page per room with its own copy of the chat and the call.** Faster for the first room, but four copies of the send, stream and call logic would drift; the shell keeps them one.

## Not done

- Calls reach Alfred and Fox only: `call.js` knows those two. Donna's and Gordon's calls are for their thread.
- Attachments in the composer: the chat route takes text only.
