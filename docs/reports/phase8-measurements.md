# Phase 8 measurements (decision 0081)

Date: 2026-12-10. Measured by Claude Code on the Claude plan, with Opus 5.5 (Alfred's chat model), thinking off and one step. The script was `p8/ttfw.py` in the session's scratchpad, and the layouts alternated so that neither one always ran second. The persona and profile were synthetic text of the same size as the real ones, so none of Mr Nair's files were sent.

## Experiment 1: Alfred's prompt layout on the plan route

There were two layouts:

- Today, everything is in the system prompt: the persona, the profile, the rules, the memory hits, the clock to the second and 12 turns of chat.
- With the split, the system prompt holds only the first three. The memory, the clock and the chat go in the prompt, before the message.

| Layout | Turns | First word, median | Whole reply, median | Cache read per turn | Cache write per turn |
|---|---:|---:|---:|---:|---:|
| Today | 4 | 2.14 s | 3.56 s | 0 tokens | 4,736 tokens |
| Split | 4 | 1.77 s | 3.25 s | 3,753 tokens (after the first) | 987 tokens |

- **First word:** about 0.37 s sooner, roughly 17 percent.
- **Cache writes:** down about 80 percent.
- **Why today's layout never hits:** the clock changes inside the one system block, so the cache never reads it.

Result: the change is kept. With the real SOUL.md and YOU.md, the cached prefix is larger, so the saving should be at least this big. The earlier baseline of 5.4 s cold and 1.4 to 1.7 s warm was taken on the dashboard's call path, which adds TTS and the gate. Re-measure there after the merge.

## Experiments 2 to 4: Fox's prefix order, effort level, when to call the explorer, slice size

These were not run. Each needs a set of single-feature builds to compare, and none exist yet. Fox's own phase jobs took 15 to 20 minutes each, with 135 to 217 steps, so they are not comparable. Instead:

- Fox's prompt already puts the stable parts first and the brief last (decision 0070).
- The new build gate reads every single-feature job from 11 December. That gives a fair baseline for one change at a time.
