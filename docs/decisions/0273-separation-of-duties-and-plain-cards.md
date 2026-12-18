# 0273: Separation of duties, and cards Mr Nair can read

Date: 2026-12-18. Job 96. Builds on 0269 (phOwner decides whose a request is) and
0271 (the per-agent skill files).

The owner asked that Fox's builds stay on Fox's page, that each agent's page show
only its own duties, and that Fox, Alfred and Donna describe what they ask for so
it is easy to understand.

## Chosen

1. Builds live on Fox's face only. On the phone, `bdShownOn(face, requests)` in
   builds.js returns the waiting merge cards on Fox's face and nothing elsewhere.
   The Approvals link (`ph-bd-link`) and its count are hidden off Fox's face, and
   the builds tab falls back to home there. On the dashboard Approvals page, every
   card of Fox's (`merge_pr` and `pass_to_fox`, waiting or decided) sits under a
   "Fox" heading, collapsed by default, and in neither the waiting nor the decided
   list, nor in the rail link's count. Alfred's in-depth cards and his centre's "Asked for your word" and "You
   approved" lines leave Fox's cards out. On the phone, `phOwner` falls back to the
   card's origin, so Donna's standing-brief card lands on Donna's face. Gordon's
   face lists the PRs he checked, one row each, with the headline verdict and its
   day, read only.
2. Fox describes each PR in four parts, the "For Mr Nair" block: What changes for
   you, How to try it (numbered steps), What could go wrong, Undo. `ship_open_pr`
   refuses a summary without the block and names the missing part. The block is the
   first thing in the PR body (the attribution closes it), rides on the merge card
   as `for_mr_nair`, and the build card shows the four headings with the steps as a
   numbered list. `FOX_SYSTEM` asks for the same four headed parts. The describe-pr
   skill body rides in the `ship_open_pr` tool description and in Fox's turn
   message (`review_gate.turn_message`), loaded by `agent_skills.load`.
3. Every non-merge card gets a headline built by code, `card_headline.headline`: who
   asked ("Alfred", or "Drafted by Donna", from the call's signer or else the card's
   origin) and what approving does ("Sends this text to Rosa", "Sends this email
   to ...", "Changes what Donna looks for each night"), with the contact's name and
   never the number when a name is known ("a number ending 192" otherwise), and no
   emoji from the name. The agent's reason and the exact text follow: the body, or
   the fact, rule or brief text for those cards. The explain-a-card skill rides in
   the tool result Alfred reads when a card is raised; write-finding rides in
   Donna's system prompt. No tool sends email today (gmail is read only), so the
   email headlines wait for one.
   The approvals listing (`approvals.listing`, what every screen reads) puts the
   headline in each card's `summary`, so the dashboard row, the phone card (closed
   and opened) and Donna's waiting texts all open with it, then the reason, then
   the quote; the line `approvals.detail()` wrote at queue time stays as `detail`.
   Since job 98, `approvals.summary()` returns the same headline for every
   card that is not a build (a build keeps its merge sentence), and the old line
   is `approvals.detail()`, which the queue stores and the spoken ask reads. The
   phone's Files card opens with the headline, then the reason, then the quote. Every
   write tool has its plain words in `DOES`; any other says "Does what the details
   below say", never its tool name. `daily.name_only` (job 90) is not on the trunk,
   so `card_headline.plain_name` strips the emoji and the fallback is "a number
   ending 192".

## Why

Code, not the model, writes the headline, so the name and the action cannot drift
from what will happen. A refusal at `ship_open_pr` is the one place every PR passes,
so the four parts cannot be skipped. Filtering on the face reuses 0269's owner rule
rather than adding a second one.

## Second choice

Have the model write each headline from the explain-a-card skill alone. Rejected:
a model can print the number or an emoji, and nothing would catch it before the
owner reads the card.
