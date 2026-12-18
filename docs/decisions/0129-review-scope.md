# 0129: A fault outside a slice's files is left for Fox, not refused

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for fixes that make Fox faster and more token efficient.

## Frame

A worker may change only the files its slice names; the hook refuses anything else. The reviewer was told to approve only a diff that "breaks no rule in AGENTS.md", and rule 9 says to fix the doc a change makes false. So when the false doc is outside the slice, no worker can pass. Read from the `slices` table: on job 8 `consolidation-grounding` was refused for two docs outside its files, stepped up to Fable, was refused again, and went back to Fox after 220 steps and 19 minutes. On job 9 `command-page` was refused for a route in `dashboard.py`, a file another slice owned, after 121 steps and 18 minutes.

## Chosen

- **The reviewer is told the worker's limit.** A fault that can only be put right in another file is Fox's to fix at the merge: the reviewer approves if the slice's own files are right, and names each such fault on a line starting `FOR FOX:`.
- **Fox is told.** `tree.for_fox` reads those lines, the slice's record carries them as `note`, and the tree's report to Fox says "The reviewer left you this to fix" on that slice's line.
- A fault in the slice's own files is still a REJECT.

## Measured

A real diff through the real reviewer (Sonnet, the workshop's read-only hook), twice each way: the slice changes `SMALL_FILES` with a test, and decision 0085 outside the slice is made false. The old prompt refused it both times for rule 9. The new prompt approved it both times and named the doc and the line for Fox. A second diff with a fault in its own file was refused by both, and the new one still listed the outside faults.

## Why

A refusal the worker cannot act on costs a full run at each tier above, then comes back to Fox anyway. The same finding as a note costs nothing and reaches the one who can fix it.

## Second choice

Let a worker edit docs outside its slice. Two workers would then edit the same file in two worktrees, which is what the split exists to stop.

## Not done

- The note is in Fox's report and not in the `slices` table or on the Builds page.
- Nothing checks that Fox fixed what the note named. The whole suite still runs after the merges, and it catches a missing route.
