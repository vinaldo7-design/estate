# 0076: The ship path: Fox pushes and opens a PR, Mr Nair's mr merges

Date: 2026-12-10. Written by Claude Code, not Fox (Phase 4 of the Fox plan, built directly for speed).

## The task

Until now nothing in the repo pushed, opened a pull request, merged or restarted. Done means:
- Fox ships a job himself.
- A blind review and Mr Nair's mr stand between him and the live code.
- The restart waits for idle.
- A failed smoke check rolls back.

## Chosen

- **Two tools for Fox**, `ship_push` and `ship_open_pr` (`estate/runtime/ship.py`). Every command is built from constants, as `estate/tools/github.py` does it.
  - The push goes only to `claude/project-thread-yhmc9f`, and is refused from any other branch.
  - The PR is a draft into `claude/project-thread-u075po`, and its body opens with the two attribution lines.
  - Opening is refused until the branch on the remote is the commit in the workshop copy.
  - `.git` is now on the workshop's protected list, so his file tools cannot write it.
- **A merge card.** Opening a PR runs the deterministic suite and queues a `merge_pr` request in the approval queue. The request holds the PR, the reviewed commit, the test counts and the blind review's verdict, which starts as pending.
  - The reviewer gives the verdict with `scripts/ship_review.py`.
  - A newer push supersedes an older card.
  - No rule can approve a merge: `approvals.add_rule` refuses an allow rule that matches `merge_pr`.
- **The merge, only inside an approval.** Mr Nair approves the card on the Approvals page, or types "mr" or "m&r" to Alfred. Before the card is claimed, the approval is held until the review says approve, so an early mr does not use the card up. The merge is refused without the approval id, when the review is not approve, or when the PR moved after the review. Fox never merges.
- **After the merge:**
  1. The live checkout is fast-forwarded and a restart request is written.
  2. The supervisor restarts once no turn is running and no call is live, then runs the smoke check, and rolls back when the check fails.
  3. `ship.settle` reads the supervisor's log and marks the job live, or marks it failed with the reason.
- **The job board** carries the PR, the card, the merge commit and the restart time. It moves through in_review, awaiting_mr, merging, restarting, then live or failed.

## Why

The plan's rule is that nothing merges until a blind reviewer has read it and Mr Nair says mr. Each guard here makes one way around that rule impossible in code, and an eval pins each one. A bare repository stands in for GitHub, so the whole path, from brief to live and from brief to rollback, runs offline.

## Second choice

- **Let Fox call `gh pr merge` behind an approval.** It lost because the merge would then be a model's tool call. Here it is the harness's own step, inside Mr Nair's verdict.
- **Merge without fast-forwarding the live checkout,** and let the supervisor pull. It lost because the supervisor imports nothing from estate and runs only two git commands. Pulling would widen it.

## Still needs Mr Nair

The supervisor is not installed: `scripts/install_supervisor.sh --yes` is his to run. Until he runs it, a restart request waits, and the job stays at "restarting".
