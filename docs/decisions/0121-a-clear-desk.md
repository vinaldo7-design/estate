# 0121: A clear desk for Fox's builds

Date: 2026-12-11. Written by Claude Code, not Fox. Cut 1 of the context audit Mr Nair approved on 2026-12-10. The number skips ahead so it cannot collide with the Estate steps Fox is numbering.

## Chosen

- **Past 100,000 tokens, a build turn summarises its work so far and carries on from the summary.**
  - Fox's build turn, his parallel writers (`pool.py`) and his tree workers and reviewers (`tree.py`) pass `workshop.desk_env()` to `plan_route.run_turn`. It sets `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000` in Claude Code's environment, which is where Claude Code reads it.
  - `plan_route.options` lays the setting under the blanked API keys, so no setting can put a key back.
  - When Claude Code writes a summary it sends a `compact_boundary` message. The trace records it as a `compact` event, and the ledger counts the tokens the summary read under the kind `compact`. No other message reports that call, so without this row the spend would look lower than it is.
- **Workers and reviewers clear theirs at 60,000** (`WORKER_DESK_TOKENS`). Each builds one slice. On jobs 12 and 13 a worker made about 30 calls that climbed from 12,000 tokens to 105,000 and read 2.2 million in all, so a mark of 100,000 would have come on the last call or never. Tree workers were the largest part of every build that night: 4.4 to 20 million tokens a job.
- **Chat turns and Fox's talk turns set nothing.** They never get near the mark.

## Measured

One turn on Sonnet 5.5 that read seven large files of this repo in order and reported on each:

| | Calls | Tokens read | Largest call | Seconds |
|---|---|---|---|---|
| Before | 9 | 794,000 | 154,000 | 24 |
| Window at 60,000 | 10, and 2 summaries | 398,000, and 161,000 for the summaries | 69,000 | 59 |

The answer was the same. The test used 60,000 so a short turn would cross the mark twice; the setting ships at 100,000, where a build has room to hold the files of one slice.

## Why

Every step of a build re-reads everything before it. One job on 2026-12-10 grew from 19,000 tokens a call to 258,000 over 65 calls: 11.3 million tokens, most of it files and test output read once and carried for an hour. Since noon that day Fox's own loop averaged 148,000 tokens a call.

## Second choice

- **A step cap with a hand-off note written by Fox.** It is the same idea built by hand: more code, and a second turn that has to be started and tracked as a job. Claude Code already writes the summary inside one turn.
- **A cap on how much one Read returns** (`CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS=6000`). Measured on the same turn it cost more, 867,000 tokens: the model read each file in pieces and carried all of them.

## Not done

- A summary takes about 15 seconds. The build-speed gate (0081) will show if that moves the median.
- The mark is one number for every model. Read the `compact` rows after a week of builds and move it.
- Fox's standing prompt already sends reading to the explorer. No change there.
