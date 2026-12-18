# 0202: The Wing's command centre: a workbench the chat drives

Date: 2026-12-11. Written by Claude Code, not Fox. Option B from the approved canvas (Fox-C2).

## Chosen

- **The chat with Fox takes 42%** on the left (his chat_log rows only, through the shell of decision 0200). The model chip shows the model of his newest job.
- **The workbench takes the rest, in four tabs.** Job: the job on the bench, its title block, its build tree slice by slice (model, steps, step-ups, reviewer verdict), its checks, the live workshop log, the change and its files, and the merge button when it waits for the owner. Board: every job by status, and the builders. Diff: the change, its files and the last test run. Recipes: the proven ones.
- **The chat drives the bench.** "show me 11", "open 11" or "/open 11" opens job 11 on the Job tab; "board", "diff" or "recipes" alone open that tab. A row on the Board opens its job.
- **The bench is the Builds page's own data and drawings** (`estate/ops/buildboard.py`, `views/buildboard.js`), so the two pages never disagree about a job.
- **Call** puts Fox's scope over the chat column; the bench stays half lit, so the owner can see what he is talking about.

## Why

Fox's work is a job in progress, so the page is a bench beside the conversation; reusing the Builds page's panels gives every figure one source and keeps the new code small.

## Second choice

- **A Wing-only build tree drawn from tree.py directly.** Closer to the canvas's look, but a second reading of the same slices could drift from the Builds page.

## Not done

- Line counts (+ and -) per file: the slices keep the files they touched, not the lines, so the Diff tab counts files.
