# 0023: A browser end-to-end suite, kept out of make eval

**Date:** 2026-12-08 · **Status:** accepted

## Spec

Run the whole battery and fix what fails, then add what was missing: an
end-to-end suite that drives the real dashboard in a headless browser.
`evals/e2e/` starts the dashboard's own `Handler` on a free loopback port with
a temp `ALFRED_HOME` and a fake model client (no network, no key), and checks
with Playwright that the overview and every sidebar view render with no
console errors, a chat message streams a reply, a queued write shows on
Approvals where Approve runs it once and Decline never runs it, the Inbox,
Nudges and Self-memory pages render, and the phone app refuses without a key.

Files: `evals/e2e/` (new), `evals/helpers.py` (make_alfred takes a `conn`),
`pyproject.toml` (an `[e2e]` extra), `Makefile` (`make e2e`),
`evals/deterministic/test_e2e_setup.py`, docs.

Done means: `make eval` and `make lint` pass, `make e2e` passes where
Playwright and its Chromium are installed and skips with a sentence where
they are not, and Playwright is never a default dependency.

## Chosen

- **The real handler, in process.** The suite serves `dashboard.Handler` from
  a `ThreadingHTTPServer` in a thread, and sets the browser gateway's shared
  agent to an Alfred built on a rule-based fake client. A subprocess running
  `python -m estate.ops.dashboard` would be closer to `make dashboard`, but
  it cannot be handed a fake model without a test-only switch in product code.
  Every route, static file and Origin check is the shipped code.
- **No network, enforced.** For the session, `socket.connect` refuses any
  address that is not loopback, so a page that quietly reached the internet
  fails the suite instead of passing on a good day.
- **Kept apart.** `evals/e2e/` is not under `evals/deterministic/`, so
  `make eval` never starts a browser. Playwright sits in the `[e2e]` extra.

## Why

A unit test of a route never sees a script error in the page that calls it.
This is the only suite that loads the JavaScript the owner actually runs.

## Second choice

Run `python -m estate.ops.dashboard` as a subprocess, with a fake model behind
an environment switch. Closer to `make dashboard`, but it puts a test-only
path into product code, which is the larger risk.

## Before and after

- `make eval`: 2,544 passed, 0 failing before; 2,547 passed, 0 failing after
  (the three new checks in `test_e2e_setup.py`). `make lint` clean both times.
  Nothing in the existing battery failed, so nothing needed fixing.
- End-to-end: 0 tests before. After: 12 in `evals/e2e/test_dashboard.py`.
  Three need no browser (every static file `index.html` names answers 200;
  the fake model streams through the real chat route; a queued write runs once
  through the real approval routes) and pass here. Nine drive Chromium; they
  skip on this Mac with a sentence, because the workshop's command guard
  refuses `uv`, so Playwright and its Chromium could not be installed.
- Found while building it: a fake-client Alfred left `settings.model` empty,
  so `chat_stream` read the first turn as a route switch and rebuilt the agent
  on a real client. The no-network guard turned that into a failing test
  (`APIConnectionError`) instead of a silent call out. Fixed in the harness.
- Review fixes: the Self-memory page's title is "Alfred ..." (`TITLES.alfred`),
  not "Self-memory"; the fixtures are module-scoped so a bare `pytest evals`
  does not carry the guard or the fake key onward; the session id is reset on
  teardown; name lookups are refused too, so an offline lookup cannot stall.
- First browser run (2026-12-08): 4 passed, 8 failed; after, 12 of 12 in four
  runs. Test faults: `networkidle` never comes (the dashboard polls), the title
  is uppercased by CSS, and the dock's earlier turns matched the approval text
  twice. Dashboard faults: the Connections page threw on its "Safety" group,
  and the stdlib server's backlog of 5 reset page loads (now `dashboard.Server`,
  128). `uv sync --extra e2e` removed every other extra, ruff included; the
  install line is now `uv sync --inexact --extra e2e`.
