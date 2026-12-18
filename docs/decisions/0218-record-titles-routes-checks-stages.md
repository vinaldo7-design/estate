# 0218: Record job titles, turn routes, Gordon's cases and Donna's stages

Date: 2026-12-12

## What happened

The In depth pages show empty spots because four things were never written
down: a short title for each Fox job, the route each Alfred turn took, when
each of Gordon's checks opened and closed, and how long each of Donna's
requests spent queued, running and filed. The owner asked for all four to be
recorded from now on, with no backfill.

Spec, in one paragraph: `jobs.create` stores a title of at most eight words,
from the contract's goal or else the brief's first sentence, in a new nullable
`title` column; the Builds board and the Wing page show it before the cut
brief. `Tracer.end_turn` takes the route (plan or api) and the model that
served the turn and writes them on the turn_end line. Gordon's store gains a
`cases` table: a fail or cannot_tell opens a case for its check, subject and
item, and a later pass closes it, both in the same transaction as the verdict.
Donna's store gains a `request_stages` table: a request opens a stage row when
it is made, and every status change closes the open row and opens the next.
Files: estate/runtime/jobs.py, estate/ops/buildboard.py,
estate/ops/indepth_wing.py, estate/ops/tracing.py, estate/app.py,
estate/runtime/gordon/store.py, estate/runtime/oracle/store.py,
estate/runtime/oracle/requests.py, docs/PORT_LOG.md. Done means four
deterministic evals pass and the full suite stays where it was.

## Chosen

- Job title: computed once at create, stored, never recomputed. Readers fall
  back to the cut brief when it is NULL, so old jobs still draw.
- Route: on turn_end, not turn_start, because the model router picks the model
  during the turn. Fields `route` and `served_model`, so the configured
  `model` on turn_start keeps its meaning.
- Gordon: a separate `cases` table written by `record`, with the same rule the
  Precinct already derives (a later pass closes a fail), so the page and the
  store agree.
- Donna: a `request_stages` table written inside `_insert` and `_set`, the two
  places every status passes through.

## Why

Each item is written at the one place its event already happens, in the same
transaction, so nothing new can drift out of step. Separate tables keep the
existing rows and their readers untouched.

## Second choice

Derive everything at read time: titles from the brief, Gordon's open and
closed from verdict order, Donna's stages from updated_at. That needs no new
columns, but updated_at is overwritten on each change, so stage times are lost,
and a title cut by readers differs page to page. Rejected.
