# Local models on the Studio: Ornith and Qwen (2026-12-11)

Run by Claude Code, not Fox, on the Mac Studio, at Mr Nair's request: can a model running on the Studio itself be Fox's cheapest rung, and which of the house's basic agent jobs can it take?

## How it was run

- **The app:** Ollama 0.40.21, installed as a standalone binary in `~/.local/ollama` (not the Mac app), serving on 127.0.0.1:11434 with flash attention, one model loaded at a time and a 128k context.
- **Coding (Fox's work):** real slices replayed from Fox's earlier build jobs, run through the same harness Fox's workers use (Claude Code, pointed at Ollama's Anthropic-compatible endpoint by a small local proxy). Each slice had 2 retries, a self-check, a 100-turn cap and the same blind reviewer as Fox's real slices. A slice passes only if its test passes and the reviewer approves the diff.
- **Agent jobs:** 20 real inputs from the house's own records, 5 each for Alfred's chat, memory extraction, Donna's page reading and Gordon's claim checks. Each was answered by the local model and by the cloud model that job uses today, then judged blind by Sonnet: which is better, and would it be acceptable unchecked.
- **Speed:** the same 800-token coding prompt, twice per build.
- **Heat:** chip sensors read every 30 s through macOS's HID sensors (no sudo), plus GPU use from `ioreg`.

## Models

- **Ornith 1.5 35B-A3B** (a mixture of experts, about 3B weights active per token): the 8-bit GGUF build (39 GB loaded), plus an MTP drafting build (26 GB) and an MLX 8-bit build (37 GB) for the speed check. The agent jobs ran on its 4-bit build.
- **Qwen3.8 27B** (dense): Ollama's MLX 8-bit build, `qwen3.8:27b-mxfp8` (31 GB loaded).
- Flint 40B-A2B was pulled but dropped at Mr Nair's word, to save heat: same size class and slower.

## Results

| | Ornith 35B (8-bit) | Qwen 27B (8-bit MLX) |
|---|---|---|
| Coding slices passed | 3 of 7 | 3 of 3 (2 that Ornith passed, 1 it failed) |
| Minutes on the same 3 slices | 5.8, 25.8 (refused), 5.1 | 6.4, 32.3, 6.4 |
| Generation speed | 107 tok/s (MLX build 112, MTP 103) | 59 tok/s |
| Memory when loaded | 39 GB | 31 GB |
| Gordon's claim checks acceptable | 2 of 5 | 3 of 5 |
| Memory extraction acceptable | 0 of 5 | 3 of 5, and beat today's Haiku on all 5 |
| Alfred's chat, Donna's reading | 0 of 5 each (invented quotes and URLs) | not run |
| Hottest sensor | not logged | 70 C peak, no thermal warning |

Ornith's refused slices failed on test quality (tests that skip the real code path, a date-bound test, a null time dropped silently) and one hit the 100-turn cap. With thinking on, Ornith often returned nothing. Four requests at once on one loaded Ornith finished in 14 s and eight in 17 s, with memory rising only from 23.4 to 24.5 GB.

## Verdict

- **Qwen 27B** is the first local model good enough to try as Fox's cheapest rung, for small, clearly scoped slices only, with Opus as the step-up. Three slices is too few to trust; a seven-slice run is the next check.
- **Memory extraction** is the best agent job to move local: Qwen beat the cloud model on every input.
- **Ornith** is fast but not reliable enough for either.
- **A 24 GB MacBook Air** cannot run either model: the smallest 8-bit build needs 25 GB.
