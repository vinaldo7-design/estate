# 0207: The Precinct's command centre is Gordon's workbench

Date: 2026-12-11. Written by Claude Code, not Fox. The owner approved option B, "workbench", for Gordon on 11 Dec 13:12 SGT (spec agent-command-centres-spec.md, canvas row 3, Gordon-C2) and asked Claude to build it alongside Fox's queue ("you can build too and pass logs to him").

## Chosen

- **`#centre/precinct`: the chat with Gordon at 42%, and a workbench beside it with four tabs, Case, Charge sheet, Drills and Ladder.** The shell (decision 0200) draws the head, the chat and the call; `views/centre-precinct.js` registers the room with `ctrRoom` and draws only the bench.
- **Case**: the verdict under discussion. For a review, its Done-means lines and how each was decided (by code or by the judge), the flags code raised with the lines that raised them, and the receipts (verdict ids and times). A review's run is the rows since the one before it ended with "overall", so an older review's lines never mix in.
- **Charge sheet**: every subject whose newest verdict is a fail or a can't tell, fails first. A pass is never on it, and can't tell is never shown as a pass.
- **Overrule**: read, never written. A merge card the gate blocked (`gate: "block"`) that was shipped anyway is shown as "Overruled, verdict kept", with the owner's words only when the card holds them, else "not recorded".
- **The chat drives the bench**: "PR 32" opens that review's case, "t-7731" a claim, and "charges", "drills" or "ladder" open those tabs. A case picked on the bench reads the room again with `?case=<check>:<subject>`.
- **Call** shows Gordon's sight in the chat column; the bench stays half lit (decision 0206 lets the call reach him).
- Data: `estate/ops/centre_precinct.py`, `build(home, query)`, everything opened read-only; drills and ladder come from his phone page's data (`gordon.page.data`), so the two cannot disagree.

## Why

The owner's rule for these pages: chat first, laptop first, and every figure from a store, with "not recorded" where nothing records it.

## Second choice

- **Option A, conversation with instruments** (threads rail, chat, live rail). The owner picked B for Gordon: a case is read as evidence, which needs the width of a bench.

## Not done

- An overrule typed in the chat is not stored with his words: no store keeps overrules yet. The page shows the one the merge card records.
