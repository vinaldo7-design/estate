# 0212: Self-description from live tools

Date: 2026-12-12. Written by Claude Code, not Fox. Asked who he was, Alfred did not mention iMessages and Fox did not mention that he builds and maintains Donna and Gordon. Their self-descriptions were static persona text that goes stale as tools are added.

## Chosen

- **`estate/runtime/self_desc.py` builds a "What you can do" section** (at most 1,200 characters): one fixed role line, then the capabilities, then an instruction to answer from the list and not undersell it. `tool_search` is skipped as plumbing.
- **Alfred:** the list is his turn's live registry (name and first sentence of each description; names only if that does not fit), passed to `Session.build_system(tools=...)` by `app.py`. A new tool such as `send_imessage` appears with no edit. It sits in the stable prefix (`system.self_description`).
- **Fox:** the role line (he builds and maintains the whole Estate, Alfred, Donna and Gordon) in both the build and talk prompts. No tool names: test_fox pins that his prompt carries none of Alfred's, and `ask_oracle` is in both registries.
- **Donna and Gordon:** no tools in a talk, so the list is `peers.ACT_WORDS`, the phrases code answers, kept in step with `ACTS` by a test, plus their scheduled work.
- `evals/deterministic/test_self_description.py` pins all of it.

## Why

A list built from the registry cannot drift from what the agent can do. Persona files stay the owner's own.

## Second choice

- **Edit each persona by hand.** Cheap, but it is the cause of the problem: the next tool goes stale again.
