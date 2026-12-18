# 0160: Donna researches by day too, for any agent that asks

2026-12-11. The owner, 15:56 SGT: Donna is the Estate's researcher in general,
not only at night; any agent may ask her, for example Fox while he plans a build.

The task: a request of kind `now` is served at any hour when Donna's lane is
free, one at a time, each capped at `NOW_TOKENS` (60,000), under a daytime cap
`ORACLE_DAY_TOKENS` (default 10,000,000) kept apart from `ORACLE_NIGHT_TOKENS`.
Alfred, Fox and Gordon each hold `ask_oracle` and `oracle_results`. Her tokens
are logged in `usage.jsonl` with an `asker` field, and her page shows them per
request. Fox's turn loses WebSearch, WebFetch and the researcher subagent.
Files: `estate/runtime/oracle/` (new `day.py`, `requests.py`, `turns.py`,
`desk.py`, `page.py`), `scheduler.py`, `peers.py`, `integrations.py`,
`.env.example`, `ops/tracing.py`, the phone's `donna.js`,
`runtime/gordon/profile.py`, `runtime/fox.py`. Done means deterministic evals
show: a `now` request served by day with a fake runner and filed back; the day
cap refusing past its limit; the asker on the ledger row; no web tool in Fox's
turn options; a planted instruction in a result staying inside the data block.

## Chosen

- A scheduler check, `oracle_day`, every minute. It takes `oracle_lock` without
  blocking and serves the oldest `now` request in a thread (Mr Nair's first).
- The day's spend is the tokens of today's runs for `now` requests, read from
  her `runs` table. No new table and no new kind of run.
- Past the day cap a request is filed `out_of_budget` with the reason, which
  `oracle_results` shows. A request stopped at `NOW_TOKENS` with nothing found
  is filed the same way.
- A request that fails is not retried every minute: it waits an hour, and after
  three failures it is cancelled with the reason.
- Fox loses the web. `fox.py` passes only the workshop's file tools and its two
  read-only subagents. `workshop.py` is protected, so its web constants stay,
  unused by Fox.

## Why

Fox writes code, runs tests and ships branches. An agent that does that, reads
private files and also reads the open web has all three parts of the lethal
trifecta: a page he reads can carry an instruction, and he holds the tools to
act on it. A label on a web result (decision 0080) asks the model to ignore it.
Taking the tool away means there is nothing to ignore. Donna reads the web with
no write rights outside her own store, her report is written by code from
checked findings, and it reaches the asker only through `oracle_results`, inside
the data block.

The scheduler already runs her night, so the day needs no new process, and a
one-minute check is quick enough for a question asked while planning.

## Second choice

Start the run from `ask_oracle` itself, in a thread. It answers sooner, but
every test or tool call that files a request would start a real turn on the
plan, and a request filed while her lane was busy would still need something to
pick it up later. Keeping Fox's researcher behind its label was also open; it
was rejected for the reason above.
