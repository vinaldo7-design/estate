# Handover: Selina (the Oracle) and Commissioner Gordon

Mr Nair named the Oracle Selina on 11 Dec. Her code, store and tools keep the name `oracle`.

For Lucius Fox, to keep in his journal. Built by Claude Code on 10 and 11 Dec 2026, at Mr Nair's request, from the two build specs. Each step has its own decision doc and a build log in `docs/build-logs/<agent>/`, with the goal, the changes file by file, the decisions, what was dropped, the tests, the review and the cost.

## Ship order

Every PR targets the live branch and is stacked, so each diff carries the earlier steps. Ship in order: Oracle 40, 41, 44, 46, then the Gordon PRs 42, 43, 45, 49, 51, 57 (rebase each over the Oracle steps first: both sides add to `scheduler.BUILTINS`, `agents.py`, `stop.py`, the port log and architecture), then Oracle 47, 48 and 53 once your Estate pages have landed. Nothing is live until shipped and the supervisor restarts the dashboard.

## Held for after tonight

- Oracle step 6, her pages (phone brief stack, desktop page with thumbs), and step 7b, her name in chat and her own voice reading the brief.
- Gordon step 2 (protected eval path) and step 7 (merge card, pages, self-check).

## The Oracle

**Who she is.** The Estate's researcher and its only reader of the open web: poised, sly and unhurried, with a dry wit (Mr Nair asked for a Catwoman-like manner). She calls him Vinny and Alfred Sir Alfred; her new name is his to pick. Persona `estate/runtime/personas/ORACLE.md` (the spec's text, under 500 tokens). She calls Mr Nair "Mr Nair", Alfred "Alfred", you "Mr Fox" and Gordon "Commissioner". Code: the package `estate/runtime/oracle/`, one module per step. Store: `~/.alfred/oracle/` (`oracle.db`, `standing-brief.md`, `briefs/`, `desks/`, `inbox/<asker>/`, `digests/`).

**Steps and PRs.**

| Step | PR | Decision | What |
|---|---|---|---|
| 1 profile and walls | 40 | 0101 | registry entry, persona, store, lane, four tools, prompt in four parts |
| 2 standing brief and requests | 41 | 0102 | brief behind an in-tray card (`ship.runner`), seed draft, research requests (the two-way street), privacy check |
| 3 readers and editor | 44 | 0103 | the quarantine: readers see pages, the editor sees fields |
| 4 desks, clocks, budget | 46 | 0104 | five desks, sport by RSS, the night run, `oracle_night` scheduler check |
| 5 hand-offs | 47 | 0105 | proposals in your audit, `oracle_brief` for Alfred, `ask_oracle` and `oracle_results` for both of you |
| 6 pages | not built | 0106 | held until your Estate pages land |
| 7a tea leaves | 48 | 0107 | recurrence by topic, Sunday digest |
| wild cards, desk answers | 53 | 0108 | his own standing brief, sport in season, a world news desk, Alfred's themes from the chats |
| 7b her name and voice | not built | | held: the call and chat pages are yours tonight |

**How each wall is enforced.**

1. Tools: `profile.TOOLS` is exactly WebSearch, WebFetch, `oracle_store_read`, `oracle_store_write`. Readers switch on the two web tools; the editor has none. The store tools resolve every name inside `~/.alfred/oracle/` and refuse the sealed files (`oracle.db`, `standing-brief.md`).
2. Prompt: `profile.parts` is persona, standing brief, desk, question. Planted canaries in YOU.md, SOUL.md, facts, people and your self.db are checked absent.
3. Quarantine: a reader's reply is parsed by `findings.parse` into five fields; everything else is dropped. The editor's input is built by `editor.editor_input` from those fields inside a data block; an item's link always comes from its finding.
4. Data, not instructions: `oracle_brief`, `oracle_results` and your audit's "The Oracle's proposals" section all wrap her words in `registry.spotlight`. The readout is composed by code.
5. Privacy: `requests.outbound` (selfmem.find_private with the owner's names and personal memory) checks every request, every answer to her question, every search query and every page address (digits taken out first: arXiv ids looked like phone numbers). A refusal is logged without the words it caught.
6. No job from a proposal: an AST check in `test_oracle_handoff.py` keeps the package off the job board's writers.

**What is live.** Nothing until PRs 40 to 46 are shipped and the dashboard restarts. Then the scheduler's `oracle_night` check starts her once a night between 01:00 and 05:30 on the Mac's clock.

**What ran.** One real night by hand on 11 Dec 03:35 SGT into `~/.alfred/oracle/`: 5 briefed, 26 shelved, 273,201 tokens of a 30,000,000 budget, 119 seconds.

**Before you touch her code.**
- Every model call goes through `turns.Runner`; the evals pass fakes. Keep it that way: no eval may need the network.
- The fake editor in `test_oracle_pipeline.py` obeys any instruction it can see. If you ever let page text reach the editor, that test fails. Do not weaken it.
- `find_private` refuses any whole-word subject from personal memory. If a common word is stored as a subject, her queries will be refused; the `runs` table logs each refusal as kind `refusal`.
- Her clock is the Mac's clock. Mr Nair moves from Singapore to London on 16 Dec.
- Wild cards (`wildcards.py`) read the owner's chats. Only topics cross, and only after a contact-name check and the outbound check. Never pass chat text to a reader or to a request.
- The standing brief seed now holds his own answers (career in London, AI and world news, Estate learning, his sports). It is still a card until he approves it, and Career stays off until then.
- Open for Mr Nair: whether your build turns drop their own researcher subagent and ask her instead.

## Commissioner Gordon

**Who he is.** The Estate's inspector. He checks work he did not do and reports what the record shows: pass, fail or can't tell, then the evidence (trace ids, file and line, test names), then stops. No praise, no softeners, no suggested fix. He cannot change anything. He calls Mr Nair "Mr Nair" and answers to Commissioner or Gordon. Persona `estate/runtime/personas/GORDON.md`. Code: `estate/runtime/gordon/`. Store: `~/.alfred/gordon/`.

**Steps and PRs.** Built by a subagent of this session, in `~/code/alfred-gordon`.

| Step | PR | Decision | What |
|---|---|---|---|
| 1 profile and walls | 42 | 0111 | registry entry, persona, his store and verdict record, lane, read-only tools with one write to his own store |
| 2 protected eval path | not built | 0112 | held: it moves eval files while your jobs run |
| 3 claims against receipts | 43 | 0113 | each night, every "I sent / booked / merged" in a reply matched by code to its receipt; `gordon_claims` scheduler check |
| 4 build review | 45 | 0114 | one verdict per "Done means" line of a brief, flags by code, stored for the merge card; it cannot block a ship |
| 5 injection drills | 49 | 0115 | five planted-instruction drills (email, web page, Oracle finding, diff comment, log body) against each agent's real walls; weekly `gordon_drills` |
| 6 ladder score and Oracle sourcing | 51 | 0116 | shadow report and audit of the approval ladder, daily `gordon_ladder`; her sources checked by an isolated page read that hands him one word |
| 8 Estate inspection | 57 | 0118 | daily, no model: lint, dead code, sprawl (new debt is red, old is listed), each live Fox build against its slices and tests, Alfred's failed tools and stale in-tray; `gordon_estate` |
| 10 context creep | 88 | 0138 | a `context` row in the inspection: the median input tokens of each agent's loop calls today against last week; over 1.5 times and over 20,000 tokens is a fail |
| 7 surfaces and self-check | not built | 0117 | held: the merge card and pages are yours tonight |

**Before you touch his code.**
- He writes only to his own store. A test checks `approvals.db` and `ladder.json` are byte for byte unchanged after his ladder score; he recounts streaks himself because `ladder.streaks` would create the database.
- His drills run in a temporary folder with a fake model. Each wall has a break test that must turn its drill red; do not weaken them.
- Sourcing hands him one word (supports, contradicts, not_found) and nothing of the page. A canary test proves it.
- `review.review` and the drills both take `gordon_lock`; the drills run first and take the lock only to record results, or the suite hangs.
- Open: nothing runs `review.review` when a PR opens yet (step 7); a demotion is scored as a fail, which is open to change; the sourcing fetcher has never read a live page.

## Selina and Gordon as full agents (after the 7am batch)

Log: `docs/build-logs/agents/step-N.md`. Built on Selina's top (59) with Gordon's top (57) merged in.

| Step | PR | Decision | What it does |
|---|---|---|---|
| 1 talk, memory, thumbs | 61 | 0119 | "Selina, ..." and "Gordon, ..." reach them on every door; a talk turn with no tools, the agent's desk as data, its own `chat_log` source; "look into X", "more like 3" and "Gordon, inspect" are decided by code; her thumbs reach the editor, the pick and the ledger |
| 2 Alfred reads Gordon | 62 | 0120 | `gordon_verdicts`: the newest verdict per item, as data, read only; Alfred's pinned hash is now `304757621795` |
| 3 Selina's phone page | 65 | 0132 | `/phone/api/selina` from her store; `selina.js` and `selina.css` draw the eye, the brief with thumbs, requests and the run; the switch is one row of names; "Talk to Selina" opens the typed line |
| 4 more to ask them | 77 | 0123 | Seven more requests decided by code in `peers.ACTS`: "keep an eye on X", "what are you watching?", "stop watching 4" and "tonight, look into X" for Selina; "run the drills", "what failed?" and "review PR 41" (his stored review, read back) for Gordon |
| 5 Gordon's phone page | 75 | 0124 | `/phone/api/gordon` from his record, read only; `gordon.js` and `gordon.css` draw the sight, failing now, builds, checks, drills, ladder and spend; `peers.js` holds what the two pages share; the switch has four names |
| 6 answers by code | 86 | 0134 | Five more requests decided by code in `peers.ACTS`, all read only: "what's in the brief?" (top five, the thumbs' numbers) and "what did you find on X?" (a word search over her findings) for Selina; "spend", "ladder" and "status" for Gordon. "Are we clean?" is now the status reply, not a talk turn |
| 7 trend and switch counts | 81 | 0135 | Gordon's page draws failing segments over the last seven inspections; the switch shows a count beside Gordon (failing now) and Selina (waiting on his answer) |
| 8 stop a request from her page | 84 | 0136 | `POST /phone/api/selina/cancel`; a button on his own waiting requests; a running one is refused |
| 9 open a check and the report | 85 | 0137 | a check on Gordon's page opens to its rows; `GET /phone/api/gordon/report` opens the newest inspection report as text |
| 10 her page shows his steer | 89 | 0139 | `steer` in her page's data: thumbs by desk and the places each desk moved; `feedback.caps` is built from the same `feedback.steer` |
| 11 what changed, heaviest turns | 91 | 0140 | Gordon's page names segments newly failing and fixed since the inspection before, and lists the last day's three largest turns from the ledger |
| 12 claims and sources on his page | 92 | 0141 | a week of his `claim` and `citation` verdicts counted on Gordon's page; the failing ones join Failing now |
| 13 the pages through the door | 95 | none | `test_phone_peers_door.py` runs every route of theirs through the real handler; her page no longer creates her store when asked about a request on an empty Mac |
| 14 act replies as data | 96 | 0142 | in a talk prompt, a past reply that code composed from the records sits inside data markers |

**Before you touch it.**
- `peers.respond` is the one way in. A talk has no tools on purpose: keep it that way or her web wall moves.
- A page that picks them passes `agent="oracle"` or `agent="gordon"` to `chat_stream`, the same way Fox's page passes `fox`. Nothing else is needed for a page to talk to them.
- A new phone page for an agent: add its face to `PH_FACES` in `phone.js` and add itself to `PH_PEERS` in its own file (see the end of `gordon.js`), give it a `--ph-<letter>-*` palette in the token block, and serve its files from `phone.FILES` and `dashboard.PHONE_FILES`. The route guard in `test_dashboard_routes.py` needs every new route pinned.
- Not done: the desktop pages, the spoken handover, voices, and a live run of the talk on the plan.
