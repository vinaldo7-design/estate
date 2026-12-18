# 0001: Alfred keeps a memory of himself, apart from his memory of the owner

**Date:** 2026-12-08

## Chosen

Alfred keeps what he learns about his own code in `~/.alfred/self/self.db`, a
second SQLite file that `estate/runtime/selfmem.py` owns. It holds four tables:
one row per whole `make eval` run, one journal entry per workshop session,
lessons, and self-skills. Decisions are Markdown files in this folder. The self
card is built from `AGENTS.md`, `docs/status.md` and the confirmed lessons each
time it is read, and it is never stored.

Every write to `self.db` passes one check, `find_private`. The check refuses an
email address, a phone number, a path inside a home folder, a name from
`git config user.name`, a subject from personal memory and the text of a fact
from personal memory. A lesson also needs evidence and one of five sources: a
test result, a commit, a merge, a decline or the owner's words. A lesson with
any other source is refused, so text from a web page or an email cannot become
one.

A workshop session writes its journal entry, and any lessons and self-skills it
proposes, as one JSON file in `docs/journal/`. The store imports each file once
when it opens. A lesson arrives as a candidate, and only the owner confirms it.

## Why

- A separate file makes the separation checkable. Personal consolidation never
  opens `self.db`, and `selfmem.py` opens `state.db` read-only, to learn which
  names to refuse.
- The journal travels with the branch. A workshop session cannot run Python, so
  it cannot write to a database, and a file is reviewed with the code it
  describes. An entry reaches `self.db` only after its branch is merged.
- The self card is built on read because `AGENTS.md` names the owner. A stored
  copy would put that name in `self.db`.
- `sqlite3` is in the standard library, so the default install does not grow.

## Second choice

New tables in `state.db` came second. That choice needs no second file and no
second connection. It was not chosen because consolidation, the Data page and
the memory export all read `state.db`, so each of them would need a rule to
skip Alfred's rows, and a missed rule would mix the two memories.

Having the harness write the journal after each workshop turn came third. The
harness can only copy the owner's message and the reply, and both can hold
personal details that no check recognises.

## Stages

The work lands in stages on the branch `alfred/scoreboard`. Each stage is one
commit, made with `make eval` and `make lint` green.

| Stage | What it adds | State |
|---|---|---|
| 1 | The stores: `estate/runtime/selfmem.py`, the four tables in `self.db`, the `find_private` check, the pytest hook that records a whole `make eval` run, and the import of `docs/journal/*.json`. | Done, commit `1c89e31` |
| 2 | The self card: `estate/runtime/self_card.py` builds it, and every `/workshop` turn's system prompt carries it with the rule for writing the journal file. | Done, commit `c14f148` |
| 3 | The Alfred page: `GET /api/self`, and `POST` routes that confirm and retire a lesson, pinned in `evals/deterministic/test_dashboard_routes.py`. `views/alfred.js` and `views/alfred.css` draw panels for the self card, lessons, the scoreboard trend, the journal, decisions and self-skills. The left sidebar gets an "Alfred" group between System and Instruments. | Built in this session |
| 4 | The graph: the server computes nodes and edges for files, decisions, lessons, self-skills and tests, and the Graph page draws them as their own cluster, with candidate lessons dim. | Built in this session |
| D | The reflector: `estate/runtime/reflector.py` reads each workshop turn back from the trace after it ends and proposes candidate lessons by plain rules ([0004](0004-reflector-and-curator.md)). | Built, waiting for review |
| F | The curator: `estate/runtime/curator.py` and `make curate` fade old candidates, fold duplicates and list promotion proposals in `docs/journal/promotions.md` ([0004](0004-reflector-and-curator.md)). | Built, waiting for review |

A later stage is added to this table when the owner names it. The owner named
D and F on 2026-12-08.
