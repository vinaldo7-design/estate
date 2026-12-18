# 0119: Talk to Selina and Gordon

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Selina and Gordon were workers with a schedule. Mr Nair could not speak to either, neither remembered a conversation with him, and Selina had no way to learn what he liked. He asked for both to be full agents, as Alfred and Fox are. Their walls stay: Selina's talk never reaches the web, and Gordon changes nothing.

## Chosen

- **The name rule Fox has.** "Selina, ...", "/selina ...", "Gordon, ...", "Commissioner, ..." and "Commissioner Gordon ..." reach them on every door, and so does a message from a page that picked them. "Gordon's report" and "What did Selina find?" stay Alfred's. Her code name, oracle, is not a name she answers to.
- **A talk turn with no tools** (`estate/runtime/peers.py`). The prompt is the persona, what is on the agent's desk, how to talk, and the agent's own conversation so far. Selina's desk is her standing brief, her newest brief's numbered headlines, what he asked her to look into and her newest report. Gordon's desk is the newest verdict for each thing he checks, with the evidence for the failing ones. Everything read from a store is inside data markers.
- **Memory of the conversation.** Each talk is kept in `chat_log` under the agent's own source (`oracle`, `gordon`). A turn reads back the last twelve rows of its own source only. Those rows are never consolidated into the owner's memory and never join Alfred's window.
- **Three requests are decided by code, with no model.** "Selina, look into X" files a research request from him and starts it in the background. "More like 3" and "less like 12" are thumbs. "Gordon, inspect" starts his Estate inspection.
- **Her thumbs steer two things** (`oracle/feedback.py`). The editor is shown the headlines he marked up and down in the last sixty days. A desk three or more thumbs up on balance gets two more places in the brief; three or more down, two fewer. The thumb is also written to the ledger, where Gordon's hit rate per desk already reads it.

## Why

A talk with no tools keeps every wall where it was. His words to Selina cannot become a search query unless he asks for research, and that request passes her outbound privacy check like any other. Deciding the three requests in code means they cannot be talked into doing something else, and they cost no tokens.

## Second choice

Give each talk turn read tools (her store, his verdicts) instead of putting the desk in the prompt. It would answer deeper questions, but it puts a model between a web-fed store and a tool call. The desk in the prompt is enough for a conversation, and the full report is always in the tray.
