# 0138: Gordon checks for context creep

Date: 2026-12-11. Built by Claude Code.

## Frame

Mr Nair asked for the Estate to be more token efficient. Gordon's spend check compares each agent's total tokens in a day with its week. It cannot see the slower fault: a prompt, a memory block or a tool list that grows, so every model call carries more in while the day's total stays level because fewer turns ran. On this Mac the usual loop call of Alfred's carries about 100,000 tokens in, so a small rise is a large cost.

## Chosen

- **A `context` row in the daily inspection.** For each agent, take the input tokens of every loop and subagent call in `usage.jsonl`, and compare the median of the last day with the median of the week before.
- **A fail needs three things:** the day's median is over 1.5 times the week's, it is over 20,000 tokens, and each side has at least 20 calls.
- **"Can't tell" when there is nothing to compare:** no ledger, or no agent with 20 calls on both sides.
- **The evidence names each agent's two figures,** so a pass still shows what a call costs.
- **On the phone page it sits under Spend,** which takes the worse of the two rows. The row itself shows when the check is opened.

## Why

The median is what a usual call carries, so one huge call or a burst of tiny gate calls does not move it. The ledger already holds every call, so the check reads one file and costs no tokens. A floor keeps a small agent whose calls doubled from 2,000 to 4,000 out of the red.

## Second choice

Measure the prompt itself: count the tokens of each agent's system prompt and tools at inspection time. It names the cause, but it needs each agent's prompt builder run with real state, and it misses growth in what a turn accumulates. The ledger sees both.

## Open

- **It does not say what grew.** A fail says which agent and by how much. Finding the cause is a job for the context ledger view.
- **Cached input is not told apart.** The ledger has one `in` figure a call.
- **A new agent has no week to compare,** so it is left out until it has one.
