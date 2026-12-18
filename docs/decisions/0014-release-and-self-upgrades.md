# 0014: Release and self upgrades: baseline gate, canary, release record, scoreboard, proposals, retro, what's new, self map

Component upgrades, turn 3 of 11. The owner asked for three release pieces and
five self-memory pieces, after promptfoo's and Braintrust's baseline
comparison (a case that flipped fails, whatever the total), shadow runs before
a switch, the Darwin Goedel Machine's rule that self-change goes only through
an eval-gated worktree, and Claude Code's MEMORY.md index.

## Spec

1. `make gate` keeps per-case results (pytest's junit XML) and closes on any
   case that passed at the last open gate and fails now, not only on a lower
   total. It prints passed, failed, median latency and tokens per turn,
   before and after. Files: `estate/ops/release_gate.py`.
2. `make canary` replays every golden fixture against the current prompt and
   tools in a throwaway home, with every write tool stubbed, and lists each
   call whose tool, arguments or outcome changed. Files: `estate/ops/canary.py`.
3. Each gate run appends a release record (config hash, eval counts, cost per
   turn, commit, rollback command) to `<home>/releases.jsonl`; the Evals page
   lists them. Files: `release_gate.py`, `observability.py`, `js/observe.js`.
4. `make eval` also keeps each test's last result, commit and date in
   `self.db` (`test_results`) and exports them to `<home>/self/scoreboard.json`;
   the self card cites the latest run. Files: `selfmem.py`,
   `evals/scoreboard.py`, `self_card.py`.
5. `make propose` writes `docs/journal/proposals.md`: up to five next
   workshop tasks, ranked, each with its evidence. It never starts a turn.
   Files: `estate/runtime/proposals.py`.
6. When a workshop turn ends, the reflector adds its steps, minutes and eval
   counts to its journal entry in `self.db`. Files: `selfmem.py`, `reflector.py`.
7. A What's new page lists the build journal newest first, one line each
   with outcome and commit. Files: `views/whatsnew.js`, `self_view.py`.
8. The Graph page's self cluster gets the journal entries, linked to the
   decisions and files they relate to. Files: `self_view.py`, `views/alfred.js`.

Done means each has a deterministic eval, `make eval` is green, and each is
its own commit.

## Chosen

- The gate's baseline is the per-case result of the last **open** gate, kept
  in `<home>/gate_cases.json`. A closed gate does not replace it, so running
  the gate again on a broken tree still names the flipped case.
- The canary reuses the golden fixtures and a scripted model inside
  `estate/ops/canary.py`; write tools are replaced by stubs that answer
  "Stubbed" and touch nothing.
- Release records are one JSON line per gate run, open or closed. The rollback
  command is `git revert --no-edit <last open commit>..<this commit>`, which
  undoes everything since the last good gate without rewriting history.
- The per-test scoreboard is one row per test id (upsert), not one row per
  test per run: the history per run already lives in `eval_runs`.
- A retro joins a journal entry by time: the newest entry without a retro that
  was imported after the turn started and is dated the day the turn started.
  The journal file is written inside the workshop copy and only imported once
  merged, so each side attaches whichever arrives second. The join can be
  wrong: a turn that writes no journal entry takes the next entry imported
  that day. The retro's turn id is kept beside it, so a reader can check.
- The gate's baseline is left alone when no case result could be read, and a
  case skipped at an open gate keeps the pass it had (review, 2026-12-08).
- Two test ids that the privacy gate cuts to one keep the worst result, and a
  whole run deletes the rows of tests it no longer has (review, 2026-12-08).

## Why

A lower total is the wrong signal: one fixed test and one broken test leave
the total unchanged and the gate open. Keying the baseline on the last open
gate makes the check idempotent. Per-test upsert keeps `self.db` at one row per
test (about 2,200) instead of 2,200 a run.

## Second choice

- Diff against the last gate run of any verdict (what "since the last gate
  run" says literally). Rejected: the second run on a broken tree would
  compare fail with fail and open.
- Write the retro from `estate/runtime/workshop.py` at turn end. Rejected: it
  is protected, and the reflector already reads the same turn back from the
  trace after it ends.

## Measurements

Each number was taken before the edit and again after it, from the code or the
eval that pins it.

| # | Measure | Before | After | Why this design, what it gains |
|---|---|---|---|---|
| 1 | Flips caught when the total is unchanged (one test fixed, one broken) | 0 of 1: the gate read the exit code and the summary line only | 1 of 1 (`test_release_gate.py`) | Per-case junit XML over parsing `-q` output: stdlib, exact ids, no plugin. |
| 1 | Case results kept per gate | 0 | every case of the run (about 2,250) | The baseline is the last open gate, so a re-run on a broken tree still closes. |
| 2 | Writes a fixture replay makes | the real write tools ran (into a throwaway home) | 0: every `approvals.WRITES` tool is a stub | A shadow run that writes nothing can be pointed at any prompt or model. |
| 2 | Golden fixtures replayable with a readable change list | 0 (pytest only says pass or fail) | 1 fixture, 6 calls | Reusing the golden fixtures over new canary fixtures: one set to keep. |
| 3 | Fields recorded per gate run | 4 (`deterministic`, `judge`, `suites`, `ran_at`) | 10, adding commit, verdict, config hash, flipped cases, turn stats, rollback | JSON lines over a table: the Evals page already reads JSONL from the home. |
| 4 | Rows per test in self.db | 0 | 1 per test (upsert), about 2,250 | Upsert over a row per test per run: 2,250 rows, not 2,250 more each run. |
| 4 | Self card lines citing the scoreboard | 0 | 1 (about 120 of 2,400 characters) | A line, not the table: the card has a cap. |
| 5 | Evidence kinds the proposals read | 0 (no `make propose`) | 5, at most 5 tasks | Fixed weights over a model ranking: the order can be checked by hand. |
| 6 | Retro fields on a journal entry | 0 | 8 (steps, minutes, full and quick evals, commits, eval runs, last passed and failed) | Join by time over a key in the file: a workshop turn cannot know its own turn id. |
| 7 | Journal entries readable one line each | 0 (whole cards on the Alfred page) | all 13, each at most 160 characters | A page of its own, as the owner asked, reading one new route. |
| 8 | Node kinds and edge kinds on the self map | 5 kinds, 3 edge kinds | 6 kinds, 4 edge kinds (`records`) | Journal entries join decisions to files through the session that made both. |

Eval counts: 2202 passed before (docs/status.md at the start of the turn);
2232 passed, 0 failed, 214 skipped after (scoreboard run 54).
