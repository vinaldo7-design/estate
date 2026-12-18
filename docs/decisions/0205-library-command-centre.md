# 0205: The Library's command centre is Donna's workbench

Date: 2026-12-11. Written by Claude Code, not Fox. The owner approved option B, "workbench", for Donna (then Selina) on 11 Dec 13:12 SGT (spec agent-command-centres-spec.md, canvas row 3, Selina-C2; Selina is now Donna and the Rooftop is now the Library) and asked Claude to build it alongside Fox's queue.

## Chosen

- **`#centre/library`: the chat with Donna at 42%, and a workbench beside it with four tabs, Brief, Requests, Shelf and Patterns.** The shell (decision 0200) draws the head, the chat and the call; `views/centre-library.js` registers the room with `ctrRoom` and draws only the bench.
- **Brief**: this morning's items, best first, from her phone page's data (`oracle.page.data`), so the two cannot disagree. Each item opens to show why it matters, each source with its type, date and the quote she kept, and Gordon's sourcing verdict on it when he checked it.
- **Requests**: every request filed with her, who asked, what for (tonight, now, standing), its status, and her one question back. A refused request shows its reason and never the words (wall 5): the payload withholds them, not only the page.
- **Shelf**: what she read and kept off the brief, newest 40.
- **Patterns**: counted by code from her store, as `patterns.py` counts them: three weeks running from two sites or more is a pattern; a topic seen more than once otherwise is watching. Each with its mentions per week for eight weeks.
- **The chat drives the bench**: "item 2" opens that item, "request", "tonight", "shelf" and "pattern" open those tabs.
- **Call** shows her cat's eye in the chat column (decision 0206 lets the call reach her).
- Data: `estate/ops/centre_library.py`, `build(home, query)`, her store and Gordon's opened read-only.

## Why

The owner's rule for these pages: chat first, laptop first, every figure from a store, "not recorded" where nothing records it. Web text (headlines, quotes, links) is shown as text, and a link opens with no referrer.

## Second choice

- **Option A, conversation with instruments.** The owner picked B for Donna: her work is documents with sources, which needs the width of a bench.

## Not done

- Thumbs and "follow up tonight" buttons on the bench. The phone page has them; here they go through the chat for now.
