# 0093: The Estate, step 7 of 7: Settings

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Settings is the seventh tab of the Estate, inside the step 1 shell (decision 0086). Left: the section list, recent changes, records. Centre: the models table (work, model, why), paid by (plan or API, daily limit, builders at once, roll back), what they may do. Right: voices, quiet hours, services, phone, the master switch. Every figure is read from the code's own constants, the environment, the home or the trace, or its element is hidden. A setting that writes goes through the route that writes it today, on the owner's own click.

Files: `estate/ops/switchboard.py` (new, the data), `estate/ops/static/views/switchboard.js` and `switchboard.css` (new, the page), `estate/ops/dashboard.py` (one read route, and one line in four write routes that notes the change), `estate/ops/static/index.html`, `js/main.js` and `views/kit.js` (the tab, the rail, the title, the self-drawn list), the evals `test_switchboard_data.py`, `test_switchboard_page.py`, `test_switchboard_wiring.py` (new) and the route, design and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the three new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Settings tab opens the new page at `#switchboard`, and Models, Connections and Behaviour are still reachable from the rail.

Slices (built with the build tree, decision 0085): `switchboard-data`, `switchboard-page`. The wiring (routes, `index.html`, pins) and the docs are done by Fox after the slices merge, because they join the two.

## Chosen

- **One page, one route, one module: `switchboard`.** `GET /api/switchboard`, `estate/ops/switchboard.py`, script names `swb` or `SWB`, classes `sb-`. `settings` is already the name of the old Behaviour page, its hash, `settings_api.py` and `POST /api/settings`.
- **The new page takes a new address, `#switchboard`, and the old pages keep theirs.** As Traces and Memory did (decisions 0089, 0092). `#settings` is linked from `graph.js`, `views.js`, the README and bookmarks. The Settings tab now points at `#switchboard`; Models, Connections and Behaviour stay on the rail under the tab. Nothing is dropped.
- **The page writes only through routes that exist, on his click.** Move a class of write up or down: `POST /api/ladder {klass, rung}`, with the ladder's own refusals shown. Switch between the plan and the API: `POST /api/route {route}`, a click being his own confirmed choice as on the Models page. Stop everything: `POST /api/chat/stop` once for Alfred and once for Fox, after a second press to confirm. Nothing on the page changes a model, a voice, a service or a phone key: those rows are read-only and link to the page that owns them.
- **One new thing is stored: the list of changes.** No record of a settings change existed. `switchboard.note_change(home, what)` appends one line to `settings-changes.jsonl` in the home, and the four write routes of the dashboard (`/api/ladder`, `/api/route`, `/api/settings`, `/api/pin`) call it when a change succeeded. The line holds the time, a sentence built from the route's own arguments (a class and a rung, a route name, a switch name, a model id) and `by: "you"`. It never holds message text. The panel is hidden until the first change.
- **One owner for a shared figure.** The daily limit and today's tokens come from `pricing.daily_limit` and `pricing.daily_tokens`, as Command reads them; the ladder from `ladder.panel`; the models from `settings_api.settings_info`, `model_router.TABLE`, `model_router.call_model`, `jobs` and `tree.SIZES`; services from `services.load` and `services.is_up`; phone keys from `phone.listing`; Fox's voice from `fox_voice.status`.
- **Honest words where the mockup's are not true here.** "Stop everything" stops the running turn of each agent at its next event; a stopped build is marked cancelled on the job board, it is not held. The copy says so. "Allowed" and "ask me" are the ladder's rungs: earned reads "allowed", ask reads "ask me", and draft, read and off read as themselves.

### The answer's shape

```
GET /api/switchboard
{"now": iso,
 "changes": null | [{"ts": iso, "what": str, "by": str}],      newest first, at most 5; null with no file or no line
 "records": null | {"total_bytes": int,
                    "rows": [{"key": "memory"|"library"|"logbook"|"record"|"backups", "label", "bytes": int}]},
                                                               only what exists on disk; null when none does
 "models":  null | {"routing": "shadow"|"on"|"off",
                    "rows": [{"agent": "alfred"|"fox", "work": str, "model": str, "why": str}],
                    "retry": [str]},                           tree.LADDER, weakest first
 "paid":    null | {"route": "plan"|"api", "plan_available": bool,
                    "limit": int|null, "tokens_today": int|null,
                    "builders": int,
                    "supervisor": null | {"ts": iso|null, "event": str}},   the supervisor's newest log line
 "may":     null | {"enabled": bool, "rungs": [str], "after": int, "over_days": int,
                    "classes": [{"klass", "label", "covers", "capped": str, "rung": str,
                                 "count": int, "days": int, "proposed": bool}]},
 "voices":  null | {"alfred": null | {"voice": str}, "fox": null | {"ready": bool, "chosen": str|null}},
 "quiet":   null,                                              no setting exists (see below)
 "services": null | {"running": int, "rows": [{"key", "label", "on": bool|null}]},
 "phone":   null | {"linked": bool, "keys": [{"name": str, "added": iso|null}]},
 "master":  {"alfred": {"running": bool}, "fox": {"running": bool}}
}
```

A panel is `null` when its source cannot be read and the page hides it; a field that is `null` is left out with its label. The section list on the left names only the panels drawn.

## Why

Reading on demand keeps the protected loop untouched and needs no migration. Every write on the page is a call the dashboard already answers and already guards (the ladder refuses an unearned promotion; the route switch checks the plan is there), so this step adds no new power, only a second place to use it. A separate address leaves every link to `#settings`, `#models` and `#connections` as it was. The change list is the smallest store that makes "recent changes" true: one appended line per successful write, no schema.

## Second choice

Give the new page `#settings` and move Behaviour to `#behaviour`. It keeps the tab's address the obvious one. It lost because `#settings` is named in other scripts, the README and the demo checklist, and moving it is a wider change with nothing the owner would see.

For recent changes, reading them back from the trace was weighed: the ladder, the route switch and the toggles do not write a trace event, so it would mean adding four event kinds and their interchange stations, against one appended line.

## What is hidden for want of a source

- **Quiet hours.** The house has no quiet hours setting: `phone.QUIET_HOURS` is a fixed band for the phone's dial, and the scheduler holds nothing overnight. The panel is not drawn. A real setting is a behaviour change to the scheduler and is left for his decision.
- "Roll back by itself if checks fail" as a switch: the supervisor always rolls back a failed smoke check and has no switch. The row shows the supervisor's newest log line when there is one, else nothing.
- "Speak replies on calls", "Let alarms through", "Reached over your private network" and "Face ID before an approval": no setting or readable state on the Mac side. Not drawn.
- A voice's description ("older British butler"): only the configured voice name is shown.
- "Earned trust starts" as a date: the ladder keeps counts and days per class, which are shown per row.
- A model's "why" is the rule in the code that picks it (the size table, the call knob, the slice size), written as copy beside the constant; no figure is invented.
- Changes made outside the dashboard (by hand in `.env`, by Alfred's `switch_route` tool, by `alfred phone add`) are not in the change list.
