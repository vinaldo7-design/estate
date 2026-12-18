# 0088: The Estate, step 2 of 7: Command, the landing page

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Command is the Estate's landing page, inside the step 1 shell (decision 0086). Three columns: on the left the 3D Estate with each agent's real position, Waiting for you, and tokens and cost today; in the centre the channel, one log for the owner, Alfred and Fox, with a command line that shows who will receive the message before it is sent; on the right tokens by hour, Fox's pipeline, Alfred's desk, the next 24 hours and the Studio. Every figure is read from the trace, the job board, the approvals queue or the machine, or the element is hidden.

Files: `estate/ops/command.py` (new, the data), `estate/ops/static/views/command.js`, `command-estate.js` and `command.css` (new, the page), `estate/ops/dashboard.py` (one route), `estate/ops/static/index.html`, `estate/ops/static/views/estate.js`, the evals `test_command_data.py`, `test_command_estate.py`, `test_command_page.py` (new) and the route, header and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the three new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Command tab opens `#command` and the page opens there, and every old page under the Command tab is still reachable from the rail.

Slices (built with the build tree, decision 0085): the data, the 3D Estate, the page. The wiring (route, `index.html`, pins) and the docs are done by Fox after the slices merge, because they join the three.

## Chosen

- **One read, one route.** `GET /api/command` answers with everything the page shows, built by `estate/ops/command.py` from stores that already exist. Each panel is one key of the answer, and a key is `null` when its source cannot be read: the page hides that panel. Inside a panel, a field that is not known is `null` and its element is hidden.
- **Rooms are computed from the trace, not written into it.** `room_of(event, agent)` maps every trace event type to a room by the spec's table (routing to the Front door, context assembly to the Briefing room, a memory read or write to the Strongroom, Alfred's model and tool calls to the Office, consolidation to the Sorting room, Fox's planning to the Drafting room, his build and subagents to the Workshop, tests and review to the Inspection bay, lessons, recipes and journal to the Library, an approval asked to Your in-tray, merge and restart to the Master switch). The tag is added when the trace is read, so every step already on disk has a room and the loop is not modified. The front door, the in-tray and the master switch are corridor places: Command's drawing has the in-tray; a dot whose step is at another corridor place stands in the corridor.
- **An agent's position is his newest step's room.** While his turn is open the dot is in the room of his newest event; when it is closed he is at rest in his home room (Alfred the Office, Fox the Workshop) and the room does not light. The trail is the last four distinct rooms of his newest turn.
- **The routing reason is derived, with the rules in one place.** The server holds the rules (a name at the start, then keywords, then whoever he spoke to last; since 0174 a name at the start, else Alfred) and sends them in the answer, so the command line's chip and the log use the same list. The reason on an old line is worked out again from its text and the agent who received it; when the rules would have chosen the other agent, the line says "your pick". Nothing new is stored.
- **The model on a reply is the trace's.** Each agent reply carries the model of its turn's last loop call, as the top bar does (decision 0086). A reply with no recorded call has no tag.
- **The channel sends through the door that exists.** The command line posts through the same chat path the dock uses, with the agent the chip shows. Approve and Decline post to the approvals routes that exist.
- **The Studio is read with the standard library.** Processor load, memory and storage come from `os` and `shutil` (and `vm_stat` or `/proc/meminfo` where present); a figure that cannot be read is hidden. No new dependency.
- **Old pages.** Approvals, Gateway, Inbox, Nudges and Lucius Fox stay on the rail under the Command tab, below a new Command link. None is dropped in this step.
- **The dock steps aside on Command.** The chat dock is hidden on `#command` only, and the channel sends through it. The rail stays, so the centre column is narrower than the mockup's until the rail is collapsed.
- **What is hidden for want of a source.** Quiet hours (no setting holds them), the daily limit when `ALFRED_DAILY_TOKENS` is not set, "about N min left" on a job (the job board counts steps taken, not planned), and the Studio's memory bar where neither `vm_stat` nor `/proc/meminfo` answers.

## Why

Computing the room on read keeps the protected loop untouched and gives every past turn a room at once; writing a room into each trace line would need a change in every emitter and would leave old turns with none. One route keeps the page to one poll, and a `null` per panel makes "real or hidden" a property of the data the evals can check, not a habit of the script.

## Second choice

Write a `room` field into each trace line where it is emitted. It lost because the emitters are spread over the loop, the plan route and Fox's turn, two of them protected, and the mapping would then live in many files.

For the routing reason, storing the chip's reason with each message was weighed. It lost for this step: it needs a new column and a change to the chat route, and the derived reason is the same for every line the rules chose.
