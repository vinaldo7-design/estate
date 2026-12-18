# 0227: The hologram shows real work, and talking counts as work

Date: 2026-12-13. Changes decision 0161's roaming.

## Spec

The owner: when he talks to an agent, that agent should be doing its real work,
not running around. On the Command page's hologram and the phone's Estate page:

1. Talking is work. An agent whose newest conversation turn ended less than
   `command.TALKING_S` (180 seconds) ago stays active at its talking post,
   labelled "listening": Alfred at the Office, Fox at the Workshop, Donna at the
   Reading room, Gordon at the Bench. A conversation turn is any Alfred turn
   that is not a Fox build, or a turn_start with `talk` set. A call writes a
   turn every few exchanges, so an open call holds the agent there too.
2. Real work carries a label read from the trace, never made up: Fox
   "job 47, testing" (the turn_start `job` plus the room's word), Gordon
   "reviewing PR 176" (the turn_start `pr`), Donna "reading, markets desk" or
   "editing the brief" (her turn's `oracle` lane label, or the lane's own name
   when the table does not know it). A turn that names none of these carries
   no label at all (`doing` is None): there is no fallback such as "at work".
3. Fox runs one turn per lane (decision 0211). Every open lane counts: each
   fresh open turn, and while a lane is held each older open turn, the newest
   per job. The label joins them, "job 47, testing; job 48, planning", and Fox
   stands where his newest lane is. An earlier lane still open keeps him active
   when a later lane has ended.
4. Gordon's review writes turn_start and turn_end (`review_gate.review_card`),
   so a review in progress shows him at the Bench. That is the one real review
   path: the only other caller of `review.review` is the drill, which reviews a
   planted PR 0 with a stub judge, and `peers.py` only reads `review.for_pr`.
   test_gordon_gate pins that list, so a new caller has to add markers. Donna's
   runs all go through `oracle/turns.plan`, which wraps each in `tracer.turn`;
   test_command_data drives that real path and sees her active mid-run.
5. Idle agents stroll only among their own rooms (PH_EST_BEAT), never into
   another agent's, and their label reads "idle", never "to X".

Files: estate/ops/command.py, estate/runtime/review_gate.py,
estate/ops/static/phone/estate.js, estate/ops/static/phone/holo.js, and their
evals in test_command_data.py, test_gordon_gate.py, test_phone_estate_holo.py.

Done means: evals show an agent talked to a minute ago active at its post, a
Gordon review in progress active at the Bench, Fox's label carrying job and
step, and idle agents carrying no work label.

## Chosen

The real label travels in the existing `doing` field. Every reader of `doing`
(the hologram on both pages, the Manor centre, the rooms page) then says the
real thing, and command-holo.js, held by another job, needs no change. The
hologram still places an agent by its room first, so a long label never moves
him.

## Why

One field, one meaning: what the agent is doing, in words a person reads. A
second `label` field would need command-holo.js and phone_estate.py to pass it
through, and the old one-word `doing` would still show on the other pages.

## Second choice

A new `label` field beside `doing`. Cleaner in the data, but it leaves the
Command page showing one-word labels until command-holo.js passes it through.
