# 0090: The Estate, step 4 of 7: Builds

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Builds is the second tab of the Estate, inside the step 1 shell (decision 0086). Three columns, 380, flexible and 372 at 1440 x 900. Left: the job board grouped Needs you, Building, Queued, Shipped today and Rolled back; this week's figures (shipped, rolled back, passed first time, jobs per day, the typical time from ask to live); the builders. Centre, for the selected job: its contract (Must, Must not, Done when), its steps with room, model, time and state, the workshop log and the files changed. Right: the checks, the build tree slice by slice, the recipe in use, the size of the change, the cost of the job, the last full test run and Approve merge. Every figure is read from the job board, the slices, the trace, the usage ledger, the approvals queue or the scoreboard, or its element is hidden.

Files: `estate/ops/buildboard.py` (new, the data), `estate/ops/static/views/buildboard.js` and `buildboard.css` (new, the page), `estate/ops/static/views/builds.js` (the old page becomes the Job table), `estate/ops/dashboard.py` (one route), `estate/ops/static/index.html`, the evals `test_buildboard_data.py`, `test_buildboard_page.py`, `test_buildboard_wiring.py` (new) and the route and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the three new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Builds tab opens the new page at `#builds`, and the old Builds page is still reachable from the rail as the Job table.

Slices (built with the build tree, decision 0085): `buildboard-data` and `buildboard-page`. The wiring (route, `index.html`, the old page's move, pins) and the docs are done by Fox after the slices merge, because they join the two.

## Chosen

- **The page is called `buildboard` in the code and keeps the address `#builds`.** Its route is `GET /api/buildboard`, its module `estate/ops/buildboard.py`, its script names `bbd` or `BBD` and its classes `bb-`. `VIEWS.builds` is now this page.
- **The old Builds page stays, as the Job table at `#jobs`.** `views/builds.js` keeps its file, its route `GET /api/builds` and its names, and registers `VIEWS.jobs`. It is the only place that lists every job of every day in one table and shows the overnight audit, so it is kept on the rail under the Builds tab, with Evals, What's new, Fox and Workshop stats. Nothing is dropped in this step.
- **One read, one route, as Command and Traces have.** `GET /api/buildboard` answers with the board and the job that most needs a look (the newest that needs the owner, else the one building, else the newest); `GET /api/buildboard?job=<id>` answers with the same board and that job. A panel is `null` when its source cannot be read or holds nothing and the page hides it; a field that is not known is `null` and its element is hidden.
- **Nothing new is stored.** Every panel is worked out on read from what is already on disk: `state.db` (jobs, slices), `approvals.db` (the merge card), the trace (the job's turns, by the `job` on `turn_start`), `usage.jsonl`, and the scoreboard in `self.db`. All of it is opened read-only.
- **The groups.** Needs you: drafted, needs you, interrupted, awaits your mr. Building: confirmed-and-started work, that is building, in review, merging, restarting. Queued: confirmed, queued. Shipped today: live, ended today. Rolled back: failed with "rolled back" in its reason, in the last seven days. A sixth group, Stopped, holds today's failed and cancelled jobs and is drawn only when it has one, because a failed job is real and the mockup has no place for it.
- **Steps are the rooms of the job's own trace.** Plan is the Drafting room, Build the Workshop, Test and review the Inspection bay, Merge the Master switch. A step's time is the sum of the trace rows in that room (`command.room_of`, so all three pages agree) over the job's turns; its state comes from the job's status; its model is the job's model.
- **Approve merge is the approvals route that exists.** The button posts `POST /api/approvals/<id>/approve` for the job's pending merge card and is disabled until the blind review says approve; the server refuses it earlier in any case (`ship.not_ready`).

### The answer's shape

```
{"now": iso,
 "board":   null | {"today": int, "groups": [{"key", "label", "jobs": [JOB]}]}      empty groups left out
 "week":    null | {"shipped": int, "rolled_back": int, "first_time_pct": int|null,
                    "days": [{"day": "Fri", "date": "2026-12-05", "jobs": int}],    7 entries, oldest first
                    "typical_min": int|null},
 "builders": null | {"limit": int, "rows": [{"who": "Fox", "job": int, "title", "model": str|null}]},
 "job":     null | {"id", "title", "status", "word", "asked_at": iso|null, "confirmed_at": iso|null,
                    "must": [str], "must_not": [str],
                    "done_when": [{"n", "says", "test": str|null, "passed": bool|null}],
                    "reason": str|null, "pr": int|null,
                    "steps": null | {"minutes": float|null, "rows": [{"name", "room", "model": str|null,
                                     "minutes": float|null, "state": "done"|"running"|"waiting"|"stopped"}]},
                    "log": null | {"live": bool, "rows": [{"at": iso, "label", "room", "ok": bool|null}]},
                    "files": null | [{"path", "slice"}],
                    "slices": null | [{"name", "model", "steps", "minutes", "step_ups", "verdict", "reason", "files": int}],
                    "checks": null | {"clear": int|null, "total": int|null, "review": str|null,
                                      "tests": null | {"passed", "failed", "skipped"}},
                    "recipe": null | {"name", "status", "jobs": int, "followed": str|null},
                    "change": null | {"files": int, "slices": int, "report": str|null},
                    "cost": null | {"tokens": int, "api_usd": float|null, "partial": bool,
                                    "rooms": [{"room", "tokens": int}]},
                    "card": null | {"id", "pr", "review", "ready": bool}},
 "suite":   null | {"ran_at": iso, "passed": int, "failed": int, "skipped": int}}

JOB = {"id", "title", "status", "word", "note": str|null, "at": iso|null}
```

## Why

Reading on demand keeps the protected loop and Fox's own build path untouched, and gives every past job its page at once. One route with `null` panels makes "real or hidden" a property of the data that the evals can check. Keeping `#builds` for the new page means the tab, the rail link and every bookmark already point at it; moving the old table to a new address costs one rail link.

## Second choice

Write what the mockup shows and the estate does not record: a per-builder state file from the build tree while it runs, the diff's line counts at ship time, and a timestamp per stage on the job row. It lost for this step: each is a change to how Fox builds and ships (`tree.py`, `ship.py`, `jobs.py`), where a fault costs a build, and the owner asked for a page. They are listed below so he can ask for them.

For the old page, dropping it was weighed, since the new board shows the same jobs. It lost because the new board shows today and the week, not every job, and has no place for the overnight audit.

## What is hidden for want of a source

- Builders: which slice worker is busy on what. The build tree holds that in memory only. The panel shows Fox and the job he is on, with its model, and the number of workers he may run at once; a finished slice appears in the build tree panel with its model.
- Lines added and removed, per file and in total: no diff size is stored. Files changed lists the files each slice named, and The change shows how many files and slices, and Fox's own report of what changed once he has filed it.
- "Style and types", "No private details in the change" and "Rollback point saved" in Checks: none is recorded per job. Checks shows the contract's bound checks, the blind review's verdict and the PR's test counts.
- "Steps followed, 4 of 5" for a recipe: Fox reports yes, partly or no, and that is what is shown.
- The cost of slice workers: their usage rows name no job. Cost shows Fox's own turns on the job, by room, and says so when the job had slices.
- The time the last full test run took: the scoreboard keeps no duration.
- "Typical time to merge ask": no timestamp is kept for the move to awaiting mr. The figure shown is the median from ask to live, and is labelled so.
