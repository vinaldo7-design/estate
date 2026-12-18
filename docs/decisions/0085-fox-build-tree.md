# 0085: Fox as head engineer of a two-level build tree

Date: 2026-12-10. Written by Fox. The owner approved it that day ("yes queue it up").

## Frame

Fox plans a job on Fable and splits it into slices. Each slice names the files it may touch, what done means and the one test that proves it. Workers build one slice each, in their own worktree from the pool (decision 0080), each as its own plan-route turn on one model. A reviewer reads each slice's diff against its done line. Fox alone commits, merges the passed slices in the order he gave, and runs the suite once. A slice that fails steps up one tier, and after Fable it comes back to Fox. Every slice is a row on the job board, drawn under its job on the Builds page.

Files: `estate/runtime/tree.py` (new), `estate/runtime/jobs.py`, `estate/runtime/fox.py`, `estate/runtime/recipes.py`, `estate/tools/fox_desk.py`, `estate/ops/dashboard.py`, `estate/ops/static/views/builds.js` and `builds.css`, `evals/deterministic/test_build_tree.py` (new), and the docs. `estate/loop/agent.py`, `plan_route.py` and `workshop.py` are not touched.

Done means the evals in `test_build_tree.py` pass: the split refuses overlapping files; one model per subtask; a failed slice steps up exactly one tier; Fox is the only committer; slices merge in order.

## Chosen

- **One module, `estate/runtime/tree.py`, on top of the pool.** `split` checks the slices, `run_tree` builds them, and `tools()` gives Fox one tool, `build_slices`. The pool still owns worktrees, branches, the lock and the merge.
- **A slice** is `name`, `files`, `done`, `test`, and optionally `brief` and `size`. `split` refuses a slice with a field missing, a test outside `evals/deterministic/`, a test file that is not among its files, and any two slices whose files overlap. A folder overlaps every file under it.
- **One model per subtask.** A worker is one `plan_route.run_turn` on one model. A retry is a new turn. Fox's own turn never changes model, so its prompt cache holds. The first tier is read from the slice: `size` if Fox gave it (tiny is Haiku, small is Sonnet, large is Opus), otherwise Sonnet for one or two files with a short done line and Opus for the rest.
- **The ladder is Haiku, Sonnet, Opus, Fable** (`tree.LADDER`). A slice whose worker crashes, changes nothing, strays outside its files, fails its test or is refused by the reviewer is rebuilt from a clean worktree one tier up, with the reason in its brief. After Fable the verdict is `back_to_fox` and Fox decides.
- **The reviewer** is its own plan-route turn on Sonnet with Read, Grep and Glob only. It gets the done line, the file list and the diff, and its first word is APPROVE or REJECT.
- **Fox is the only committer.** The worker's hook refuses `git commit` and any Edit or Write outside the slice's files. If a worker commits anyway, its commits are undone with a soft reset and the change is judged as a diff. A diff is read without rename detection, so a file moved in from outside the slice counts as the deletion it is. Only after the test and the review pass does the harness commit the slice, under the workshop copy's own git identity, the one Fox's commits carry. Passed slices merge with `--no-ff` in the order Fox listed them, and the deterministic suite runs once, in Fox's copy, after the last merge.
- **Fox plans on Fable.** `jobs.pick_model` sends a brief that asks for slices or a build tree to Fable, and `build_slices` refuses when the job on the bench runs on another model.
- **The job board** gains a `slices` table in state.db: job, name, files, done, test, model, steps, minutes, step-ups, verdict and reason. `GET /api/builds` adds each job's slices, and the Builds page lists them under the brief.
- **Plan route only.** `build_slices` refuses on any other provider.

## Why

Slices that cannot touch each other's files merge without conflict, so parallel work is safe by construction, not by luck. A cheap model does the mechanical slices and a dearer one is spent only where the cheap one failed, with the failure in hand. Keeping the commit with Fox means the history has one author and nothing unreviewed lands on his branch. One suite run at the end, not one per branch, is where the time is saved: `pool.run_parallel` runs the whole suite in every worktree.

## Second choice

- **Switch Fox's own model per step** (Fable to plan, Sonnet to edit). The Fox plan already refused it: a prompt cache belongs to one model, so every switch pays for a fresh prefix.
- **Let workers commit and squash afterwards.** Simpler, but a worker's commit message and author would be on a branch Fox keeps when a merge fails.
- **Extend `pool.run_parallel`.** Its gate is the whole suite per branch and it has no review step or retry. `build_in_parallel` stays as it is for jobs that want that gate.

## Not done

- Slices are written to the board when the tree finishes, not while it runs.
- Nothing here has run on a real worker: the evals use stub workers, a stub reviewer and a stub suite.
- The phone does not show slices.
