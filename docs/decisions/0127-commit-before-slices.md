# 0127: Slices are not cut while Fox has uncommitted work

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for fixes that make Fox faster and more token efficient.

## Frame

A worker's worktree is cut from Fox's last commit. Read from the `slices` table on 2026-12-11: of nine slice records that came back to Fox, four say "the worker changed nothing" (jobs 8, 11 twice, 13) and one was refused by the reviewer because "`docs/decisions/0092-estate-memory.md` is not in this worktree". The trace of job 11 shows why. Fox had written decision 0090 and not committed it. The slice told the worker to build "exactly the shape in" it. The worker on Opus looked for the file for twenty seconds and stopped; the harness stepped the slice up to Fable, which did the same. Fox then committed and built both slices again.

Each of those was two wasted worker runs and one more round for Fox.

## Chosen

`pool.all_committed(repo)`: `build_slices` and `build_in_parallel` refuse, before any worktree is cut, when `git status` shows uncommitted work in Fox's worktree. The refusal names up to five files and tells him to commit and call again.

## Why

Fox cannot tell from inside his own worktree that a worker will not see a file. The harness can, in one `git status`.

## Second choice

Copy Fox's uncommitted files into each worktree. A worker's change is taken as the diff against the base commit, so the copied files would show up as the worker's own work and fail the "outside its files" check.

## Not done

- A file that git ignores is not seen by this check, and a worker does not get it either.
- The step-up after "the worker changed nothing" still goes to the next tier. A worker that changed nothing for a reason a bigger model cannot fix could go straight back to Fox; there is too little data yet to tell those apart.
