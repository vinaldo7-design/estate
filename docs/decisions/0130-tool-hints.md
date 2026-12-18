# 0130: A tool his words point at is loaded for that turn

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for fixes that make Alfred faster and more token efficient.

## Frame

With tools on demand (decision 0100) five tools are sent on every call and the other sixteen are found when the model reaches for one. Finding one is a model call of its own: "Book dentist tomorrow at 3pm" took three calls, the middle one only to load `create_event`.

## Chosen

`TOOL_HINTS` in `estate/app.py`: a short list of words for ten of the other tools ("book", "calendar", "diary" for the calendar pair; "note"; "fox"; "forget"). `hinted_tools(message)` matches whole words in his message, and a plan turn passes the core plus the hinted tools as its always-loaded set. Nothing else changes: an unhinted tool is still found the old way.

## Measured

Live through the real app on the plan, Sonnet, a fresh home, two runs each:

| Message | Before | After |
|---|---|---|
| "Book dentist tomorrow at 3pm for an hour." | 3 calls, 14,484 tokens, 8.5 s | 2 calls, 9,708 tokens, 6.8 and 7.3 s |
| "What's on my calendar tomorrow?" | 3 calls, 6.6 s | 2 calls, 5.5 and 6.4 s |
| "Hello Alfred" | 1 call, 2.1 s | 1 call, 2.0 s |

## Why

A wrong hint costs one definition for one turn, about 200 tokens. A right one saves a whole call, about 5,000 tokens and a second or two. A missed one costs nothing new.

## Second choice

Put the calendar tools in the core. In 209 of his chats a calendar tool was called once, so every other turn would carry 370 tokens for nothing.

## Not done

- The hints are a hand-written list. They could be learnt from the trace: the words in the messages of turns that searched for each tool.
- Calls (the voice channel) take the same path, so a spoken "book" is hinted too; that was not timed.
