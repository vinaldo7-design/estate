# 0143: Gordon is the gate on Fox's pull requests, and each merge is tagged

Date: 2026-12-11. Built by Claude Code on Mr Nair's "go".

## Frame

Fox builds and opens a draft PR; a blind reviewer marks the merge card; Mr Nair's ship merges. Gordon's blind review (decision 0114) existed, but nothing ran it on Fox's PRs and its verdict changed nothing. Versions were set by hand, with no tags and no release notes.

## Chosen

- **Separation of duties.** Fox is the only one who commits. Gordon checks and never writes to the repository or merges. Merging stays Mr Nair's ship. Later, a merge on Gordon's pass may become automatic through the permission ladder; that is not built here.
- **The house runs his review, not he.** `estate/runtime/review_gate.py` runs when a Fox turn ends in review. It reads the PR's diff from Fox's copy (`git diff origin/<trunk>...<head>`), runs Gordon's review of it against the job's brief, and writes the outcome on the merge card: review "approve" and gate "pass" on a pass, review "changes" and gate "block" otherwise. Cannot tell blocks too. Gordon's own package is unchanged: it still starts no process except its fixed reads and imports nothing of the ship path.
- **A block holds.** `ship.merge` refuses a card whose gate is "block", whoever reviews it after him, and `ship.not_ready` says so when Mr Nair says ship. A new push makes a new card, and the new card gets a new review.
- **A GitHub check.** The same verdict goes on the PR's head as a commit status, context `gordon/review`, success or failure. The argv is fixed in `review_gate.status_argv`; only the commit, the state and the description fill slots. Making it a required check is a branch protection setting on GitHub, Mr Nair's to turn on.
- **No contract, still a gate** (amended 2026-12-11). Jobs queued by the house carry their brief as plain text, not a contract, and the first two (PRs 121 and 122) went ungraded. Such a job is now reviewed against its brief text, read by code (`review.from_text`): the goal is its first line, Mr Nair's words are what it quotes, and each numbered line is one line of done means. Only a job with no brief at all is left for the blind reviewer, with no status posted.
- **Versioning is a script.** `scripts/release.py`, run by `.github/workflows/release.yml` on each push to the trunk, tags the merge `v<__version__>+N` and opens a GitHub release whose notes are the PR's title and the subjects of the commits it brought in. It commits nothing. Raising `__version__` stays a person's change in a PR.

## Why

A checker who can also release is checked by nobody: a bug or a bad input in Gordon could ship anything. Kept read-only, his verdict is worth trusting, and the gate is the merge card the ship path already reads. Tags and notes are mechanical, and a script never improvises.

## Second choice

Give Gordon the merge. It saves one step, and it loses the independence that makes his pass mean something.

## Open

- Branch protection on the trunk, to make `gordon/review` required on GitHub (a setting, not code).
- How the merge card shows the gate on the Approvals page: today it shows in the card's notes.
