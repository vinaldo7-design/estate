# 0003: Facts from other people's mail, and an off switch for the training record

**Date:** 2026-12-08

Follows [0002](0002-training-record.md).

## Chosen

A column `origin` on each fact for part 1, and one `.env` line,
`ALFRED_RECORD`, for part 2. The details follow.

### 1. A fact written from someone else's mail is third party

0002 said: "The export does not know whose words are in ... a fact Alfred kept
in memory." This closes that gap for one case: a fact written in a turn that
read someone else's email or messages.

`corpus.CORRESPONDENCE` names those sources: `mail` (`read_apple_mail`) and
`messages` (no tool yet; the name is reserved so a messages tool is covered
the day it gets that source).

- **The fact remembers.** `facts` gets a column `origin`, empty by default. A
  fact written in a turn that read a correspondence source holds that source's
  name (`mail`). `save_note` reads it from `memory.origin`. `app.py` wraps
  each correspondence tool once so that running it sets `memory.origin`, and
  clears it when the turn ends. The wrapper sets it as the tool runs, not when
  its `tool` event arrives, because on the plan route that event can come
  after the next tool has already run. Consolidation sets it when any chat row in its batch lists a
  correspondence tool in its `meta.tools`. A batch is several turns, so a fact
  from a mail-free turn in the same batch is marked too: the rule errs towards
  leaving out.
- **The episode that wrote it.** A `save_note` or `manage_memory` call made
  after a correspondence result in the same turn is tagged `third_party: true`
  with `from: <source>`. Its `source` stays `memory`.
- **Every later episode that reads it.** When retrieval puts a fact with an
  `origin` into the system prompt, the episode records that line under
  `context` as `memory:<origin>`. The export cuts it like Shared Memory text.
- **The export.** A third-party call with `from` stays only when `--include`
  names the `from` source (`--include mail`), not `memory`. Context keys
  `memory:mail` stay with `--include mail` too.

A `manage_memory` update in such a turn is tagged in the episode, but the
row's `origin` is not changed: only a new fact gets one.

Only the SQLite fact store has the column. A hosted store records no origin,
and its facts are treated as before.

### 2. The off switch

- `ALFRED_RECORD=0` in `.env` (also `false`, `no`, `off`) stops episodes being
  written. Default on. It is `Settings.record`.
- `/record off` and `/record on` in the dashboard chat write `ALFRED_RECORD` to
  the same `.env` the settings page writes, set it for the running process and
  the live agent, and answer in the chat. `/record` alone says which it is.
- The dashboard's chat dock shows a "Recording off" tag beside the model chip
  while it is off. `settings_info()` carries `record`.
- When off, `Episode.write()` is never called. Nothing already recorded is
  touched. Verdicts on earlier turns can still be given.

## Why

- A column on the fact, not a lookup through old episodes, because a fact is
  read for months and the episode that wrote it may be in another file.
- Marking the whole consolidation batch, not guessing which sentence came from
  the mail, because consolidation never sees the tool output.
- `/record` writes `.env` rather than a flag file, so there is one switch and
  the settings page, the chat and the file never disagree.

## Second choice

A flag file `~/.alfred/corpus/OFF` for `/record off`. It needs no `.env`
write. Not chosen: two switches can disagree, and the owner asked for `.env`.

## Evals

`evals/deterministic/test_corpus_provenance.py` and
`evals/deterministic/test_corpus_switch.py`.
