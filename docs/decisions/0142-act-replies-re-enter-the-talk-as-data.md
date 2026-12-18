# 0142: A reply code composed re-enters the talk as data

Date: 2026-12-11. Built by Claude Code.

## Frame

Some requests to Selina and Gordon are answered by code from their records (decisions 0119, 0123, 0134): the brief read back, a findings search, a failing list, a review. Those replies quote headlines, claims and reasons, which are text from the web, a diff or a log. Each reply is kept in the agent's chat history, and the next talk turn puts that history into the model's prompt as plain lines. So someone else's text reached the prompt outside any data marker. Decision 0134 recorded this as open.

## Chosen

- **The log already says which replies code composed:** an act is stored with `act: true` in its row's meta.
- **In the talk prompt, such a reply goes inside the data markers** every other piece of third-party text uses: "an answer read to him from the records". A marker inside the text is broken up, as elsewhere.
- **What the agent said in a talk, and what Mr Nair said, go in as before.**
- **A row with no meta or unreadable meta is read as talk,** so older rows are unchanged.

## Why

Her output is data and never instructions, and the same holds for what Gordon quotes from a diff. A talk has no tools, so the worst a planted line could do was bend what the agent says next; boxing it costs a few tokens and closes even that. The flag was already on the row, so nothing new is stored.

## Second choice

Strip quoted text out of the history and keep only "he asked for the brief". It is tighter, but then "what did you make of item 3?" has nothing to refer to.

## Open

- **A talk reply that repeats a headline is not boxed.** It is the agent's own sentence. The desk it was read from is boxed.
