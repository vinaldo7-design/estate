# 0213: A blocked card says why, and the owner can approve anyway

Date: 2026-12-12. Written by Claude Code, not Fox. The owner could not approve PR 159: Gordon blocked it and the card did not say why. Gordon's record also held stale and false fails.

## Chosen

- **The reason is on the card.** `estate/runtime/gate_card.py` turns Gordon's failing lines into one or two plain sentences (never cut mid-word) and a list of every line with a plain word (Passed, Failed, Could not tell). The phone shows the sentence on the card and "See Gordon's full verdict" opens the list. The server builds both (`gate_card.annotate`, in the approvals listing); the phone only draws them.
- **Approve anyway.** Approving a blocked card on the phone asks "Gordon blocked this because ... Approve anyway?". On yes the phone sends `{"override": true}`. The dashboard sets the flag on the stored card only for a blocked card and only after the verdict lock is held, and `ship.merge` reads it from the stored card, so a blocked card without it is still refused and an edit cannot add it. The override is logged as an overrule row in Gordon's store (check review, subject `PR N`, item `overruled`, verdict fail, "Approved by the owner over Gordon's block.") and as the approval's reason. This is the overrule that decision 0207 reads from the card.
- **Gordon's false alarms.**
  - A test that skips only when node is missing (`needs_node`, `skipif(NODE is None`) is not a switched-off test: CI installs node. Real skips and deleted tests still flag.
  - The diff he reads is 300,000 characters (was 60,000), so a PR of 1,500 changed lines fits. A bigger one is not cut at the end: he gets the list of every changed file, then whole files in the order the Done lines point to them, and the paths left out are named.
  - A PR the owner merged or overruled drops off the "what failed?" list, read from the approval cards (approved, or closed as already merged), jobs past the merge, and overrule rows.
  - "What failed?" and his desk count through `gate_card.failing`, so the number is the same. His desk had read 60 rows and the list 1,000, which is how he said 11 when the list held 10.

## Why

A block the owner cannot read is a wall, not a review. He is the one who ships, so Gordon's word has to be visible and overridable, and an override has to leave a trace. Stale and false fails teach him to ignore the gate.

## Second choice

- **Let Gordon re-review until the card passes.** It keeps the gate pure, but it wastes a Fox turn on a disagreement the owner can settle in one tap.
- **A separate "override" button on the card.** Clearer, but a second control on a small screen; the swipe and Approve button already mean approve, so they ask first instead.
