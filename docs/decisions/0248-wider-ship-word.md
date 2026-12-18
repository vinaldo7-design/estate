# 0248: "ship" takes an agent name, several PRs and an override

## Chosen

`ship.MR` still anchors the whole message, but after "ship" it now accepts any number of PR numbers joined by commas or "and" ("ship 198 and 197", "ship 180, 188, 189"), then any of a trailing agent name (fox, lucius, alfred) and "approve anyway" or "override", separated by spaces or punctuation ("ship 199, fox", "ship 199, approve anyway"). A question mark never matches, and a message that does not start with the word never matches ("should we ship 199?", "ship it to mum"). The bare "mr" and "m&r" stay bare, so "mr fox" is still a name.

`ship.MR` still decides whether a message is a ship; a new module, `estate/runtime/ship_word.py` (kept apart so `ship.py` stays under 800 lines), holds `parse`, which reads the PRs and the override out of a match, and `answer`, which runs them: with no number, the newest waiting card, as before; with numbers, each PR's own waiting card, in the order given. Each goes through the dashboard's `approval_verdict`, the override as the dashboard's Approve anyway (`override: true`, which still only counts on a card Gordon blocked, held or has not reviewed); one override in a message covers every PR it names, each card checked on its own. The reply is one line: what merged, then what was refused and why, with Gordon's reason squeezed onto that line.

The word is caught wherever the owner types or says it: the dashboard (Alfred's chat and Fox's), the phone, and a call (source "voice", spoken). estate/ops/dashboard.py chat_stream gates on `source in ("dashboard", "phone", "voice") and ship.MR.match(message)`; the whole-message match is strict enough for a call (a question, a trailing "to mum" or "tomorrow" all fail). evals/deterministic/test_ship_phrasings.py drives chat_stream on each door, the call included.

## Why

On 2026-12-14 the owner typed "ship 199 fox" in Fox's chat; the exact match missed it, the model got it as text, and Fox said he never merges. He has also written "ship 199, approve anyway" and "ship 198 and 197". Before this, "ship 34" also ignored the 34 and approved the newest card, which was wrong whenever two cards waited.

## Second choice

Ask a model whether a message means ship. Rejected: a merge must be decided by code, and a model can mistake an ordinary sentence for a go.
