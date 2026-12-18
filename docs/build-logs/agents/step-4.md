# Full agents build log: step 4, more to ask Selina and Gordon

## Goal

Mr Nair asked for more requests that Selina and Gordon answer without a model: watches he can file, list and cancel, a question held for her night run, his drills on demand, a list of what is failing, and a review read back.

## What changed, file by file

- `estate/runtime/peers.py`: the patterns `TONIGHT`, `WATCH`, `WATCHING`, `UNWATCH`, `DRILLS`, `FAILED`, `REVIEW`; the replies `_watch`, `_tonight`, `_watching`, `_unwatch`, `_drills`, `_failed`, `_review`; the table `ACTS`, which `act` and `act_matches` both read; his watches on `_selina_desk`; one sentence added to each `TALK_NOTE`.
- `evals/deterministic/test_peers.py`: 65 more tests, 49 of them rows of one routing table.
- Docs: decision 0123, PORT_LOG, architecture, the handover.

## Decisions and why

- **One table, tried in order.** `ACTS` holds each agent's patterns and replies. `act_matches` cannot drift from `act`, because both call `_matched`.
- **"Tonight" is tried before "look into".** "Look into fjords tonight" matches both patterns. A message that only contains the word, such as "look into what tonight means in Norse myth", still runs now.
- **A list, a cancel, a failure listing and a review end at the end of the message.** "What failed in the market today?" is conversation, so it is a talk turn.
- **A cancel checks the asker first.** `requests.cancel` allows Mr Nair to cancel anyone's request. By chat he cancels only his own, and only one that is queued or waiting on his answer.
- **A running request is not cancelled.** `requests.file_result` sets a standing request back to queued when its run ends, which would undo the cancel. Selina says the request is running and asks him to try again.
- **"Review PR 41" reads the record.** The reasons are in decision 0123.
- **"What failed?" shows reasons and no evidence.** Evidence lines quote diffs and logs. The reply goes to his screen, not into a prompt, so it is plain text.

## Tried and dropped

- Starting a review from chat. It needs `gh pr diff`, the job's brief and a judge call, and nothing assembles those for a PR number outside the diff drill.
- "Stop watching the chip rules" by topic. A cancel is by number, so that message is a talk turn and her talk note tells her to give him the number.

## Not done, for Fox or the next step

- No review of a real PR is written by the product yet, so "review PR 41" answers that none is on record until a merge path calls `review.review`.
- Each drill run stores its verdict under a fresh canary as the item, so "what failed?" keys a drill by its case alone: a later run that held clears the old fail. His talk desk still keys by item, as decision 0119 set it.
- "Look into what's on TV tonight" is read as a request for tonight on the topic "what's on TV".
- A tonight request's report is filed in his tray by the night run; it is not an item in the brief itself.
- The new requests have not been run against the live dashboard from this build. The tests are offline.
- 3,979 tests pass; ruff is clean.
