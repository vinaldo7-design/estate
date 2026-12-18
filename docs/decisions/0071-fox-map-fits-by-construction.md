# 0071: Fox's code map fits his prompt budget by construction

Date: 2026-12-10. Status: built, from Claude Code's blind review of 333fc70
(decision 0070).

## The task

Fox's prompt before the brief must stay under `fox.PROMPT_TOKENS` (6,000) as
the repository grows. On 333fc70 it had about 210 tokens to spare, and the
only thing holding it was an eval on this repo: ordinary growth of the code
map would have turned the build red. Files: `estate/runtime/code_map.py`
(`compact` and `note` take a token budget), `estate/runtime/fox.py` (passes
the room left after FOX.md, the workshop note and the self card),
`evals/deterministic/test_fox.py`.

Done means:
- Fox's map is cut to the room left under PROMPT_TOKENS.
- Symbol names go first, one per module at a time, then the least central
  module lines, and a last line says how many modules were left out and how
  to find them.
- The workshop's own map (no budget) is byte-for-byte what it was.
- An eval on a very large fixture map shows his prompt under PROMPT_TOKENS
  with the left-out line present.

The same commit adds the owner's form of address to FOX.md: "Mr Nair", rarely
"Vinay" in a close moment, never "Master Nair".

## Chosen

`code_map.compact(entries, symbols, budget)`. With no budget it renders as
before. With one, it tries `symbols`, then fewer, down to none; if the map
still does not fit, it drops module lines in order of least central first and
appends the left-out line. Central means imported by more deterministic evals
(the `tests` field the map already has), then longer; ties fall to path
order. Line lengths are summed rather than the map re-rendered for each drop,
so a map of thousands of modules is cut in one pass. The room is
`PROMPT_TOKENS - 1 - estimate(head)`: the estimate rounds up per part, so the
parts' sum bounds the whole and the whole stays strictly under the cap.

## Why

- The cap becomes a property of the code, so the eval on this repo checks
  construction rather than luck.
- Symbol names are the least useful part of a line (the file is one Glob
  away); a module's purpose is what tells him where to go.
- Evals that import a module are a measure the map already holds, and a
  module many tests touch is one a builder is likely to need.

## Second choice

Rank modules by how many other modules import them. It is a better measure of
centrality but needs a second pass over every file's imports, and the map
would hold a field only Fox uses. The test count is already there.

## Left for later

- The left-out line points him at Glob, Grep and Read. The full map is in
  self.db, which sits outside the workshop copy where his hook does not let
  him read it; a way for him to query it is a change to the protected
  workshop hook, for the owner to decide.
