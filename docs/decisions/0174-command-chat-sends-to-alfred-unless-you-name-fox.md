# 0174: The Command page sends to Alfred unless you name Fox, and never drops a message silently

Date: 2026-12-11. Written by Claude Code, not Fox. The owner reported: "when i send a message in the chat on the command center in the dashboard nothing goes through it's buggy".

## Chosen

- **A name at the start, or the chip's pick, decides who gets a message; otherwise Alfred.** `command.route_guess` and the page's `cmdGuess` drop the keyword lists and "whoever he spoke to last". This is the rule `agents.route` already keeps on every other door.
- **A message is never dropped without a word.** If the page has lost the server, or a reply is still coming, the send is refused with a line under the command line saying why. A reply that never becomes a turn in the trace (a job queued for a busy Fox, a refusal, a command) is shown under the command line once the next read has had its chance.

## Why

Fox's job briefs arrive in the dashboard as the owner's own turns to Fox, so "whoever he spoke to last" was nearly always Fox, and words such as "test", "fix", "PR" or "message" pulled a message one way or the other. An everyday question went to Fox while he was building. There it was queued as a job or refused, and neither shows in the channel, which is drawn from the trace, so the message seemed to vanish. Claude Code reproduced it on 2026-12-11: a message with the word "test" became job 38, and nothing appeared in the log.

## Second choice

- **Keep the keywords and draw queued jobs in the channel.** That would make the queueing visible, but everyday words would still send the owner's questions to a builder, and the page would disagree with the phone, the call and the dock, which route by name only.

## Not done

- The page still reads the trace every 5 s, so a reply appears when its turn ends, not word by word.
