# 0012: Regression and capability suites, flaky tests, pass^k, judge calibration, golden trajectories

**Date:** 2026-12-08

## Chosen

The owner asked for six upgrades to the evals, taken from Anthropic's
"Demystifying evals for AI agents" (regression versus capability suites,
pass^k, outcome graders, judge calibration). Deterministic and judge evals
stay apart throughout: nothing here makes a model call from
`evals/deterministic/`, and nothing in `evals/judge/` runs in CI.

**Spec.** Six features, one commit each.

1. **Regression and capability suites.** A test marked
   `@pytest.mark.capability` is one Alfred is expected to fail today.
   `evals/conftest.py` registers the marker and deselects those tests unless
   pytest is given `--capability`, in which case it runs only them. So
   `make eval`, CI and a bare `pytest evals/deterministic` are the regression
   suite and stay at 100 percent with no change to CI (protected), and
   `make eval-capability` runs the rest and prints a pass rate. The
   scoreboard row gains a `suite` column (`regression` or `capability`) and,
   for capability runs, the passing test ids. A capability test that passed
   in each of the last 5 capability runs is listed as ready to graduate (drop
   the marker). `SelfMemory.eval_runs` reads the regression suite by default,
   so the reflector, the red-scoreboard nudge and the trend never see a
   capability run.
   Touches: `evals/conftest.py`, `evals/scoreboard.py`,
   `estate/runtime/selfmem.py`, `estate/runtime/scheduler.py`,
   `estate/ops/self_view.py`, `estate/ops/static/views/alfred.js`, `Makefile`.
2. **Flaky detector.** Each run already stores its failing test ids. It now
   also stores a short hash of each failing test's file and of each file that
   failed in the run before. A test is flaky when it failed in one run of a
   suite and was not failing in the next run of that suite while its file
   hash stayed the same. `SelfMemory.flaky()` computes the list from the rows;
   the Alfred page shows it under the scoreboard.
   Touches: the same files as 1.
3. **pass^k for judge evals.** `make judge-k K=3` (`scripts/judge_k.py`) runs
   `pytest evals/judge` K times, reads each run's junit XML, and reports per
   case and overall pass@k (passed at least once in K) and pass^k (passed all
   K times). Judge side only, never in CI. The arithmetic is tested
   deterministically on hand-made outcomes; no model is called in that test.
4. **Judge calibration.** `evals/judge/calibration/cases.jsonl` holds 30
   synthetic turns (message, tool output, reply) each with a human label,
   grounded or not. `scripts/judge_calibration.py` sends each to the turn
   judge and reports Cohen's kappa between judge and human labels;
   `evals/judge/test_judge_calibration.py` warns when kappa is below 0.6. A
   deterministic test checks the file: 30 cases, both labels present, nothing
   personal, and the kappa arithmetic.
5. **Golden trajectories.** `alfred golden save <turn_id>` reads a turn's tool
   calls from the trace and writes `evals/deterministic/golden/<turn_id>.json`:
   the message, each call's tool, arguments and outcome (ran, queued or
   refused), the approvals setting, and the reply's shape. It refuses a turn
   that holds something personal. `test_golden_trajectories.py` replays each
   fixture with a scripted model that returns the recorded calls and checks
   the harness makes the same calls in the same order with the same outcomes.
   One synthetic fixture ships.
6. **Outcome grader.** `evals/helpers.py` gains `calendar_rows`, `facts` and
   `approval_rows`: the end state in the home, read straight from its
   databases. `test_tool_trigger.py` and `test_approvals.py` use them.

## Why

- **Deselect by default, opt in with a flag**, rather than `make eval -m
  "not capability"`. CI runs `pytest evals/deterministic` and is protected; a
  marker expression in the Makefile alone would leave CI running the
  capability tests and going red. Deselecting in conftest makes every entry
  point the regression suite for free.
- **Flaky from file hashes stored per run**, rather than re-running failures.
  A rerun costs time on every red run; a hash costs 12 characters per
  failing file and finds the flake from history the scoreboard already keeps.
- **pass^k by rerunning pytest K times**, rather than a repeat plugin (a new
  dependency) or parametrising K copies (module fixtures would be shared, so
  the K samples would not be independent).

## Second choice

A separate `evals/capability/` folder. It is simpler to read, but a test
graduating would mean moving a file, which loses its history in the flaky
detector and in `git log`; removing a marker does not.

## Measured

| What | Before | After |
|---|---|---|
| Regression evals passed (`make eval`), failed | 2,142, 0 | 2,177, 0 |
| `make eval` wall time | 65.8 s | 64.9 s |
| Suites on the scoreboard | 1 | 2 (regression, capability) |
| Capability tests, pass rate | 0 | 1, 0 of 1 (0%) |
| Flaky tests the scoreboard can name | none | red-then-green with an unchanged file hash, over the last 200 runs |
| Scoreboard row cost of the flaky data | 0 | about 50 characters per failing test file; 2 characters on a green run after a green run |
| Judge runs per case in one report | 1 | K (pass@k and pass^k) |
| Human-labelled judge calibration cases | 0 | 30 (16 pass, 14 fail); kappa not measured, no key in the workshop |
| Golden fixtures replayed in `make eval` | 0 | 1 synthetic (6 calls: a read, 4 queued writes, 1 loop-guard refusal) |
| Test files asserting end state through a shared grader | 0 | 4 (6 assertions) |

What the designs gain: deselecting in conftest keeps CI green without
touching `.github/` (protected) and costs nothing at run time (64.9 s against
65.8 s, within noise); hashing failing files finds a flake from history at
about 50 characters per failing file, where re-running each failure would
cost a second pass of every red test.

## Review

The reviewer found two real faults, each fixed with a test in 2a438ef: the
`--capability` option was read without a default, so a bare `pytest` from the
repo root (where this conftest loads too late to register it) would abort
collection; and `make eval-changed` would read pytest's exit 5 as red when it
picked only a capability test. It also asked that `golden save` refuse tools
a replay would really run (the web, a shell, a Mac app) and an invalid turn
id, and that the docs say the flaky list hashes only the test file. All done.

The integrations registry is not changed, so `.env.example` is untouched.
