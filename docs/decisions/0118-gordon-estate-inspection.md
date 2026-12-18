# 0118: Gordon's Estate inspection

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Mr Nair asked for more from Gordon as the Estate's inspector. He wants Gordon to lint the code, keep sprawl and dead code out, check that Fox is not building nonsense, and check that Alfred runs a clean and tight ship. Gordon's walls stay as they are: he changes nothing, and a verdict is information.

## Chosen

- **One daily inspection, decided by code.** `gordon/estate.py` records a verdict (check `estate`) for each of these, then writes `reports/estate-<day>.md`:
  - **lint:** ruff over `estate/`, `evals/` and `scripts/`.
  - **dead code:** module-level functions and classes whose name appears nowhere else in the code, the evals, `pyproject.toml` or the Makefile.
  - **big files and long functions:** files over 800 lines and functions over 80 lines.
  - **each Fox build that went live in the last day:** did it touch only the files its slices allowed (docs excepted), and did added code come with a change under `evals/`?
  - **Alfred's tight ship:** more than 10 percent of his tool calls failing in the last day is a fail, and so is any in-tray request left pending more than three days.
- **watchdog (added after his "what else can he police?"):** a scheduled check not run for two of its intervals, a check that failed in the last day, or a failed night run of Selina's is a fail. It reads `nudges.db` and her `oracle.db`, read-only.
- **spend:** each agent's tokens in the last day against its daily mean over the week before. Over three times that mean and over a million tokens is a fail. It reads `usage.jsonl` only.
- **Old debt is listed; new debt is red.** Dead code and sprawl are compared with the last inspection's snapshot. A new dead name or a new oversized file or function is a fail. The first inspection sets the baseline and says cannot_tell. An offender is matched without its line number or size, so a function that moved or grew is the same offender.
- **Two more fixed commands, both in `profile.py`.** These are ruff check with `--no-cache` (it writes nothing to the repo) and `git show --numstat` of one hex commit id. The wall 5 test still allows no process anywhere else in his package.
- **A nudge when something fails.** He fixes nothing and asks no one to.

## Why

Every one of these questions can be answered by counting, so no model is needed and no verdict can be talked round. Comparing with yesterday keeps the report useful. If an old 3,000-line file showed red every day, it would teach everyone to ignore red.

## Second choice

Have Gordon file cleanup jobs for Fox. That would give an inspector a lever on the work he inspects, which his walls forbid. The report is there for Mr Nair or Fox to act on.

## Open

- The first read of the real Mac (11 Dec, 03:20 SGT) passed the watchdog and Alfred, and failed spend: Fox had used about 397 million tokens in the day with nothing the week before. Cached reads count as tokens in the ledger, so the number overstates the cost.

- Dead-name detection errs towards "alive": a name used in any string anywhere counts as used, so a dead function sharing a common name is missed.
- The thresholds (800 and 80 lines, 10 percent) are first guesses.
- On the first run against this repo it listed 8 big files, 30 long functions and 1 dead name. Ruff was clean apart from his own new file, which was fixed.
