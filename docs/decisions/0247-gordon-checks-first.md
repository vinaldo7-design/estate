# 0247: Gordon checks before the owner sees a card, and a failure goes back to Fox

## Chosen

The path from "Fox, build X" to shipped runs in this order. Fox builds; his
merge card waits as "checking", out of the owner's sight. The house runs the
deterministic suite at the PR's head in a clean worktree, the suite at the
trunk when something failed, and reads GitHub CI (`check_run.py`). Gordon
reads only the job's diff and judges each Done means line; every line he
fails gets an independent second look that must name the file and line, or
it becomes a note. Only verified problems fail the check: a Done means line
not met, a test deleted or switched off, a test failing on the PR but not on
the trunk, a red CI check. A pass releases the card to the owner. A fail
drops the card and queues the job again with Gordon's problems as Fox's fix
brief, which tells him to push back with evidence rather than change working
code. After three rounds, or a round that fixed nothing, the PR reaches the
owner marked stuck. The owner's approve merges; `ship.merge` no longer reads
Gordon's verdict. Every step goes to a log the Builds page and the phone show
live.

## Why

From PR 180 to 199 almost every Fox PR reached the owner and was then
blocked by Gordon, often on false alarms, and the owner had to approve
anyway. The research the owner asked for on 2026-12-14 backs the shape: the
evaluator-optimizer loop (Anthropic, Building effective agents), reviewers
that verify findings against how the code behaves and favour precision over
recall (Anthropic's Code Review, OpenAI's code verification), a human as the
last gate with a fresh check on every push (GitHub's coding agent). Two 2026
preprints (arXiv 2609.32616, 2610.34654) found that coding agents accept
mistaken criticism and damage correct work, which is why only verified
problems loop back and Fox may push back.

## Second choice

Keep the card visible from the start and let Gordon's verdict arrive on it.
Rejected: it is today's order, the one the owner asked to change.
