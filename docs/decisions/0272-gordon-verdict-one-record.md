# 0272: Gordon's verdict is one record, with a plain headline and numbered findings

Date: 2026-12-18

## Context

The owner could not tell why Gordon blocked a build, and asked for reasons Fox
can act on without one agent loosely prompting another. The gate decides after
`verify` and `decide`, but every card read `review.for_pr`, which returns the
first-pass rows. So PR 223 passed and still showed "Blocked", permission flags
showed as "Failed", and the reason could end in "..". Research:
docs/reports/2026-12-18-inspector-research.md, sections 1 and 3.

Scope: `review_gate.py` writes one `decision` row after `decide`; `review.for_pr`
returns it, and `build_notes`, `gate_card` and `peers` read it, falling back to
the old reading for reviews without one. Each problem and note becomes a
finding (id, kind, blocking, for_owner, where, expected, check, evidence). The
review-pr skill is loaded into both rubrics by `agent_skills.load`. The fix
brief lists blocking findings by id and asks for one line per id; Fox's reply
is parsed by id, and only disputed ids go to the second look. The phone card
shows a code-made headline, up to three plain reasons, a collapsed "Details for
Fox" and the pipeline strip. Done means the evals in
`test_gordon_decision.py` and `test_builds_card.js` pass with the full suite.

Second round, after Gordon's check of PR 230: the gate's word for a send-back
is "block" (pass, block, stuck). A card he passed also shows the decision
("Ready for you", the pipeline at "Your call"). `parse_lines` keeps the judge's
for_owner, where, expected and check on each line. A removed test points at
the test with `pytest <id>`; a CI finding names the check
("GitHub CI: lint"), expects "the lint check passes" and gives
`gh pr checks <pr number>` as its check (job 98), since a check name is not a
pytest id. A disputed finding that code made
(a failing or removed test, CI) reaches the gate with only its own block of
the fix brief, is recorded as "dispute F<n>" and is shown to the second look
as context; this round's fresh run, not Fox's word, settles it.

## Chosen

One decision row in Gordon's store, written by the gate after it has decided,
holding the gate (pass, block or stuck) and the findings as JSON evidence. Its
store verdict is pass for a pass and fail otherwise, so the store keeps its
three verdicts. Headlines and the owner's reasons are built by code from the
findings, never by a model. Fox answers in a fixed form, one line per finding
id, which the gate parses.

## Why

Every reader then shows what the gate decided, not what the first pass
thought. Findings with where, expected and check give Fox something to act on,
and the fixed reply form keeps the exchange between two agents a contract, not
a conversation: a missing id is "not addressed", and only disputed ids get a
second look.

## Second choice

Rewrite the first-pass rows in place after `verify`: rejected, since the brief
keeps those rows unchanged and they are the record of what the judge said.
