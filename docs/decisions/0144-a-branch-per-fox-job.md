# 0144: Each Fox job builds and ships on its own branch

Date: 2026-12-11. Built by Claude Code on Mr Nair's "fix this".

## Frame

Fox pushed one branch, `claude/project-thread-yhmc9f` (decision 0076), and `ship_open_pr` updated the one PR open on it. Queued jobs therefore stacked into a single pull request unless Mr Nair shipped between them, and one ship merged all of them.

## Chosen

- **A branch per job.** When a job starts, the dashboard moves his workshop copy onto `claude/project-thread-yhmc9f-job-<id>` (`ship.start_job`), from where the copy is. Fox still cannot switch branches himself.
- **The push and the PR follow the copy.** `ship_push` pushes the branch the copy is on, and is refused unless that is the old branch or a job branch. `ship_open_pr` opens or updates the PR whose head is that branch. So each job gets its own PR, its own merge card, its own Gordon gate and its own ship.
- **Uncommitted work is never moved.** A copy with uncommitted changes stays on its branch, and the job ships from there.
- **Order is kept by ancestry.** A job's branch starts from the previous job's commits, so a later page still has the shell it builds on. Until the earlier PR merges, the later PR also shows the earlier commits; after the merge it shows only its own.

## Why

One PR per job is what makes each ship a real decision, and what lets his efficiency be read per job.

## Second choice

Branch each job from the trunk. Cleaner PRs, but a step that needs the step before it would not build until that one merged, and the queue would stall overnight.
