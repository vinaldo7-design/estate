# 0108: The Oracle's wild cards, themes from the owner's chats

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Mr Nair asked that Alfred send the Oracle wild-card ideas: themes he is discussing with family and friends on iMessage and WhatsApp, for her to research so he learns more about them. The Oracle is the only agent that reads the open web, and her walls say no private data goes into a search. The chats are the most private data on the Mac.

## Chosen

- **The topic crosses, the chat never does.** Once an evening (from 18:00, before her 01:00 window) `wildcards.run` reads the newest six conversations from each app through Alfred's own read-only chat tools. One model turn with no tools names at most two general topics, each a place, idea, technology, book or event, and nothing about a person.
- **Code checks every topic before it is filed.** A topic holding a word from a contact's name is dropped. `requests.ask` then runs the privacy check every request runs, which covers names, emails, phone numbers, home paths and personal-memory subjects. A refusal is kept with its words withheld.
- **A wild card is an ordinary request.** It is filed from Alfred with a fixed `why` line that says only that it came from the owner's conversations, and the night run serves it inside Alfred's share of her budget.
- **The brief lists them.** Each filed wild card appears under "Wild cards" with where its report is, and the readout reads it.
- **The rate is limited.** There are at most two a day and one spotting turn a day. A topic is not asked again within 30 days. `ORACLE_WILDCARDS=off` switches it off.
- **The day's record holds topics and outcomes, never chat text.** A test plants a canary in the chat and finds it nowhere in her store.

## Why

The spotting turn has no tools, so the chat text can leave it only as a reply, and the reply is parsed down to topic strings. Those strings then pass the same outbound check as any request. Wall 5 holds by code, not by asking a model to be careful.

## Second choice

Let Alfred file wild cards from his own chat turns with `ask_oracle`. That catches only the themes he happens to notice while helping with something else, and runs his main loop on a task it was not asked to do. A separate evening pass is cheaper and predictable.

## Open

- A contact whose name is also a common word (a "Paris") will block that word as a topic. That is the safe way to be wrong.
- WhatsApp is read only if the WhatsApp Mac app is installed and Alfred has Full Disk Access. An unreadable app gives nothing, and the day goes on.
