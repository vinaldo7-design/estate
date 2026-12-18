# 0265: Reapply PR 207 on current trunk

PR 207 (job 79, decision 0255) bundled decision 0249 (retiring a swapped
agent's database handle) and decision 0232 (the builds sheet on the phone).
It could not merge, because trunk had since changed
`estate/ops/static/phone/phone.js` and `evals/deterministic/test_fd_leak.py`.

Done means: trunk plus everything job 79's branch tip held, trunk's newer
edits to those two files kept, the deterministic suite green, and a new PR
that names the older ones it supersedes while leaving them open.

## Chosen

Start from trunk and carry job 79's files over by hand. Every file outside
the two conflicts takes job 79's version, checked against 71190c94 with
`git diff --cached`.

- `phone.js`: since 207 was built, trunk filters the researcher's messages
  out of the main approvals list, orders the list by age, and refreshes her
  own sheet after loading approvals. Those three changes are kept as
  merged; the builds tab, its count and its sheet hooks sit beside them.
- `test_fd_leak.py`: trunk's cases are kept and 201's call, stream, dropped
  browser and Fox lane cases are added, with the moved-home test named for
  waiting on its borrower. The Fox lane case's fake `_fox_build` takes
  trunk's new `session_id` argument (decision 0224). Trunk's
  `test_raise_limit_lifts_the_soft_limit_and_never_lowers_it`, which reads
  the real process limit, is kept word for word; 201's fake-limit cases sit
  beside it under their own names. Trunk's failed-rebuild case is reshaped,
  because under 201 a rebuild reuses the live agent's connection (so a
  failed retry opens none to count) and `browser_agent._close_conn` no
  longer exists; its assertions, that a failed rebuild leaks nothing and
  keeps the old agent, still stand.

## Why

The rest of PR 207 already applies cleanly, so the smallest honest change is
207 itself with the two conflicts resolved toward trunk. Keeping trunk's
Donna and ordering changes means nothing merged since 207 is undone.

## Second choice

Merge trunk into job 79's branch and update PR 207. Rejected: the job asks
for a new PR from trunk, and a merge commit would hide which side each
resolved line came from.
