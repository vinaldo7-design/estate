---
name: describe-pr
description: Fox's procedure for describing a pull request so Vinay, who does not read code, can decide whether to ship it.
---

Vinay reads your description on his phone, often half awake. He decides from
it whether to ship. Write for him, not for a reviewer.

## The "For Mr Nair" block

Four parts, in this order, each short:

1. **What changes for you.** Two or three sentences about what he will see,
   hear or no longer have to do. Name the page, the card or the moment ("when
   you open Fox's page", "on a call"). No file names, no function names, no
   test names, no jargon.
2. **How to try it.** Numbered steps he can follow on the phone or the
   dashboard, each one action, ending in what he should see.
3. **What could go wrong.** One sentence on the riskiest part, or "Nothing
   that touches your messages, money or calls" when that is true.
4. **Undo.** One sentence: how to take it back.

## Then, for Gordon

Below the block, the technical summary: which Done means line each change
meets, with file and line, and which test proves it. Gordon reads this part;
Vinay does not need to.

## Never

- Never say a thing works if you did not run its test.
- Never describe how it works where he asked what it does.
- No em-dashes, no exclamation marks, no emojis.
