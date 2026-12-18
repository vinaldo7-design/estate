# 0140: What changed since the last inspection, and the heaviest turns

Date: 2026-12-11. Built by Claude Code.

## Frame

Gordon's page shows today's verdicts and a trend of counts. Two questions it could not answer at a glance: what is different from yesterday, and where the day's tokens went. The trend says "two failing, as yesterday" even when they are two different checks. Spend today is a total an agent, which hides that a handful of turns carry most of it: on this Mac one turn of Alfred's used 51 million tokens.

## Chosen

- **One line under the trend:** "Since the last inspection. 1 new failure: Dead code. Fixed: Lint." It compares the sight's segments of the two newest inspections. New means it fails now and did not then; fixed means it failed then and passes now. "Can't tell" is neither. With one inspection on record the line is absent.
- **"Heaviest turns" under Spend today:** the last day's three largest turns from `usage.jsonl`, each with its agent, the time it began, its model calls and its tokens. `estate.heavy_turns` adds up the ledger by turn.
- **Neither is a verdict.** A heavy turn is often a build that should be heavy, so no threshold calls it a fail.

## Why

Both are sums over records already kept, so they cost nothing and cannot disagree with the rest of the page. Naming the turn's time and agent is enough for Mr Nair to find it in the dashboard's turn view.

## Second choice

Make a heavy turn a failing check. Read against the real ledger, the largest turns are Fox's builds, so the check would fail on every day a build ran and teach him to ignore it.

## Open

- **A turn is not named,** only its agent, time and size. The ledger holds no title for a turn.
- **Not checked on a real handset.**
