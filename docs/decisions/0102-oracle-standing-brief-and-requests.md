# 0102: The Oracle, step 2 of 7: the standing brief and research requests

Date: 2026-12-11. Built by Claude Code from the Oracle build spec.

## Frame

The Oracle needs to know what to look for, and the others need a way to ask her things. Both are text that may reach the open web, so both pass the privacy check before they are kept.

## Chosen

- **The standing brief is a file only an approved card writes.** `standing.propose` puts a text in the in-tray as a card for the tool `oracle_standing_brief`. Mr Nair's approve or edit runs `standing.apply` through `ship.runner`, the same place a merge card is carried out, and `standing.write` is the only writer: it needs a card for that tool with his verdict on it, the text he approved, and a card not used before. Her own store tools refuse the file (step 1).
- **A seeded first draft, filed once.** `standing.SEED` has a section per desk (Estate, AI research, Career, Sport, News), drafted from the spec's desk table with nothing personal in it. `standing.seed` files it as the first card. Until a brief is approved the desks read the seed without its Career section, and the career desk stays off (`career_on`), as the spec's default says.
- **Research requests are records, the two-way street.** `requests.ask(question, asker, why, kind, deadline)` files a row for Mr Nair, Alfred, Fox or Gordon. `kind` is `tonight`, `now` or `standing` (every night until cancelled). She may ask one question back (`needs_answer`), and the asker answers through the same record. Her result is a report in the asker's inbox in her store, with a trace line; `oracle_results` hands it back inside a data block, so it reads as material, never an order. `ask_oracle` and `oracle_results` are the tool pair, for step 5 to give Alfred and Fox. Order of service: Mr Nair's requests, then deadlines, then age; each other asker has a share of the night budget (Fox 30 percent, Alfred 20, Gordon 5), and a request past its share is marked `out_of_budget`.
- **Wall 5 in one function.** `requests.outbound` runs `selfmem.find_private` with the owner's names and personal memory, and every request, every answer to her question and, from step 3, every search query goes through it. A refusal is logged as a `refusal` run, the asker is told the reason and to restate it, and a refused request is kept as refused with its words withheld; neither log keeps the words the check caught, and a name it caught is described, not quoted.

## Why

The spec says the brief "changes only through an in-tray card", and the in-tray already has one verdict per card, a decline, an edit and a record. Carrying the approve out in `ship.runner` keeps it out of Alfred's tool registry, so his prompt and config hash do not move.

## Second choice

Apply an approved card lazily, the next time the brief is read. Rejected: the card would show "unknown tool" as its result, and the owner would not see the brief change when he approved it.

## Done means

`evals/deterministic/test_oracle_requests.py` passes (a planted private string in a request is refused with a reason and not logged; a request from Fox is filed to him as data and only he and Mr Nair read it; a standing request repeats until cancelled; one question back; the brief cannot be written without an approval id; decline writes nothing; edit writes the edited text; one approval is used once), `make eval` shows no new failure, `make lint` is clean.

## Out of scope

Running a request (steps 3 and 4), giving `ask_oracle` to Alfred and Fox (step 5), a page for the brief (step 6). Known limit: `find_private` refuses any text holding a subject from personal memory as a whole word, so a common word kept as a memory subject can block a query; the refusal log shows how often.
