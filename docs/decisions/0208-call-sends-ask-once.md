# 0208: On a call, a drafted text is read once, asked for once, and "Sent, sir." waits for the send

Date: 2026-12-12. Written by Claude Code, not Fox, from the traces of the owner's call at 00:32 SGT on 12 Dec (approval request 31, a text to a friend about the local model test).

## What happened on that call

- The turn took 25 seconds: 19 to the reply (seven `own_work` look-ups, then about 7 seconds writing the 1,000-token text into the tool call) and 6 more for memory consolidation, which the phone waits out before it asks for the yes.
- The draft was heard three times. The reply described it in three sentences; the phone's ask then read the request summary aloud, which is the recipient's email address and the first hundred characters of the text, ending "The que..."; and five minutes later, after the owner had already said yes and the text had gone, Alfred asked again whether to send it.
- The second ask came because a verdict never reached Alfred's conversation: his window still held his own "it isn't sent yet".
- The yes was answered "Done." whatever the send returned, and a send that hung waited up to 30 seconds before failing.

## Chosen

- **A write queued by the turn just spoken is asked with the question alone**: "Shall I send it, sir?" (`call.ask_line(request, fresh=True)`). Both call doors (`phone.js`, `js/call.js`) note the ids from that turn's `approval_queued` events and send `fresh` to `/call/narrate`. An older send is named by its recipient only, never its text.
- **The call prompt (`style.CALL_ASKS`) tells Alfred** to say who a draft is to and what it covers in one sentence, never to read it out, and never to ask whether to send it.
- **After a yes, one short line, said only once the run has returned** (`call.done_line`): "Sent, sir." only when `send_imessage` reports "Sent to", "That didn't send, sir." with the reason on the Approvals page otherwise, and a pointer to Automation in System Settings when Messages refused permission. Other writes get "Done, sir."
- **A blocked send fails fast**: `imessage.SEND_SECONDS = 10` (was 30), and a timeout is said as "Messages did not answer within 10 seconds".
- **Every verdict joins Alfred's conversation** (`dashboard._verdict_in_window`): one exchange, "[Request 31, send_imessage: approved]" and the first 300 characters of the result, from source `verdict`, which is never consolidated into the owner's memory. This holds for a yes on the Approvals page too.

## Why

The owner's words for what a call should do: read the draft once, ask once, and after the yes say something short like "Sent, sir", only once the send is confirmed; a blocked send should fail fast with a clear line. Every change above removes one of the repeats or waits found in the trace.

## Second choice

- **Drop the reply's description and let the ask read the draft.** Rejected: the ask would then recite the text, which is the slow, repeated part, and a reply that says nothing about the draft leaves him nothing to check.
- **Say "Sending" at once after the yes.** Rejected: the owner asked for silence until the send is confirmed.

## Not done

- "Sent" means Messages accepted the text. Reading delivery back from Messages' own database would need Full Disk Access for the dashboard's process; not attempted.
- The 6 seconds of consolidation before the ask are unchanged: the verdict is refused while a turn holds the lock, so asking sooner would invite a refused yes.

Eval: `evals/deterministic/test_call_sends.py`.
