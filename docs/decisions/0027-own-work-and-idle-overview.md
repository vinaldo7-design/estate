# 0027: Alfred can say what he built, and the overview sits still when idle

**Date:** 2026-12-08 · **Status:** accepted

## Spec

Two bugs the owner reported, one commit each, red then green.

1. **The overview moves when idle.** `design/motion.css` ran the 6s sweep on
   `.badge-live` and `.live:not(.paused)` forever, and `style.css` pulsed
   `.live .dot` forever, so the header's "live" pill and the gate badge
   looped with no turn running. Now those loops run only under
   `body.working`. The server says whether a turn is in progress: `working`
   in `/api/data` and in every `/api/events` poll, true while `agent_lock` is
   held (dashboard chat, workshop, scheduler, triage) or while today's trace
   has a `turn_start` with no `turn_end` after it that began in the last
   `WORKING_STALE_S` seconds (a Discord, WhatsApp or CLI turn, which does not
   take the lock). A `turn_start` event switches it on at once; the next poll
   switches it off, so a missed `turn_end` cannot leave it on. Number flashes
   are unchanged. Touches `dashboard.py`, `main.js`, `diagram.js`,
   `motion.css`, `style.css`, decision 0024, and a new eval.
2. **Alfred cannot say what he built.** On "what have you built last night?"
   the gate and `search_memory` read the owner's facts and episodes only, and
   a workshop turn writes no episode, so the build journal was out of reach.
   A new read-only tool, `own_work`, reads the journal table of `self.db`
   (opened with sqlite's read-only mode, never through `SelfMemory`, whose
   open writes and whose privacy check reads the owner's facts), the
   docs/journal files not yet imported, and the decision records in
   docs/decisions (title, date, sections for `key=`), filtered by
   the same time words as the gate (with "last night" added: yesterday and
   today), grouped by date, newest first, paged under the 2000-character
   budget with `offset` (decision 0015). It never reads facts or episodes.
   `search_memory`'s empty answer points at it for questions about Alfred's
   own work. Touches `estate/tools/own_work.py` (new), `tools/__init__.py`,
   `retrieval_gate.date_window`, `selfmem.decisions` (gains `date`),
   `interchange.TOOLS` and `TOOL_LEGS`, `corpus.OWN`, and a new eval.

3. **Follow-up: the build reports.** The owner wants what he read in the
   overnight build report (what each feature does, the before-and-after
   numbers, why each design) askable in chat. `own_work` reads
   docs/reports/*.md as a third source: each report split by heading, each
   section's prose one entry and each table row its own entry, written as
   `column: cell` pairs, so "retrieval gate" returns that component's rows
   with what they do, why and the decision number, and "before and after"
   returns the numbers table (rows whose section heading matches the query
   come first in their date). A report's date is the one its file name
   starts with. Same caps and paging; still read-only, still no facts or
   episodes. Touches `own_work.py`, docs/README.md, the report snapshot
   docs/reports/2026-12-08-overnight-build.md, and the eval.

4. **Follow-up: the report comes first.** In a real chat turn,
   `own_work(when="last night")` returned 205 entries, journal first, so
   the reply summarised six journal entries and never saw the report's
   Summary or feature table; `query="retrieval gate"` also put journal
   entries first, and the report rows with the reasons and numbers fell off
   page one. Now, on a `when=` page with no keywords, each report in the
   window leads with three items: its Summary, its note (the "since then"
   line at the top, which says what was merged later), and every feature
   by component, names only, so the whole night fits on page one. That
   page may use `WHOLE_MAX` (the cap for one entry read whole), since its
   first three items are one report's overview. The journal follows. On a
   `query=` page, entries are ranked by strength: all words in a report
   row's Feature or Component, or in a section heading, beats a passing
   mention; at equal strength report entries come before journal entries,
   then newest first. The tool's description says a note or newer entry
   that says something was merged outranks an older "not merged" line.
   Touches `own_work.py` and its eval.

5. **Follow-up: quoted and reported claims.** The same reply ended with
   "Correction: nothing was sent this turn." The trigger was "a check that
   flags any reply claiming I sent, booked, saved or deleted something": a
   reported claim, not Alfred's own. The claim check (decision 0019) now
   skips a claim inside double quotes, curly quotes or backticks, and one
   right after "claiming", "says", "said" or similar. The six catches are
   unchanged. Touches `approvals.py` and `test_reply_checks.py`.

Done means: both new evals pass, and `make eval` has no new failure.

## Chosen

- **A separate tool, not a scope on `search_memory`.** Decision 0001 keeps
  Alfred's memory of himself apart from his memory of the owner. One tool per
  store keeps that visible in the trace: a call to `own_work` can only have
  read self.db and the repo's decision files.
- **The server's lock and the trace decide "working",** not the browser's
  memory of events. The browser only ever asks; it never has to remember to
  switch the light off.
- **A static check on the stylesheets,** so a new infinite animation outside
  `body.working` (or a short, event-driven class such as `.hot`) fails CI.

## Why

The owner should be able to ask Alfred in chat what he did overnight, and get
the journal's answer, not "no record". And a dashboard that moves with
nothing running says something is happening when it is not.

## Second choice

- **Write an episode at the end of every workshop turn.** Rejected: it would
  put Alfred's own work into the owner's memory, which decision 0001 forbids,
  and the journal already holds the record.
- **A canned reply for "what did you build".** Rejected by the owner's brief:
  fix the cause.
- **Switch the light off on `turn_end` alone.** Rejected: one missed event,
  and the pill sweeps forever again.
