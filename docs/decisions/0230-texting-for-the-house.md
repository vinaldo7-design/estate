# 0230: Texting for the house

Date: 2026-12-13. Job 54, approved by the owner.

Alfred, Lucius Fox and Donna may each text anyone from the owner's iMessage.
Gordon never texts. Every send waits for the owner's Approve on a card.

The texts sent so far made five mistakes again and again: speaking as the
owner ("Miss you lots", "Night x", "Dad's probably right"), introducing
himself twice ("Alfred here: Hello Rosa, it's Alfred"), misreading the
thread (answering an old message, mixing up whose plans were whose), adding
what was not asked for or was told to drop, and wavering between send, draft
and "open it yourself" with a "shall I" on top of the card.

Files: skills/texting/SKILL.md, estate/tools/imessage.py,
estate/runtime/texting.py (new), estate/runtime/fox.py,
estate/runtime/peers.py, estate/runtime/approvals.py (summary only), the FOX
and ORACLE personas, evals/deterministic/test_texting.py and
evals/judge/test_texting_voice.py. Done means the deterministic evals below
pass on today's real mistakes as fixtures, and the judge eval scores the
Sana fixture for voice and staying on point.

## Chosen

- A skill, skills/texting/SKILL.md, loaded only when a message is about
  reading or replying to texts. It holds the steps: read the thread fresh, set
  out who said what and when, answer only what he pointed at, include only
  what he asked for, write in your own voice, no introduction, no sign-off,
  one send said once, no "shall I".
- Code catches what a prompt cannot promise:
  - the prefix follows the agent: "Alfred here: ", "Fox here: " (not "Lucius", which test_team_greetings keeps out of every prompt; superseded by decision 0235: Fox now signs "Lucius here: "),
    "Donna here: ";
  - `signed()` strips any self-introduction the model wrote, so a text is
    signed once;
  - `draft_problem()` refuses a draft that speaks as the owner (affection, a
    kiss sign-off, a bare "Dad" or "Mum", a goodnight). Nothing is queued and
    the model is told to rewrite it;
  - `read_imessages` labels each line "you" (the owner's own) or
    "them (name)", oldest first, in local time, so the thread is read the
    right way round.
- estate/runtime/texting.py gives Fox's and Donna's talk turns the three
  iMessage tools (list, read, send) behind a PreToolUse hook. The hook forces
  every send into the approval queue, even one an allow rule would let
  through. Their work turns get none of them, and Gordon gets an empty
  registry. Fox still has no web tool (decision 0160).
- Donna's card shows the full recipient (name and number) and the full
  body, never cut at 160 characters, and opens with "Drafted by Donna, who
  reads the web: check the recipient before you approve."
- Talk turns go from 2 to 6 iterations, so a read, a send and the answer fit.

### The lethal trifecta, for Donna

Donna reads the open web (untrusted content), now reads the owner's texts
(private data), and can now send (a way out). Those three together are how a
planted instruction leaks private data. What keeps it closed:

1. She can send only from a talk turn the owner started on the dashboard.
   Her night runs and research desk build no texting tools at all.
2. Her talk turn has no search or page reader: what she reads there is his
   texts and her desk, not a fresh web page.
3. Every send is a card the owner reads in full: the whole recipient, the
   whole body, and the warning line. Nothing leaves without his Approve.

The leg left open is real: a finding on her desk came from the web and could
carry an instruction. The card is the last check, so it is never truncated.

## Why

The mistakes were in the drafts, not the plumbing. A skill teaches the habit;
code checks the parts that must hold every time (signature, voice, labels,
the queue). Forcing the queue in the hook, not only in the gate, means no
rule or ladder change can make a talk-turn text send unasked.

## Second choice

Let Fox and Donna hand every text to Alfred to send. Rejected: the owner
asked for each to text in their own name, and a hand-off would bring back
mistake (b), one agent introducing another.
