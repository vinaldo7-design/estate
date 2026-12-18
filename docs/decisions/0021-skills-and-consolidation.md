# 0021: Procedural memory (skills) and consolidation

Component upgrade 10 of 11. Status: built on `alfred/scoreboard`.

## Spec

Skills get tested triggers both ways, a usage log, a lint with sentences that
say what to fix, and edits that change named bullets instead of rewriting a
file. Consolidation runs when enough has accumulated (or the chat went idle),
every fact names the episode it came from, a fact only third-party text
supports waits for the owner, a dry run shows the next batch, and a fact that
contradicts one the owner confirmed waits for the owner instead of replacing it.

Files: `estate/memory/procedural/loader.py`, `scripts/validate_skills.py`,
`skills/*`, `estate/tools/memory_admin.py`, `estate/runtime/approvals.py`,
`estate/memory/consolidation.py`, `estate/memory/semantic/store.py`,
`estate/db.py`, `estate/memory/__init__.py`, `estate/ops/ledger.py`,
`estate/ops/dashboard.py`, dashboard views, the Makefile.

Done means each item has a deterministic eval and the full `make eval` passes.

## Chosen

1. **Trigger coverage.** `test_skill_triggers.py` gains `NOT_MESSAGES`, three
   or more near misses per skill, and a test that fails any skill on disk with
   fewer than three of either kind.
2. **Usage log.** `ledger.skill_usage` reads the traces: loads per skill, how
   many of those turns went well (no thumbs down, no claim correction, which
   app.py now traces as a `correction` event), the last load, and a flag for
   30 days unused. Shown on the Skill trace page. Nothing is removed.
3. **Skill lint.** `loader.lint` is the one rule set, used by
   `scripts/validate_skills.py` and `create_skill`: body over 80 lines, no
   `Use when` line, or a description under five words each fail with one
   sentence on what to fix. `create_skill` adds the `Use when` line itself.
4. **Delta edits.** A new `edit_skill` tool replaces, deletes or adds named
   bullets in a skill the owner's home holds. It never takes a whole body.
   The approval queue shows the diff it would make.
5. **Importance trigger.** `consolidation.exchange_importance` scores each
   user message with rules (no model call). A batch is due when the sum
   reaches 1.0, when the chat went idle for 30 minutes, or at a backstop of
   three times the old batch size. `ALFRED_CONSOLIDATE_TRIGGER=count` keeps
   the old every-N rule.
6. **Provenance.** Facts gain `episode_ids`. Consolidation writes the episode
   first (a short one from the subjects when the summariser gave none), so no
   fact it writes lacks a source. A repeat adds the new episode to the fact.
7. **Quarantine.** A fact from a batch that read mail, the web or GitHub,
   whose words the owner did not say in that batch, goes to a new
   `pending_facts` table. The prompt never reads that table, so it is never
   used until the owner confirms it on the Memory page.
8. **Dry run.** `kept_if_due(..., dry_run=True)` runs the summariser and every
   filter and returns add, update, skip, quarantine and contradiction rows
   without writing. `make consolidate-preview` prints it.
9. **Contradictions.** Facts gain `confirmed` (save_note and a confirm on the
   Memory page set it). A consolidated fact that would replace a confirmed one
   goes to `pending_facts` with `contradicts` set; the Memory page asks the
   owner, and the scheduler's nudge names the count.

## Why

Rules over a model call for importance and quarantine: free, the same answer
every time, and each verdict can be read. A separate pending table over a
status column on facts: eleven queries read open facts, and a table the
prompt never reads cannot leak through a query someone forgets to change.

## Second choice

A per-exchange importance call to the small model (rejected: it would cost a
call per turn to save a call per batch). A status column on `facts`
(rejected above).

## Before and after

`make eval`: 2,456 passed before, 2,522 after, 0 failing either time.

Measured with `evals/deterministic/test_zz_baseline_tmp.py` (uncommitted):
30 scripted exchanges, three of them important, at the default batch of 6.

| Item | Before | After |
|---|---|---|
| 1 | 6 skills, 0 with should-not-load messages | 6 of 6 with three each way; 18 near-miss tests |
| 2 | no usage figures | loads, went well, thumbs down, corrected and last load per skill |
| 3 | 0 of 6 skills have a when-to-use line; the lint checks length only | 6 of 6; three rules, each failure a sentence |
| 4 | changing one bullet rewrites the whole file: 15,186 bytes across the 6 skills | 1,062 bytes (7%), the bullet lines only |
| 5 | 5 summariser calls, 2 on batches with nothing important; important facts waited 3, 5 and 1 exchanges | 3 calls, 0 on such batches; waited 0, 0 and 0 |
| 6 | 0% of consolidated facts name an episode | 100% |
| 7 | 3 of 3 facts only mail, web or GitHub said reach the prompt | 0 of 3; they wait on the Memory page |
| 8 | no preview | `make consolidate-preview` |
| 9 | a confirmed fact is replaced silently | it stays; the new one waits for the owner |

## Review

The reviewer found, and each was fixed with an eval before the last commit:
a confirmed fact was never queued for Shared Memory; a fact the store already
held was quarantined again, and every batch that read the same page added
another waiting row; `owner_said` passed an injected address or link when the
owner had typed the surrounding words (every number, address and link must
now be in the owner's text); the spotlight tag path read any source and the
owner's own pasted text; and `edit_skill` split nested bullets from their
parent, matched bullets in code fences and the frontmatter, could not name
a bullet that prefixes a longer one, and broke numbered lists on an add.
"Idle" means the first message after a 30-minute gap: nothing runs on a timer.

## Left open

- A fact the owner said in a batch that also read a web page is kept, by a
  word-overlap rule: the owner typing half a page's words would let it through.
- MCP and treg results are not quarantine sources yet.
- The Notion episode store has no local id, so facts consolidated beside it
  carry no episode id.
- Research findings from web search now wait for the owner too; the report
  itself still goes to Shared Memory whole.
