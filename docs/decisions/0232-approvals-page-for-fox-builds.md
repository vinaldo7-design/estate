# 0232: An Approvals page on the phone for Fox's builds

Written by Fox.

On 13 December the owner asked for a page on the phone where he can see what Fox built and what Gordon found, each in his own voice, and approve or decline it there.

Spec: a new Approvals sheet in the phone app, opened from the home menu with the count of waiting builds on it, lists every waiting Fox merge card (tool `merge_pr`, status pending), newest first. Each opens to a full-screen card: "What I built" (Fox: three to five plain sentences, one line on undoing it, one on what it touches), "What I checked" (Gordon: one word, Clear, Concerns or Blocked, then two to four plain sentences, then his full verdict lines one tap away), the plain facts (tests, PR link, job, time built), and large Approve and Decline buttons that call the existing `/phone/api/approvals/<id>/<verb>`. Approving a blocked or still-reviewing card asks "Approve anyway?" as before (decisions 0213, 0214). A missing paragraph reads "Fox is still writing this up" or "Gordon is still writing this up". Files: `estate/runtime/build_notes.py` (new), `estate/runtime/jobs.py` and `estate/runtime/gordon/store.py` (the stored paragraphs), `estate/runtime/ship.py` and `estate/runtime/review_gate.py` hooks, `estate/runtime/gordon/review.py` (the review's row id and note), `estate/ops/phone.py`, `estate/ops/static/phone/builds.js` and `builds.css` (new), `phone.js`, `index.html`, `dashboard.py` (static file map). Done means the deterministic evals in `evals/deterministic/test_build_notes.py` pass and the judge eval in `evals/judge/test_build_notes_voice.py` exists.

## Chosen

- Each paragraph is stored with the facts it describes. Fox's goes on his job's row: `jobs.build_note`, with `jobs.build_note_key` naming the job and commit it was written for, so a new push gets a new paragraph. Gordon's goes on the overall row of his newest review: `verdicts.note` in gordon.db, so a fresh review gets a fresh paragraph and an old one is never re-written. Both columns are added to an older table on first use (docs/PORT_LOG.md, 2026-12-14).
- Fox's paragraph is written when he opens the pull request (`ship.open_pr`), from his job report and the PR summary. The merge card keeps that summary, so a backfill for a card made later reads the same source; a card queued before the summary was kept reads the PR body from GitHub. Gordon's is written when his review records its verdict, from his verdict rows. Both run in a background thread on the agent's talk model, capped before the call at 400 output tokens through Claude Code's own `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, and both pass through `style.no_em_dashes` and a filter that drops file paths and confidence numbers.
- A merge card with no job has no row to keep Fox's paragraph on, so it shows the one line Fox wrote for the owner when he opened the PR, and no model is asked.
- Gordon's one word is decided by code, not the model: a failed overall verdict is Blocked, any failed line or line he could not tell is Concerns, otherwise Clear. His paragraph explains it; it cannot change it. He still writes nothing through his tools: the harness writes the note, as it writes the verdict, and the verdict itself is never changed.
- The page reads only what is stored. `/phone/api/approvals` already lists the merge cards, so it carries a `build` object on each one; no new route. A card with no paragraph yet asks for one in the background, never while the same paragraph is already being written, and a failed write is tried again after ten minutes (the backfill for older PRs).
- The page has its own files, `builds.js` and `builds.css`, as Donna's and Gordon's pages do. `phone.css` is held by another job, and the new sheet needs nothing from it beyond the shared tokens.

## Why

Writing once at the end of the job and the review means the page opens at once and costs nothing per view. Keeping each paragraph beside its facts means it is read and kept with them: the job's report and its paragraph together, the verdict and its explanation together. A word decided by code keeps the verdict honest when a model paraphrases it. A cap passed before the call bounds the spend; a check after the reply could only notice it. Reusing the approvals listing keeps the phone's network surface the same.

## Second choice

One new `build_notes` table in state.db holding both paragraphs, one row per (PR, who, key). It worked, and was the first build, but Gordon's review found it put Gordon's paragraph away from his verdict and added a table the brief did not ask for; it also left the backfill to write from an empty summary. Rejected for the columns above.

## Reapplied on trunk

PR 187 was built before PR 202 (decision 0247) rewrote `jobs.py`, `review_gate.py` and `ship.py`, so job 79 reapplied it on trunk (decision 0255). The change is fitted to 202's code: a job's merge card is queued as "checking" and reaches the Approvals page only once Gordon releases it to pending, so the page lists exactly the cards 202 lets the owner approve. The hook that writes Gordon's paragraph when his review lands sits in 202's `review_gate.review_card`, after the check returns a verdict (passed, sent back or stuck), so every path 202 settles a card through starts the paragraph; the page's backfill stays only for a paragraph that failed or went out of date.
