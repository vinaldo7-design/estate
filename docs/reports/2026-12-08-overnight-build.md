> Snapshot of the overnight build report as Vinay read it at 10:30 on 2026-12-08 (Singapore time). Since then: PR 4 was merged into main; the font swap landed (Barlow Condensed, IBM Plex Sans and Mono, decision 0024); prompt caching is on for Anthropic's own API (decision 0025); the scheduler, nudges and daily token meter were switched on, and the permission ladder is scheduled for 15 December; plan turns show an API-equivalent cost estimate (decision 0026); the overview sits still when idle and own_work answers what Alfred built (decision 0027). So the "What needs your hands" list below is partly done.

# Alfred overnight build report

## Summary

Everything you asked for is built: Alfred built 93 features (94 table rows, as one is listed under two components) in 23 workshop turns, plus three small polish turns from what I saw on the live dashboard, overnight, all through /workshop on your Claude plan with no API spend. That covers the original items 2 to 7, the coding workflow in Matt Pocock's style, the 25 batch features and at least three researched upgrades for each component on the overview chart, a full test battery, and the Sonar redesign with his self-memory in the overview. Every turn is merged into PR 4 and pushed. The deterministic evals went from 1,959 to 2,586 passing with none failing, and the new browser suite passes 12 of 12. Nothing has been merged to main.

The biggest gains: tool errors that tell the model what to do went from 3 of 20 to 20 of 20; the multi-session memory test went from 16 of 25 to 25 of 25; the retrieval gate skips 21 of 50 model calls without missing a memory; third-party text can no longer slip into memory or trigger a send without you; and Alfred builds about three to four times faster per feature than at the start of the night. Read "What needs your hands" first: four settings are off until you switch them on, CI needs a re-run after GitHub's outage, and PR 4 waits for your merge.

## What's built

Each row is one feature Alfred wrote, with the decision record that explains it. Settings marked off change nothing until you switch them on.

| # | Feature | Component | What it does | Why this design | Decision |
|---|---|---|---|---|---|
| 1 | Reflector | Self | After each workshop turn, reads the trace and proposes candidate lessons by four rules (many full evals, red then green, step cap, no commit) | Rules, not a model call: free, deterministic and testable; follows the reflector role in the ACE paper | 0004 |
| 2 | Curator | Self | make curate retires stale candidates after 30 days, folds duplicates, lists promotion proposals in docs/journal/promotions.md | Proposes, never edits AGENTS.md, so you stay the only one who promotes | 0004 |
| 3 | Approval queue | Tools | Every write (send, book, save, remember) waits on the Approvals page for Approve, Decline or Edit; verdicts label the training record | The read-all, approve-writes goal; checked where the charter check sits, so the loop is untouched | 0005 |
| 4 | Permission ladder (off) | Tools | Per class of write: Off, Read, Draft, Ask, Earned. Promotion is offered after 20 clean approvals over 14 days; sending, deleting and spending can never be Earned | Trust is earned per class and only by your click | 0006 |
| 5 | Cross-site POST guard | Gateway | The dashboard refuses a POST from any other web origin, or one that is not JSON | Without it, any web page could have pressed Approve for you | 0006 |
| 6 | Gmail reader | Tools | list_mail and read_mail, read-only scope, every result marked as third-party text | Same sign-in pattern as the calendar; the grant itself cannot send | 0007 |
| 7 | Inbox sorter | Tools | Sorts mail into needs a reply, bills, travel, people, newsletters, noise; keeps ids and links only, never bodies | Rules first, a model only for leftovers | 0007 |
| 8 | Nudges and checks (off) | Gateway | Scheduled checks (event in 30 min, approvals waiting, mail needing a reply, red evals) write quiet nudges; optional macOS notifications | Nothing leaves the Mac; code checks, no model by default | 0008 |
| 9 | Phone door | Gateway | /phone/ home-screen app for chat, approvals and history only, per-phone revocable keys, hashed | Narrow by design; still bound to 127.0.0.1 | 0009 |
| 10 | Loop guard | LLM agent | Warns on the 3rd identical tool call in a turn, refuses the 5th | Doom-loop detection as in Pydantic AI and OpenRouter's agent SDK | 0010 |
| 11 | Big-result offload | Working memory | Tool results over 6,000 characters go to a file; the model gets 1,500 and pages with read_result | Anthropic's context guidance: keep a reference, not the bulk | 0010 |
| 12 | Stale-result clearing | Working memory | Tool outputs older than three turns become a one-line stub in history | Tool results are the main source of context bloat | 0010 |
| 13 | Sticky routing | LLM agent | Keeps the last turn's model for 30 minutes in a session unless a bigger size is needed | Switching models mid-session throws away the prompt cache | 0010 |
| 14 | Secrets guard | Tools | Refuses any tool call whose arguments carry something shaped like a key, before the queue, without echoing it | Stops a leaked key from leaving in a message or a search | 0010 |
| 15 | Workshop playbook | Self | Every workshop turn carries a short checklist: frame, slice, red-green-refactor, lean context, small diffs, review | Modelled on Matt Pocock's skills; only the 757-character checklist rides each turn, saving about 3,900 characters against the full playbook | 0011 |
| 16 | Workshop checker | Self | After each workshop turn, flags code before tests, a file read twice, more than one full eval, a commit with no test | Flags become candidate lessons, never failures, so the playbook is learned rather than enforced | 0011 |
| 17 | Self-skills frame-and-slice and tdd-slice | Self | Two procedures stored in Alfred's self-memory, shown on the Alfred page | Procedural memory for his own work, with evidence | 0011 |
| 18 | Regression and capability suites | Evals | make eval runs regression only (must stay 100 percent); make eval-capability reports a pass rate; 5 passes in a row lists a test as ready to graduate | Anthropic's eval guidance: regression near 100 percent, capability suites that graduate | 0012 |
| 19 | Flaky detector | Evals | Lists tests that went red then green with their file unchanged, on the Alfred page | Separates real regressions from noise without rerunning everything | 0012 |
| 20 | pass^k for judge evals | Evals | make judge-k K=3 reports pass@k and pass^k per judge case | A single run hides inconsistency; tau-bench shows pass^k falls fast | 0012 |
| 21 | Judge calibration | Evals | 30 synthetic labelled turns; make judge-calibration reports Cohen's kappa, warns below 0.6 | LLM judges are biased; agreement with human labels is the check | 0012 |
| 22 | Golden trajectories | Evals | estate golden save turns a traced turn into a replay fixture that make eval checks; refuses personal data | Catches harness regressions on real tool sequences, offline | 0012 |
| 23 | Outcome graders | Evals | Helpers that check the end state (calendar rows, facts, approvals) rather than the transcript; used in four eval files | Grading outcomes is more robust than grading wording | 0012 |
| 24 | GenAI trace names | Trace | Model and tool lines carry gen_ai.* names (model, tokens, tool) beside the old fields | OpenTelemetry GenAI conventions; tools like Phoenix read them without mapping | 0013 |
| 25 | Gate and memory events | Trace | The gate's query, hit ids per store and what entered the prompt are trace events, no memory text copied | A bad answer can be traced to a missed memory | 0013 |
| 26 | Config hash | Trace | Each turn records a 12-character hash of soul, tool schemas, skills and model | Ties every result to the exact configuration that produced it | 0013 |
| 27 | Trace search | Observability | Search every trace by words, tool, failures and date; new Trace search page; secrets masked in snippets | Langfuse/Phoenix-style filtering without a new service | 0013 |
| 28 | Slow-turn explainer | Observability | Splits a turn's time into gate, model, tools, subagents, waiting; a bar on the turn page | Shows where latency goes before optimising it | 0013 |
| 29 | Promote to eval | Observability | A button saves a turn as a golden-fixture candidate in evals/deterministic/golden/pending/ | Grows the eval set from real failures | 0013 |
| 30 | Failure signals | Observability | Turns list shows loop-guard refusals, tool errors, declines and thumbs down, each filterable | Failures become first-class, not buried in traces | 0013 |
| 31 | By config table | Observability | Turns, median time, tokens and failures per config hash | Compare configurations on real traffic | 0013 |
| 32 | Baseline-diff gate | Release | make gate fails when any test that passed last time now fails, even with equal totals; prints before/after latency, tokens, cost | A swap of one fixed test for one broken one used to go unnoticed | 0014 |
| 33 | Canary replay | Release | make canary replays golden fixtures with writes stubbed and lists changed calls | Shadow-run before switching a prompt or tool | 0014 |
| 34 | Release record | Release | Each gate run logs config hash, counts, cost, commit, flipped tests and a rollback command | Every release can be explained and undone | 0014 |
| 35 | Per-test scoreboard | Self | make eval keeps each test's last result in self.db and exports scoreboard.json; the self card cites it | Alfred knows which tests he broke and when | 0014 |
| 36 | Weekly proposals | Self | make propose ranks up to five next workshop tasks with evidence; never starts a turn | Step G of the self-memory design | 0014 |
| 37 | Workshop retro | Self | Each workshop turn's steps, minutes and eval counts attach to its journal entry | Builds the training record of his own work | 0014 |
| 38 | What's new page | Self | The build journal newest first, one line per entry | You see what Alfred built at a glance | 0014 |
| 39 | Self map in the graph | Self | Journal entries linked to decisions and files on the Graph page | Shows how his memory of his code fits together | 0014 |
| 40 | Tool error lint | Tools | Every tool error and refusal says what to do next: 20 of 20 errors and 10 of 10 refusals, up from 3 of 20 and 9 of 10 | Anthropic's tool guidance: errors are prompts | 0015 |
| 41 | Token-efficient paging | Tools | list_events, search_web, list_mail and memory search stay under 2,000 characters with offset; before 2,565, 2,268 and 7,870 characters, and memory search silently hid 22 of 30 matches | Smaller results, nothing hidden without saying so | 0015 |
| 42 | Schema cost | Tools | Tools page shows each schema's tokens; descriptions capped at 400 characters (two were over) | Tool definitions ride every call | 0015 |
| 43 | Approval policy rules | Tools | Allow, ask or deny by tool and argument pattern, set on the Approvals page; deny wins | Policy instead of approval fatigue, as in Claude Code | 0015 |
| 44 | Rule of Two taint | Tools | After untrusted text (mail, web, GitHub, MCP, invites) enters a turn, any send or persistent write waits for you, whatever the rules or ladder say | Closes the lethal-trifecta exfiltration path | 0015 |
| 45 | Per-tool evals | Tools | 25 whole turns over five tools, each checked on what it left behind | Tool descriptions are tested like prompts | 0015 |
| 46 | Retry and fallback | LLM agent | Transient model errors retry with backoff, then fall back to the small model; API route only, Stop ends the wait at once | Provider hiccups no longer fail a whole turn | 0016 |
| 47 | Effort by size | LLM agent | The sizer's pick sets thinking and output budgets per turn (env MAX_THINKING_TOKENS, CLAUDE_CODE_MAX_OUTPUT_TOKENS; not yet verified on the plan route) | Small asks stop paying for big-task reasoning | 0016 |
| 48 | One model per turn | LLM agent | The router is asked once per turn and every loop step runs on its pick, pinned by an eval | Keeps the prompt cache warm and behaviour consistent | 0016 |
| 49 | Escalate on signal | LLM agent | A loop-guard hit, a thumbs down or "you're wrong" moves the next turn one size up, as two tool errors and a step limit already did | Spends the bigger model only where the small one struggled | 0016 |
| 50 | Route reasons and replay | LLM agent | The ledger keeps each routing reason; make route-replay N=20 lists recent turns with the other choice, calling no model | Routing can be audited and tuned offline | 0016 |
| 51 | Hard turn budget | LLM agent | A non-workshop turn stops at 600k tokens or 600 s, checked between steps, and replies with what it did and what is left | Runaway turns can no longer burn the plan | 0016 |
| 52 | Input limits | Gateway | Every channel caps a message at 8,000 characters and 20 a minute, answered before any model call; before, no cap and no per-minute rate | OWASP LLM10 unbounded consumption: refuse cheaply at the door | 0017 |
| 53 | Idempotency and queue | Gateway | The same key, or the same text within 10 s, runs once; a second message during a turn is told its place in line; before, a double send ran two turns | Phone retries no longer double-book or double-send | 0017 |
| 54 | Trust tag | Gateway | Each turn records channel and trust (owner-mac, owner-phone, external) on the trace and receipt | Feeds the taint rule and the ladder with where a turn came from | 0017 |
| 55 | One event schema | Gateway | turn.start, turn.queued, item.delta, tool.start, approval.request, turn.end named once; an eval checks dashboard, phone and terminal send the same names | A new channel needs no new protocol | 0017 |
| 56 | Identity map | Gateway | estate pair prints a one-use 10-minute code; /pair from phone or Discord links that account to you as one person | One memory of you across channels | 0017 |
| 57 | Cache-stable prompt order | Working memory | SOUL.md, model line and rules first; skills, memory, brain block and clock last; an eval pins the stable prefix byte-identical across turns | Prompt caching needs a stable prefix; ready for the day caching is switched on (needs a loop change and your yes) | 0018 |
| 58 | Per-block budgets | Working memory | Each block has a token cap, cut from the middle with a marker; the manifest records cap and use; a Block caps table on Cost by block | Anthropic context engineering: smallest high-signal context | 0018 |
| 59 | Always-loaded lint | Working memory | Ceiling of 3,300 tokens for what every turn carries; a worst case went from about 40,000 tokens to 3,146; today's default is 502 | Long always-loaded files add cost without gains; growth becomes a decision | 0018 |
| 60 | Spotlighting | Working memory | Gmail, web and GitHub results sit between source-named data markers; fake markers are broken up; 0 of 3 sources marked before, 3 of 3 now | Microsoft's spotlighting defence against indirect prompt injection | 0018 |
| 61 | Rules-first gate | Retrieval gate | Greetings, thanks, slash commands and short follow-ups skip the gate model call: 29 of 50 labelled messages now need a call, down from 50; the rules never skipped one of the 22 that need memory | Adaptive retrieval (Self-RAG, Adaptive-RAG): retrieve only when it helps; rules cost nothing and can be named | 0019 |
| 62 | Gate cache | Retrieval gate | The same message within an hour reuses its decision: 2 calls became 1 | Cheap win on repeated asks | 0019 |
| 63 | Gate accuracy set | Retrieval gate | 50 labelled messages, rules 21 of 21, shown live on Gate audit; the model's score waits for a make judge run | Before: 12 judge cases and no accuracy figure | 0019 |
| 64 | search_memory tool | Retrieval gate | Read-only search over facts and dated episodes, so a wrong skip can be recovered by the model | Agentic retrieval as the safety net under a cheap gate | 0019 |
| 65 | Time words | Retrieval gate | "Last week", "since March" filter episodes by date: last week's question used to find a September episode and miss the right one | Temporal queries are where plain similarity search fails | 0019 |
| 66 | Claims need evidence | Reply | A sent/booked/saved/deleted claim with no tool call behind it gets a correction: 6 of 6 caught (0 before), no false corrections on 13 genuine replies | Agents claiming actions they never took is a known failure; a word match is free and repeatable | 0019 |
| 67 | Channel-shaped replies | Reply | A 2,521-character Markdown reply becomes 589 characters for voice and 1,189 for phone, plain text; history keeps the full version | Each surface gets what it can show | 0019 |
| 68 | Sources line | Reply | A quiet "From memory: ..." line under dashboard replies | You can see what an answer leaned on | 0019 |
| 69 | Delivered, not generated | Reply | A stopped plan-route turn saves what was on screen plus the stop note, not text you never saw | History matches what you actually read | 0019 |
| 70 | Bi-temporal facts | Semantic memory | A changed fact is closed and kept, never deleted; old values in the top 5 went from 3 of 4 to 0 of 4; a History table on the Memory page | Zep/Graphiti's bi-temporal model: current answers, full history | 0020 |
| 71 | Check before saving | Semantic memory | Add, update or skip at write time: 40 facts became 38 rows (34 current, 4 history, 2 repeats skipped) instead of 40; each verdict in the ledger | Mem0's write-time ADD/UPDATE/NOOP, done with a free word-overlap rule | 0020 |
| 72 | Hybrid ranking | Semantic memory | Reciprocal rank fusion of BM25 (subject weighted 3 to 1), recency and use count; ESTATE_MEMORY_RANK=bm25 restores the old order | Equal weights were measured and dropped: recall fell from 25 to 23 of 26 | 0020 |
| 73 | Recall test set | Semantic memory | 26 labelled questions, recall@5 of 25 of 26, pinned; make recall | Any ranking change is now measured | 0020 |
| 74 | Structured episodes | Episodic memory | Each episode keeps channel, fact ids, importance and a three-line summary from the one consolidation call already made | Generative Agents' importance scoring without an extra call | 0020 |
| 75 | Episode ranking | Episodic memory | Keyword plus recency plus importance in one query; recency weight 0.15 chosen after 0.3 let a passing mention beat a hotel booking | Recency, importance, relevance retrieval | 0020 |
| 76 | Time-scoped recall | Episodic memory | Same build as row 65 (time words), listed under both components | Built once to the stronger spec | 0019 |
| 77 | Multi-session test | Episodic memory | LongMemEval-style set: 16 of 25 before (updated facts 1 of 5, abstention 0 of 5), 25 of 25 after | LongMemEval tests updates, time and knowing when nothing is stored | 0020 |
| 78 | Memory size report | Semantic memory | Rows and bytes per store, file size and four weeks of growth on the Memory page; read-only | Growth is visible before it is a problem | 0020 |
| 79 | Trigger coverage | Skills | Every skill has three should-load and three should-not-load messages, or the eval names it: 0 of 6 had negative cases before, 6 of 6 now | Anthropic's skill guidance: test that a skill does not fire on the wrong messages | 0021 |
| 80 | Skill usage log | Skills | Loads, good turns and last use per skill on the Skill trace page; 30 days unused is flagged, never removed | Prune by evidence, not by guess | 0021 |
| 81 | Skill lint | Skills | Body length, a Use when line and a long enough description, each failure a sentence; 0 of 6 skills said when to use them, 6 of 6 now | The description is what decides loading | 0021 |
| 82 | Bullet-level skill edits | Skills | edit_skill changes named bullets only, approved with a diff: 1,062 bytes written instead of 15,186 (7 percent) | ACE (agentic context engineering): delta edits stop context collapse | 0021 |
| 83 | Importance trigger | Consolidation | Runs when importance adds up, or on idle: 30 exchanges cost 3 calls instead of 5, none on chit-chat, and important facts wait 0 exchanges instead of 1 to 5 | Generative Agents' reflection on accumulated importance | 0021 |
| 84 | Provenance | Consolidation | Every fact names its source episode: 0 percent before, 100 percent now | Any fact can be traced and corrected | 0021 |
| 85 | Memory quarantine | Consolidation | Facts only mail, web or GitHub said wait for you: 3 of 3 reached the prompt before, 0 of 3 now | Blocks memory poisoning, the persistent form of prompt injection | 0021 |
| 86 | Consolidation dry run | Consolidation | make consolidate-preview shows adds, updates, skips and holds without writing | See a memory change before it lands | 0021 |
| 87 | Contradiction guard | Consolidation | A fact you confirmed is never replaced silently; the new one waits and you get one nudge | Your word outranks inferred updates | 0021 |
| 88 | estate doctor | Ops | One line per check: provider, which secrets hold a value (names only), database integrity, disk, port, workshop branch; each failure says what to do | One command to find what is wrong | 0022 |
| 89 | estate backup | Ops | SQLite backup API into a private tar.gz: keeps 50 of 50 recent rows (a plain copy lost all 50) and leaves the 6 secret files out unless asked | A plain copy misses rows still in the WAL file | 0022 |
| 90 | Workshop stats page | Ops | Steps, minutes and steps per minute for every workshop turn, with a trend line | Shows whether Alfred is getting faster at building himself | 0022 |
| 91 | Daily token meter | Ops | Today's tokens against ESTATE_DAILY_TOKENS on the overview, one nudge a day once passed, on Singapore days; a guide, since plan limits may count cache differently | Plan usage was invisible | 0022 |
| 92 | Browser e2e suite | Testing | make e2e drives the real dashboard in headless Chromium with a fake model and all outside connections refused: every page, chat streaming, Approve runs once, Decline never runs, phone refuses without a key. 12 of 12 pass after Alfred fixed 8 first-run failures (networkidle waits, a listen backlog of 5 that reset page loads, a Connections section that never rendered, a port test that hung) | Unit tests never saw the page; the browser found three real dashboard bugs | 0023 |
| 93 | Sonar redesign | Dashboard | Black grid ground, blue accent, colder block hues, hairline frames, corner brackets only on actionable panels, quiet receipt, a sweep and number flash that switch off under reduced motion; today's fonts kept | The Batman-screen look you asked for, done through tokens.css so the design-system test still holds | 0024 |
| 94 | Self-memory in the overview | Dashboard | A Self panel (Journal, Scoreboard, Lessons, Self card) wired into the architecture diagram, plus live numbers on the wires (turns, gate rate, tool calls, chats saved, facts today) | The diagram now shows how Alfred learns about himself, not just the chat path | 0024 |

I also fixed one bug Alfred introduced: the Approvals page reused a script name from another page, so the browser refused to run it. A new eval, test_static_js_globals.py, now catches that class of clash.

## Before and after

Every number below was measured by Alfred on a fixed test set at the start of the turn and again after the change, so the two figures compare like with like.

| Area | Before | After |
|---|---|---|
| Deterministic evals passing | 1,959 | 2,586, all green, plus 12 of 12 browser e2e tests |
| Tool errors that say what to do next | 3 of 20 (refusals 9 of 10) | 20 of 20 (refusals 10 of 10) |
| Largest tool results | 2,565, 2,268 and 7,870 characters; memory search hid 22 of 30 matches | Under 2,000 characters, paged, nothing hidden silently |
| Gate model calls on 50 labelled messages | 50 | 29, none of the 22 memory-needing messages skipped |
| Unbacked "I sent / booked / saved" claims caught | 0 of 6 | 6 of 6, no false corrections on 13 genuine replies |
| Old values of a changed fact in the top 5 | 3 of 4 | 0 of 4 |
| LongMemEval-style multi-session set | 16 of 25 | 25 of 25 |
| Rows saved from 40 facts | 40 | 38 (2 repeats skipped, 4 kept as history) |
| Consolidation calls on 30 exchanges | 5 (2 on chit-chat); important facts waited 1 to 5 exchanges | 3 (none on chit-chat); waits of 0 |
| Facts naming their source episode | 0 percent | 100 percent |
| Third-party-only facts reaching the prompt | 3 of 3 | 0 of 3, held for your yes |
| Skill bytes rewritten for a one-bullet change | 15,186 | 1,062 (7 percent) |
| Worst-case always-loaded prompt | about 40,000 tokens | 3,146 (ceiling 3,300; today's default 502) |
| Untrusted sources wrapped as data | 0 of 3 | 3 of 3 |
| Recent database rows kept by a backup | 0 of 50 with a plain copy | 50 of 50, secrets left out |
| A 2,521-character reply on voice and phone | 2,521 characters of Markdown | 589 (voice) and 1,189 (phone), plain text |

Live traffic: the snapshot taken before the night (45 turns, median 14.1 s, 11,683 input tokens per turn) cannot be compared with tonight's, because tonight's turns were almost all workshop turns, which carry far larger prompts (median 37,305). A fair live comparison needs a few days of everyday use; the new Trace search, By config and Workshop stats pages will show it.

## How Alfred's own building changed

From make workshop-stats, now also the Workshop stats page. Steps are model steps in one workshop turn; full means whole-suite eval runs.

| Turn (UTC, 7 Dec) | Steps | Minutes | Full eval runs |
|---|---|---|---|
| Training record, before tonight (17:23) | 177 | 25.7 | 8 |
| Reflector and curator | 68 | 7.8 | 1 |
| Approval queue | 131 | 11.6 | 2 |
| Permission ladder | 90 | 13.5 | 3 |
| Gmail reader | 92 | 7.3 | 1 |
| Nudges and scheduler | 116 | 13.0 | 1 |
| Phone door | 92 | 12.4 | 2 |
| Batch 1 (five features) | 153 | 14.1 | 2 |
| Pocock workflow | 82 | 7.6 | 1 |
| Evals (six features) | 200 | 16.4 | 5 |
| Trace and observability (eight) | 204 | 14.8 | 2 |
| Release and self (eight) | 175 | 18.1 | 1 |
| Tools (six) | 237 | 24.3 | 2 |
| LLM agent (six) | 134 | 13.9 | 1 |
| Gateway (five) | 187 | 15.8 | 2 |
| Working memory (four) | 163 | 14.2 | 3 |
| Retrieval gate and reply (nine) | 172 | 17.8 | 3 |
| Semantic and episodic (nine) | 157 | 18.5 | 1 |
| Skills and consolidation (nine) | 236 | 20.2 | 1 |
| Ops extras (four) | 167 | 11.7 | 1 |
| Test battery | 81 | 10.6 | 2 |
| Browser e2e fixes | 80 | 48.7 | 1 |

The first build took 177 steps and 26 minutes for one feature. Once the Pocock workflow and the code map were in place, turns carried four to nine features each in 12 to 20 minutes: about 2 to 3 minutes per feature, against 8 to 13 for the single-feature turns before. Full eval runs fell from 8 to usually 1 per turn. The e2e fix turn is the outlier: two test runs hung on a port test until their time limit, which Alfred then found and fixed.

## Research findings

The upgrades come from about 45 searches across the 15 boxes on the overview chart. The common thread: keep the always-loaded context small and cache-stable, never let untrusted text act, store memory with provenance and time, and measure every change against a stored baseline. Numbers marked vendor or authors are self-reported.

| Component | State of the art in one line | Upgrades Alfred builds | Key sources |
|---|---|---|---|
| Gateway | One long-running gateway owns sessions, identity and one event schema for every channel | Input limits, idempotency and a per-session queue, trust tag, one event schema, identity map | Codex App Server, OpenClaw |
| Working memory | Context is a finite budget; stable prefix first for the cache; long always-on instruction files cost more without gains | Cache-stable order, per-block budgets with a manifest, always-loaded lint, spotlighting, big-result offload, stale-result clearing | Anthropic context engineering, AGENTS.md study, prompt caching |
| LLM agent | Simplest loop that works; escalate mid-task on a signal rather than route everything up front (vendor) | Loop guard, sticky routing, retry and fallback, effort by size, escalate on signal, routing replay, hard turn budget | Building effective agents, RouteLLM, advisor strategy |
| Tools | Few token-efficient tools tested with evals; approvals by policy; the lethal trifecta as the threat model | Approval queue, ladder, secrets guard, error lint, pagination, schema cost, policy rules, trifecta taint, per-tool evals | Writing tools for agents, lethal trifecta, Pydantic AI deferred tools |
| Reply | Commit only what was delivered; verify claims against tool evidence | Claims need evidence, channel shaping, sources line, delivered not generated | Chain-of-Verification |
| Retrieval gate | Gate retrieval by query complexity; give the model a search tool when the gate says no | Rules-first pre-gate, gate cache, labelled accuracy set, search_memory tool, time-aware queries | Adaptive-RAG, When to Retrieve |
| Procedural | Skills load by progressive disclosure, triggers are tested, edits are itemised | Trigger coverage, usage log, skill lint, delta edits | Agent Skills, ACE |
| Semantic | Atomic facts with ADD, UPDATE or NOOP at write time; bi-temporal, invalidate rather than delete (authors) | Bi-temporal facts, write-time decision, RRF hybrid ranking, recall set | Mem0, Zep |
| Episodic | Relevance plus recency plus importance; long-context models drop about 30 percent on multi-session recall (independent) | Structured episodes, scored recall, time-scoped recall, LongMemEval-style eval, size report | Generative Agents, LongMemEval |
| Consolidation | Runs offline when idle or when enough has built up; memory injection attacks are real | Importance trigger, provenance, quarantine, dry run, contradictions to the owner | Sleep-time compute, MINJA |
| Trace | OpenTelemetry GenAI conventions (still in development) | GenAI names, gate and memory events, config hash | OTel GenAI agent spans |
| Observability | Sessions, filters by cost, latency and errors, datasets from production traces | Trace search, slow-turn explainer, promote to eval, failure signals, cost by config, workshop stats page, plan usage meter | Langfuse, Phoenix |
| Evals | Regression near 100 percent, capability suites that graduate, pass^k, judges calibrated against humans | Capability suites, flaky detector, pass^k, judge calibration, golden trajectories, outcome graders | Demystifying evals, tau-bench |
| Release | Fail on any case that flipped, shadow-run before switching | Baseline-diff gate, shadow replay, release record | promptfoo action, GEPA |
| Self-memory | Small file-based self-knowledge; self-change only through an eval-gated sandbox | Reflector, curator, workshop playbook and checker, scoreboard export, weekly proposals, retro, what's new, self map | Darwin Goedel Machine, Claude Code memory, ACE |

The coding workflow follows Matt Pocock's published skills: frame the task, slice it vertically, red-green-refactor per slice, guardrails. Alfred's version is written in his own words.

## Skipped or still queued

Butler voice: dropped at your request; you will do it yourself.

Font swap: held until you say yes to the licence.

Prompt caching switched on: the prompt order is ready, but turning caching on changes the guarded loop, so it needs your yes and an eval first.

MCP and treg results are not yet spotlighted as data; the approval queue already treats them as untrusted.

Discord and WhatsApp replies are not yet shortened per channel the way voice and phone are.

The date filter works on local episodes only, not on Notion episodes or facts.

The claim check catches only the phrasings it knows ("Done, it's in your diary" passes).

Diagram checks that need Node (the wire numbers, the LLM Ops layout) skip on this Mac; Node is not installed.

Duplicates built once: time-scoped recall served both the retrieval gate and episodic memory (rows 65 and 76). Nothing else overlapped, and no turn failed twice, so nothing was skipped for failure.

## What needs your hands

Decisions

Merge PR 4 into main when you are happy; nothing was merged to main.

Font licence: the Sonar redesign keeps today's fonts until you say yes to the swap.

Prompt caching: the prompt is now ordered for caching, but switching caching on changes the guarded loop, so it waits for your yes.

Settings that are off until you switch them on

ESTATE_LADDER (permission ladder), ESTATE_SCHEDULER (scheduled checks), ESTATE_NOTIFY (nudges), and ESTATE_DAILY_TOKENS (the daily token meter's limit). The approval queue (ESTATE_APPROVALS) is on by default.

Things to check

CI: GitHub Actions had a major outage from about 19:20 UTC; the push at a4d629b failed to start and later pushes have no runs. Every merge passed lint and the full eval suite locally. Re-run the validate workflow once Actions is healthy.

Gate accuracy: run make judge once so the Gate audit page shows the model's score on the 50 labelled messages.

Effort by size: the thinking and output budgets are passed as environment variables to the plan route; whether the Claude plan honours them is not yet verified.

Test edits Alfred flagged: fourteen older evals that opened with "hi" or "hello" had their first message changed, because the gate's new rules skip greetings. Worth a glance.

Phone access from outside the Mac needs a tunnel that forwards only /phone/.

A second dashboard on port 7778 (pid 25703) is left over from an earlier session; stop it if you do not need it.

One shared-scope clash: toggleJudge is defined in both compare.js and judgment.js; it is allow-listed in the new globals test until one is renamed.

Playwright: its headless Chromium is now installed in ~/Library/Caches/ms-playwright for make e2e; it is a dev-only extra, never a default dependency.

Gmail sign-in: the reader is built and tested offline; it needs your own sign-in before it reads real mail.
