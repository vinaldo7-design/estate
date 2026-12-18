# 0134: More answers by code from Selina and Gordon

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Decisions 0119 and 0123 gave Selina and Gordon ten requests that code decides. Five questions Mr Nair asks most still went to a talk turn: what is in the brief, what Selina found on a topic, what the agents spent, what Gordon recommends on the ladder, and whether the estate is clean. A talk turn costs tokens and answers from a desk that holds part of the record. Her store and his record already hold each answer in full.

## Chosen

Five more requests are decided by code in `peers.act`, with no model call. Each one reads and writes nothing.

- **"Selina, what's in the brief?"** (also "read me the brief", "the brief", "what's worth my time?") gives the newest brief's top five items, best first, as her phone page orders them. Each line has the number a thumb uses, the desk and the headline cut to 160 characters. A private item is marked "(private)". Before her first night run she says she has not filed a brief.
- **"What did you find on X?"** (also "anything on X?", "search for X in your findings", "search your findings for X") is a word search over her findings store. Every word of the topic must start a word of a finding's claim, topic label or quote. She lists up to five matches, newest first, each with its day, its desk and the claim cut to 200 characters. With no match she says so and tells him that "look into X" runs it now.
- **"Gordon, spend"** (also "what did we spend today?", "who is spending?") lists the last 24 hours of tokens for each agent from `estate.usage_by_agent`, the largest first, under the total. With no usage ledger he says the record is silent.
- **"Gordon, ladder"** (also "the ladder", "what should be promoted?") reads his newest recommendation for each class: a count of promote, demote and hold, then one line per class with the reason cut to 160 characters. The reply ends "This is a recommendation only. I change no rung."
- **"Gordon, status"** (also "are we clean?", "how is the estate?") reads the newest inspection: how many groups pass, fail and cannot be told, and the names of the groups that fail and that cannot be told. With no inspection on record he says so and that "inspect" starts one.

Each agent's talk note names the new phrases.

## Why

The brief, the ladder and the inspection come from `oracle/page.py` and `gordon/page.py`, the functions the phone pages read. A chat reply and a page therefore agree on which five items are on top, which rows form one inspection and which groups fail. Spend comes from `estate.usage_by_agent`, which his spend check and his page already share.

Each pattern ends at the end of the message. "What's worth my time tonight?", "the brief was good", "spend less time on lint" and "status of PR 41?" stay talk turns. A search opens with "what", "anything" or "search", so "look into X" and "find out about X" still file a research request.

"Cannot tell" is counted on its own. Gordon calls the estate clean only when every group passes. A group that cannot be told gets the sentence "Nothing fails, Mr Nair, but I cannot call the estate clean."

A headline, a claim and a reason can hold text from the web, a diff or a log. Each is cut short and no evidence line is shown. The reply is plain text for his screen, as the replies to "more like 3" and "what failed?" are.

The search is by code because a search by a model would put web text and his words in one prompt with a tool. A word search cannot be talked into anything.

## Second choice

Put the full brief, the ladder and the inspection on each agent's talk desk and let the talk turn answer. The wording he could use would be looser. Every such question would cost a model call, and the brief's numbers would pass through a model before he typed "more like 3".

## Open

- A reply by code is stored in the agent's chat history like every other reply. `peers.talk_prompt` puts the last twelve rows of that history into a later talk prompt as plain lines, each cut to 600 characters, outside any data marker. A headline or a claim in a stored reply therefore reaches a later talk prompt unwrapped. The reply to "more like 3" has done the same with one headline since decision 0119. A talk turn has no tools, so such text can change what she says and nothing else. Wrapping history rows that came from an act is a change to the talk prompt and needs its own decision.
- "Anything on X?" accepts any topic, so "anything on TV?" is a search of her findings for "TV".
- "Spend" covers the last 24 hours, as his spend check does, and not the calendar day.
