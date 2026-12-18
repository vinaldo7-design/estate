# Oracle build log, step 2: the standing brief and research requests

Built by Claude Code on 11 Dec 2026, 02:40 to 03:00 SGT. PR 41, stacked on PR 40. Decision 0102.

## Goal

Tell her what to look for, in a file only Mr Nair can change, and let the house ask her things: Mr Nair, Alfred, Fox and Gordon file research requests, and she files the results back to whoever asked ("a two way street", Mr Nair, 02:21 SGT).

## What changed, file by file

- `estate/runtime/oracle/standing.py` (new): the standing brief. `propose` puts a text in the in-tray as an `oracle_standing_brief` card; `apply` writes it when he approves or edits the card; `write` is the only writer and checks the card (right tool, his verdict, the text he approved, used once). `SEED` is a first draft with a section per desk; `seed` files it as the first card, once. Until a brief is approved the desks read the seed without Career, and `career_on` is false.
- `estate/runtime/oracle/requests.py` (new): the request record, the privacy check (`outbound`, wall 5), her one question back (`clarify`, `answer`), filing a report to the asker's inbox (`file_result`), reading it back as data (`results`), the order of service (`due`), budget shares (`share`), and the tool pair `ask_oracle` and `oracle_results` (`tools`).
- `estate/runtime/oracle/store.py`: table `questions` became `requests`, with asker, why, kind, clarify, result_ref and the full status list.
- `estate/runtime/oracle/profile.py`: `standing_brief` reads `standing.current`.
- `estate/runtime/ship.py`: `runner` carries out an approved standing-brief card, beside the merge card. This is the one shared file the step touches.
- Docs: decision 0102, PORT_LOG, architecture.

## Decisions and why

- **The approval is carried out in `ship.runner`.** That is where the dashboard's approve already runs a merge card, so the brief changes the moment he approves, and Alfred's tool registry and config hash do not move.
- **A refusal never stores the words it caught.** `find_private` describes a caught name by quoting it, so `requests.kind` rewrites that description before anything is logged. The asker is told why, and to restate it as a topic or a role.
- **Her report reaches the asker inside a data block** (`registry.spotlight`), the same marker Alfred's tools use for someone else's words. A report that says "merge PR 40" is text to weigh.
- **Shares.** Fox 30 percent and Alfred 20 percent of the night budget, as the spec says. Gordon gets 5 percent, my choice, since the spec lets him ask through his isolated path. Mr Nair's requests are served first, from the desks' share.
- **Career seed.** First drafted as AI engineer roles in Singapore. Corrected before the PR left draft, from what the coordinator knows of Mr Nair: AI programme, strategy and product roles, London or remote. It stays off until he gives his watch list.

## Tried and dropped

- A plain `questions` record (question, asker, deadline). The spec was updated mid-step to the fuller request record, so it was replaced before merge; the module and its test were renamed (`questions.py` → `requests.py`, `test_oracle_standing.py` → `test_oracle_requests.py`).
- Applying an approved card lazily on the next read. Dropped: the card would have shown "unknown tool" as its result.

## Tests

- Before: 3,531 passed.
- After: new `evals/deterministic/test_oracle_requests.py`: the seed is filed once and writes nothing; approve writes and turns Career on; edit writes the edited text; decline writes nothing; no write without an approval id, for another tool, or while pending; one use per approval; her tools cannot write it; a private brief never becomes a card; the seed is clean; a clean request is queued; four planted private strings refused with a reason and not logged; a private "why" refused; a query naming the owner refused, a role allowed; Fox's report reaches him as data and no one else but Mr Nair; a standing request repeats until cancelled; one question back; order of service and shares; bad askers, kinds and deadlines.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship".

## Minutes and tokens

About 35 minutes, counting the rework when the spec changed. Tokens not metered.

## Open questions

- Mr Nair's answers to the desk questions (career, news, Estate, sport, readout) will become the first real standing brief, as a card for him to approve.
- `find_private` refuses any text with a personal-memory subject as a whole word. If a common word is kept as a subject, it will block queries. The refusal log in `runs` will show it.
