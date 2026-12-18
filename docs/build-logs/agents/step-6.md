# Full agents build log: step 6, more answers by code

## Goal

Mr Nair asked for five more requests that Selina and Gordon answer without a model: the brief's top five, a word search over her findings, the day's spend per agent, the ladder recommendations, and the newest inspection in a sentence or two.

## What changed, file by file

- `estate/runtime/peers.py`: the patterns `BRIEF`, `FOUND`, `SPEND`, `LADDER`, `STATUS`; the replies `_brief`, `_found`, `_spend`, `_ladder`, `_status`; five more rows in `ACTS`; one sentence added to each `TALK_NOTE`.
- `evals/deterministic/test_peers.py`: 69 more tests, 54 of them rows of the routing table. Two older tests used "are we clean?" as a talk turn and now use "how are we doing?".
- Docs: decision 0134, PORT_LOG, architecture, the handover.

## Decisions and why

- **The page modules supply the brief, the ladder and the inspection.** `oracle/page.data` and `gordon/page.data` are called as they are and neither file is edited. A chat reply and a phone page cannot disagree.
- **The top five are best first, under the thumbs' numbers.** The lines can read 7, 5, 2, 6, 4. "More like 5" then marks the item he read as 5.
- **A private item is listed and marked "(private)".** `peers.respond` is reached only from `dashboard.chat_stream`, which serves the dashboard and the phone. Her talk desk already holds every item.
- **The search matches whole-word starts.** "Fjord" finds "fjords" and does not find "Sognefjord". Every word of the topic must match one finding. Fifteen small words such as "the" and "on" are not searched for.
- **A finding read on two nights is listed once.** Rows are read newest first and a repeated `key` is skipped.
- **Spend is sorted by tokens.** The first sentence names the total and the agent that spent the most, so the verdict comes first.
- **Status counts groups, not rows.** The groups are the seven of his phone page, and a group takes its worst verdict. The reply names the groups that fail and the groups that cannot be told, and gives no reason. "What failed?" gives the reasons.
- **Each reply that can hold stored text passes through `style.no_em_dashes`.** A headline, a claim or a reason can hold an em-dash that the agent did not write.
- **The clock is an argument of `_spend` and `_status`.** `ACTS` calls each with the time now. A test passes a later time to check the sentence about an old inspection.

## Dead ends

- Reading `page._ladder` and `page._inspection` directly. `page.data` is the public function and returns both, so the private names stay private.
- Using `page._spend` for spend. It returns nothing both when the ledger is missing and when the day is empty, and Gordon has to say which.
- Building the brief reply from `feedback.numbered` alone. It has the numbers and no scores, so it cannot pick the top five.

## Verification

- `.venv/bin/python -m pytest evals/deterministic -q -p no:cacheprovider -n 8`: 4,076 passed, up from 4,007.
- `uvx ruff check alfred evals scripts`: clean.
- Tests cover each reply with an empty store, that no file under the home folder changes, that no store is created by asking, that no model is called, and that no reply holds an em-dash.
- The five requests have not been typed into the live dashboard or the phone from this build. No server was started.

## Handover to Fox

- "Are we clean?" to Gordon is now the status reply. It was a talk turn before.
- A stored reply by code enters a later talk prompt as a plain history line, outside any data marker. The brief and search replies hold headlines and claims from the web. Decision 0134 lists this under Open. Do not remove the cut lengths (`HEADLINE_CHARS`, `CLAIM_CHARS`, `REASON_CHARS`) without reading it.
- The search reads the newest 3,000 findings (`FOUND_ROWS`) and filters them in Python. A store far larger than that needs an index or a SQL filter.
- A new request by code is one pattern, one reply function and one row in `peers.ACTS`. Add each phrase, and the talk that must not match, to the routing table in `test_peers.py`.
