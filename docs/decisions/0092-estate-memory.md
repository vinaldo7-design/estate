# 0092: The Estate, step 6 of 7: Memory

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Memory is the fourth tab of the Estate, inside the step 1 shell (decision 0086). Left: Alfred's strongroom and Fox's library, store by store with each store's size, what is set aside, what was kept each day, what has not been used in 30 days and the events on record. Centre: a searchable list of the entries in the picked store, each with its use count and last use where the store keeps them. Right: the picked entry with its original words, date and source, how sure it is, and Edit and Forget; the newest sorting; where memories come from; what was used this week; and the needs-your-word queue. Every figure is read from `state.db`, `self.db`, the home, the trace or the repository's own record, or its element is hidden.

Files: `estate/ops/memorybook.py` (new, the data), `estate/ops/static/views/memorybook.js` and `memorybook.css` (new, the page), `estate/ops/dashboard.py` (one route), `estate/ops/static/index.html`, `js/main.js` and `views/kit.js` (the tab, the rail, the title, the self-drawn list), the evals `test_memorybook_data.py`, `test_memorybook_page.py`, `test_memorybook_wiring.py` (new) and the route, caller and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the three new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Memory tab opens the new page at `#memorybook`, and the old Memory page is still reachable from the rail.

Slices (built with the build tree, decision 0085): `memorybook-data`, `memorybook-page`. The wiring (route, `index.html`, pins) and the docs are done by Fox after the slices merge, because they join the two.

## Chosen

- **One page, one route, one module: `memorybook`.** `GET /api/memorybook[?store=<key>&q=<text>&entry=<id>]`, `estate/ops/memorybook.py`, script names `mbk` or `MBK`, classes `mk-`. `memory` is already the name of the old page, its script (`js/memory.js`) and its write route.
- **The new page takes a new address, `#memorybook`, and the old page keeps `#memory`.** This is what Traces did (`#logbook`, decision 0089). The old Memory page has sub-pages (`#memory/semantic`, `#memory/skills` and the rest) that the Harness diagram, the tests and the people page link to; moving it would break every one. The Memory tab now points at `#memorybook`; the old page stays on the rail under the tab as "Memory pillars", with Database, People, Self-memory and Memory ledger. Nothing is dropped.
- **Nothing new is stored, and the page reads read-only.** Every database is opened `mode=ro`. The page's four writes are the owner's clicks on routes that already exist: `POST /api/memory` with `correct_fact`, `forget_fact`, `confirm_pending` or `reject_pending`, and `POST /api/self/lesson/confirm` and `/retire`.
- **One owner for a shared figure.** The store sizes come from `wiring._stores`, so the Graph page and this one cannot disagree; "not used in 30 days" and the waiting counts come from `memory_health.memory_health`.
- **Stores, not categories.** A fact has a subject, not a category, so the strongroom is listed by its stores (Who you are, Facts, Events, Skills) as the Graph page names them, and the library by Lessons, Recipes, Decisions, Journal. "Set aside" is the facts waiting in `pending_facts`.
- **Honest titles where the mockup's word is not true here.** Nothing runs nightly (decision 0087): sorting is consolidation, which runs when a batch is due. So the panels read "Kept each day" and "Latest sorting", not "each night" and "tonight's". A fact keeps an all-time use count and a last-used date, not a count per week, so "Most used this week" is "Used this week": the facts last used in the past 7 days, with their all-time count.

### The answer's shape

```
GET /api/memorybook[?store=<key>&q=<text>&entry=<id>]
{"now": iso,
 "stores": {"alfred": [{"key": "who"|"facts"|"events"|"skills", "label", "count": int|null}],
            "fox":    [{"key": "lessons"|"recipes"|"decisions"|"journal", "label", "count": int|null}],
            "aside":  {"key": "aside", "label": "Set aside", "count": int|null}},
 "kept":   null | [{"day": "YYYY-MM-DD", "facts": int}],   open or closed facts learnt on each of the last 14 local days, oldest first; null with no facts table
 "unused_30d": int|null,                    memory_health's number; null with no state.db
 "events": null | {"count": int, "first": iso|null, "last": iso|null},    episodes; null with no table
 "store":  key,                             the store listed (default "facts"; an unknown key reads as "facts")
 "q": str,
 "entries": null | {"total": int,           entries in the store that match q
                    "rows": [{"id": "<store>:<id>", "title", "text",
                              "uses": int|null, "last_used": iso|null, "when": iso|null}]},   at most 200, newest first
 "entry":  null | {"id", "store", "title", "text",
                   "quote": str|null,       the original words (a fact's quote, a lesson's evidence line)
                   "said_at": iso|null, "said_where": str|null, "said_by": str|null,
                   "source": str|null, "learnt": iso|null,
                   "uses": int|null, "last_used": iso|null,
                   "sure": null | {"confirmed": bool} | {"confidence": float, "status": str},
                   "history": [{"text", "from": iso|null, "to": iso|null}],     the versions it replaced
                   "jobs": [int],
                   "can": ["edit", "forget"] | ["confirm", "retire"] | ["retire"] | ["keep", "reject"] | []},
 "sorting": null | {"ts": iso, "exchanges": int|null, "proposed": int|null, "kept": int|null,
                    "dropped": [{"filter", "n": int}],
                    "waiting_rows": int|null},        the newest consolidation in today's trace; null when none ran today
 "sources": null | [{"where": str, "facts": int}],    open facts by said_where ("not recorded" for a fact from before 0087), most first
 "used_week": null | [{"id", "title", "text", "uses": int, "last_used": iso}],   at most 6
 "needs":  null | [{"id": "aside:<n>"|"lessons:<n>", "kind": "fact"|"lesson", "title", "text",
                    "reason": str|null, "replaces": str|null, "when": iso|null}]
}
```

`entry` is the picked entry when `entry=<id>` names one that exists, else the first row of `entries`, else `null`. A panel is `null` when its source cannot be read and the page hides it; a field that is `null` is left out with its label.

## Why

Reading on demand keeps the protected loop untouched and needs no migration. The old page's write route already replaces instead of overwriting and keeps history (decisions 0056 and 0087), so Edit and Forget on the new page are the same two calls and cannot lose a row. Keeping `#memory` where it is leaves every existing link, sub-page and eval as it was, for the cost of one more rail link.

## Second choice

Give the new page `#memory` and move the old page to `#pillars`, as steps 4 and 5 did with Builds, Overview and Graph. It keeps the tab's address the obvious one. It lost because the old Memory page is the only one of the old pages with sub-addresses, and the Harness diagram, `people.js` and several evals name them; moving it is a larger change than this step, with no gain the owner would see.

For "tonight's sorting", a nightly sweep on the scheduler was weighed and left where decision 0087 left it: not built, for the reasons given there.

## What is hidden for want of a source

- Use count and last use for lessons, recipes, decisions, journal entries, events and skills: only facts keep them. Those rows show their date only.
- "How sure" for a fact is whether the owner confirmed it; no fact carries a number. A lesson shows its confidence and status.
- Edit and Forget are offered on facts only. A lesson offers Confirm and Retire; a waiting fact Keep and Reject. Recipes, decisions, journal entries, events, skills and the profile are read-only here.
- "Most used this week" as a weekly count: see above.
- "Kept each night" by sorting run: the chart counts facts by the day they were learnt.
