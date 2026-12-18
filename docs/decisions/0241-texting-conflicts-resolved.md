# 0241: Jobs 62 and 63 replayed on the trunk that holds job 59

Date: 2026-12-13. Status: accepted. Builds on 0230, 0235, 0238 and 0239.

PR 192 (job 62, decision 0238) and PR 193 (job 63, decision 0239) were
approved but could not merge: PR 189 (job 59, decision 0235) merged first and
changed the same texting files. Both job branches were cut from 3bb1479,
before 189, and job 63 carries job 62's changes as well as its own.

Spec: one texting module and one SKILL.md that keep, from 189, the gate's
`text_refusal` over every text tool, the "Lucius here: " prefix, the "my
pick" and capital-kiss checks, `REWRITE` naming its tool and the "never
`send_message`" step; from 192, the second-person and text-register steps,
the bad and good pairs, `NO_SEND` and `register_problem`; and from 193, the
group-naming check (`said=` from the gate's `user_message`), the card that
names contact and number or group for every agent, and the one-point,
recipient and one-text-per-person steps. Files: `estate/tools/imessage.py`,
`estate/runtime/approvals.py`, `skills/texting/SKILL.md`, Alfred's config
pin, and each job's own new files carried over unchanged. Done means the
deterministic suite passes with 189's, 192's and 193's evals together.

## Chosen

Two commits on the current trunk: job 62's change resolved against 189, then
job 63's on top. `text_refusal` hands `send_imessage` to `refusal`, which now
runs, in order, the missing-argument check (192), speaking as the owner
(0230, 189's wording), the unnamed group (193), then the register (192). The
gate passes `said=self.user_message` through `text_refusal` to `refusal`.

## Why

189's gate already routes every send_imessage through `refusal`, so 192's
and 193's checks slot into it with no second path. Keeping one function in
one order means each refusal names one fault.

## Second choice

Merge trunk into each job branch with git. The workshop shell cannot run
merge, checkout or push to another branch, so the resolution is replayed as
commits on the workshop branch instead; the content is the same.
