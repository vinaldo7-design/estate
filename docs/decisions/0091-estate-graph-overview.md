# 0091: The Estate, step 5 of 7: Graph and Overview

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Graph and Overview are the fifth and sixth tabs of the Estate, inside the step 1 shell (decision 0086). Graph is the wiring diagram: You, the Front door, Alfred's wing, Fox's wing and the shared corridor, with lines that move the way data moves and carry today's counts, each store of the Strongroom and the Library with its count, and on the right flow today, the memory check split, the three walls and memory health. Overview is the room list (13 rooms in three groups, with who is in each) and the Estate today on the left, the large 3D Estate in the centre, and on the right the selected room, today through the rooms (visits and time inside) and how work moves. Every figure is read from the trace, `state.db`, `self.db`, `approvals.db` or the repository's own record, or its element is hidden.

Files: `estate/ops/wiring.py` and `estate/ops/rooms.py` (new, the data), `estate/ops/static/views/wiring.js`, `wiring.css`, `rooms.js`, `rooms-estate.js` and `rooms.css` (new, the pages), `estate/ops/dashboard.py` (two routes), `estate/ops/static/index.html`, `js/views.js` and `js/main.js` (the old pages move), `views/kit.js`, the evals `test_wiring_data.py`, `test_wiring_page.py`, `test_rooms_data.py`, `test_rooms_page.py`, `test_graph_overview_wiring.py` (new) and the route and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the five new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Graph tab opens the new page at `#graph` and the Overview tab the new page at `#overview`, and both old pages are still reachable from the rail.

Slices (built with the build tree, decision 0085): `wiring-data`, `rooms-data`, `wiring-page`, `rooms-page`. The wiring (routes, `index.html`, the old pages' move, pins) and the docs are done by Fox after the slices merge, because they join the four.

## Chosen

- **Two pages, two routes, two modules, named after what they draw.** Graph is `wiring` in the code: `GET /api/wiring`, `estate/ops/wiring.py`, script names `wir` or `WIR`, classes `wr-`. Overview is `rooms`: `GET /api/rooms`, `estate/ops/rooms.py`, script names `rms` or `RMS`, classes `rm-`. `graph` and `overview` are already the names of the graph workflows and of the old page, so new files with those names would mislead.
- **The addresses stay `#graph` and `#overview`.** `VIEWS.graph` and `VIEWS.overview` are now the new pages, so the tabs, the rail links and the default page for an unknown address keep working.
- **Both old pages stay, at new addresses.** The old Overview (the harness diagram with the live numbers on its wires, the usage meter and the graph panel) becomes Harness at `#harness`, on the rail under the Overview tab. The old Graph (the graph workflows, their run panel, the self-memory cluster and the graph turns) becomes Workflows at `#workflows`, on the rail under the Graph tab beside Interchange, and keeps the rail's count of graph turns. Nothing is dropped in this step.
- **Nothing new is stored.** Both answers are worked out on read, with every database opened read-only. A panel is `null` when its source cannot be read and the page hides it; a field that is not known is `null` and its element is hidden.
- **Rooms come from the one mapping.** Visits and time per room are counted from today's trace with `command.room_of`, so Command, Traces, Builds and Overview agree. A visit is an unbroken run of one turn's steps in one room; its time runs from the run's first step to the first step of the next run (the turn's last step for the last run).
- **One owner for a shared figure.** Jobs today, asks today and merges today appear on both pages. `wiring._counts` works them out and `rooms.py` calls it, so the pages cannot disagree. A visit whose trace times cannot be read adds no time, and a room with no readable visit sends `null` for its time, never 0.
- **The large Estate is its own drawing module.** `views/rooms-estate.js` draws the Overview canvas: the eight rooms, the Workshop copy, the corridor boxes (Job board, Logbook, Master switch), the in-tray, the dots, trails and sparks, and the picked room lit. It takes the same `estate` object as the Command canvas and reuses `cmdEstPlaceLabels` so no two labels overlap. Red is used only for the two dots.
- **Memory health is the memory job's function, unchanged.** `wiring.py` calls `memory_health.memory_health(home)` and sends its answer as it is.
- **The descriptions of rooms and the three walls are copy, kept in the page scripts.** They say how the house is built, not what happened today, so they are not figures. Every number beside them comes from the server.

### The answers' shapes

```
GET /api/wiring
{"now": iso,
 "flow":   null | {"messages": int,          turns today that the owner started
                   "turns": int,             every turn today
                   "to_alfred": int, "to_fox": int,       today's turns by agent
                   "alfred_asked_fox": int},              pass_to_fox calls today
                                             null when there is no trace to read
 "gate":   null | {"looked": int, "skipped": int},        today's memory check; null when it never ran today
 "counts": {"asked": int|null,               approvals asked today
            "waiting": int|null,             approvals waiting now
            "merge_asks": int|null,          merge cards asked today
            "merges": int|null,              merge cards approved today
            "jobs_today": int|null, "queued": int|null,   the job board
            "chats_saved": int|null,         chat lines kept today
            "fox_tools": int|null},          Fox's tool calls today
 "stores": {"alfred": {"who": int|null, "facts": int|null, "events": int|null, "skills": int|null},
            "fox":    {"lessons": int|null, "recipes": int|null, "decisions": int|null, "journal": int|null}},
 "health": null | {"facts": {"sourced", "total"}, "replaced", "unused_30d",
                   "lessons": {"with_job", "total"}, "recipes": {"with_job", "total"},
                   "waiting": {"facts", "lessons", "total"}}     null when neither database exists
}

GET /api/rooms
{"now": iso,
 "estate": null | {"rooms": [{"name", "wing", "idle"}], "agents": {"alfred": WHERE, "fox": WHERE},
                   "sparks": [...], "waiting": int|null},        the object /api/command sends
 "rooms":  [{"name", "group": "alfred"|"corridor"|"fox",
             "who": ["alfred"|"fox"],                            who is in it now
             "facts": [{"k", "v"}],                              0 to 3 real lines, ready to show
             "visits": int|null, "seconds": float|null}],        13, in the page's order
 "today":  null | {"turns": int|null, "jobs": int|null, "asked": int|null,
                   "up_since": iso|null,
                   "records": null | {"tables": int, "bytes": int}}
}
```

## Why

Reading on demand keeps the protected loop untouched and gives every past day's trace its rooms at once. Counting visits from `command.room_of` means the fifth "data needed" item of the spec (visits and time per room per day) is met without a new column or a new write. Keeping the addresses means every link and bookmark already points at the new pages; the old ones cost two rail links. A separate module for the large canvas leaves the Command canvas, which shipped and is on screen all day, exactly as it is.

## Second choice

Give `command-estate.js` a size and a room plan as arguments and mount it twice. It is less code, and it lost for this step: the Command canvas keeps one module-level state (its glides, its seen sparks, its frame), so two mounts need that state split, which is a rewrite of a file that works, under a slice that could not be tested in a browser overnight. It is the right refactor once both canvases have been looked at; it is listed as a follow-up.

For the old pages, dropping the old Graph was weighed, since Interchange already draws the harness as used. It lost because the old page is the only place that runs a graph workflow by hand and shows the graph turns.

## What is hidden for want of a source

- The Workshop copy has no trace room: tests are placed in the Inspection bay by `command.room_of`. Its box is drawn and it is in the room list, with no visits, no time and nobody in it, and with the number of worktrees in use only if the pool can say so read-only.
- Job board and Logbook are corridor boxes no step happens in: no visits or time. They show today's jobs and today's turns.
- The in-tray's "41 min wait": visits are the approvals asked today; the time waited is not shown.
- "Fox reads it with names masked", "merges, then restarts when idle" and the other sentences on the diagram are copy about how the house is built and stay as copy.
- "Master switch, state on": no read-only source says so. The room shows today's merges.
- The mockup's "1 file" for Who you are is shown only if the file exists.
