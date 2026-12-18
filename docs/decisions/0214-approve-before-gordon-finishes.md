# 0214: The owner may approve a merge card before Gordon finishes

Written by Claude Code, not Fox.

On 12 December the owner swiped right on PR 165's merge card while Gordon's review was still running. The phone showed only a toast, "PR 165 is waiting for the blind review", and nothing merged.

## Chosen

A merge card whose review is still pending is treated like a blocked one (decision 0213). The card says "Gordon is still reviewing", approving it asks "Gordon hasn't finished reviewing this. Approve anyway?", and yes sends the explicit override. `ship.overridable` is the one test of which cards take it: a block, or a review still pending. `ship.merge` still reads the flag only from the stored card. The merge writes an overrule row on Gordon's record, "Approved by the owner before Gordon finished his review."

## Why

The owner merges; Gordon advises. Waiting is his choice to make, and the card should never leave him with a toast and no way forward.

## Second choice

Hold the swipe and merge on its own once Gordon's review finishes. Rejected: a pass would merge without the owner seeing the verdict, and a block would silently drop his approval.
