# 0079: Fox's bench, retrospectives and overnight audit

Date: 2026-12-10. Written by Claude Code, not Fox. This is part of Phase 6 of the Fox plan, built while Fox built Phase 5 (0078). It does not include moving the builder's records out of Alfred: that waits for Phase 5 to land, because it touches the same prompt.

## Chosen

- **A Builds page** (`views/builds.js`, `#builds`, data `/api/builds`) shows:
  - every job on the board, newest first, with its status, model, steps, PR, times and why it stopped;
  - a count for each status;
  - the merge cards waiting for an mr, with the blind review and the test counts;
  - the newest overnight audit.

  `jobs.WORDS` names every status once, for this page and the phone.
- **The Turns page filters by agent** (Both, Alfred, Fox). A Fox turn carries a Fox chip. `ledger.turn_list` gives each row its `agent`, read from the trace's stamp (0072).
- **Workshop stats split by agent and by model.** Finished turns are counted, with the median minutes and the median steps per minute, so Fox on Fable compares with Fox on Opus turn for turn.
- **A retrospective after each job** (`estate/runtime/retro.py`). A job is closed when it goes live, fails or is cancelled. Rules then read the job's own evidence:
  - the blind review asked for changes;
  - the smoke check rolled the merge back;
  - the job went back from review to building (counted in `jobs.reopens`);
  - the job was stepped up to a bigger model;
  - the suite was red when the PR was opened.

  Each rule that fires proposes a candidate lesson with its evidence, for Mr Nair to confirm. The evidence names the job and the PR, never the brief.
- **An overnight audit** (`estate/runtime/audit.py`, the scheduler's `fox_audit` check, daily). Rules read the last day of turns per agent: times, failed tool calls, step-limit stops, the gate and the latest suite run. On Sundays they also rank the candidate lessons by their evidence. The audit writes `agents/fox/audits/<day>.md`, with proposals strongest first, each with a draft `/fox` brief, and nudges once a day. It calls no model, writes nothing to self.db and quotes no message.
- **Fox's band on the overview.** The Self panel is now "FOX — the builder's records and bench", and the self card reaches only Fox's turns.

## Why

The plan's loop is act, measure, propose, confirm. Each piece here measures from records that already exist and proposes, and only Mr Nair confirms. Rules keep it free, fast and testable on fixtures. A model can come later, and only to explain what the rules found.

## Second choice

- **An audit that asks a model to read the logs.** It lost for now, because it would cost plan allowance every night and could quote his messages. Phase 7's research subagent can compare the setup with the state of the art from these proposals.

## Not done

- Moving the build lessons, journal and decisions to Fox, with Alfred's prompt pinned by a golden diff. This is Phase 6's remaining part, next after 0078.
- The scheduler runs `fox_audit` only with `ALFRED_SCHEDULER=on`. If Mr Nair already keeps a `checks.json`, it needs a `fox_audit` line there.
