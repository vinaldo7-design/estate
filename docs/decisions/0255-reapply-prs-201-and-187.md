# 0255: Reapply PRs 201 and 187 on current trunk

Both PRs passed review but were built on an older trunk. PR 201 (decision
0249, close the old agent's connection after a swap) was built before PR 199
merged, so it conflicts in `fds.py`, `test_fd_leak.py`, `browser_agent.py`
and `gotchas.md`. PR 187 (decision 0232, the phone Approvals page for Fox's
builds) conflicts with PR 202's rewrite of `jobs.py`, `review_gate.py` and
`ship.py`.

Done means: trunk plus only each PR's own changes, PR 199's and PR 202's code
and behaviour kept, the full deterministic suite green, and a PR whose body
names the old PRs it replaces.

## Chosen

Start from trunk and reapply each PR by hand, one commit each, as job 77 did
for PRs 182 and 184.

- PR 201: `browser_agent.py` takes 201's version (trunk plus the retire and
  sweep), `test_fd_leak.py` takes 201's file with trunk's collect and
  chat-read tests kept, `test_swap_close.py` and decision 0249 come over
  whole, and the gotcha line names both decisions. Trunk's `fds.py`,
  `command.py` and `services.py` already carry PR 199 and are left alone.
  Trunk's `_close_conn` in production code goes, as 201 moved it into the
  test. The moved-home test in `test_fd_leak.py` is renamed to say it waits
  for its borrower, as decision 0249 asked once the file was free.
- PR 187: its new files come over whole. `jobs.py` gains the two build-note
  columns beside 202's `rounds` and `fix`. `ship.open_pr` puts the summary on
  the card and starts Fox's note after 202's `_job_fields`. The hook in
  `review_gate.py` goes in `review_card`, after 202's `_check` returns a
  verdict and its running lock is released, so 202's pass, send-back and
  stuck paths are untouched and each starts Gordon's paragraph.

## Why

A rebase would replay old conflict resolutions against code that has since
been rewritten. Applying each PR's intent to today's code keeps PR 199's
connection closes and PR 202's check-first gate exactly as merged.

## Second choice

Merge trunk into each old branch and resolve there. Rejected: two old PRs
would then each need a new round of review against a moving trunk, and the
job asks for new PRs from trunk.
