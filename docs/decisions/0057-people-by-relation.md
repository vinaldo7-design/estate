# 0057: People named by relation

**Date:** 2026-12-09

Follows decision 0055 (the people book).

## The task

The owner ran `people_data()` read-only against his real state.db and got 0
people. His real fact subjects name family by relation, not by name: "user's
mum", "user's mother", "user's dad", "user's parents", "vinay's mother's
phone", "tailscale connection issue with mother's phone", "user's parents'
health tracking", "user's parents' meal logging system". Decision 0055 drops
every subject with a possessive, so none of them could be a card.

Files: `estate/memory/people.py`, `estate/ops/static/views/people.js` (one
line for the links), `evals/deterministic/test_people.py`, and the docs this
makes false (0055, `docs/status.md`, `estate/ops/static/views/README.md`).
Done means each real subject above is pinned in an eval as a person or not a
person, and the named-people evals pass unchanged.

## Chosen

A second path beside the name rule, tried first on every subject and promise
party:

- **A relation card.** A subject holds the owner's relation when a relation
  word (mum, mother, dad, father, parents, sister, brother, wife, husband,
  partner, son, daughter, friend, colleague, manager, boss, flatmate and the
  rest of `KIN`) is:
  1. the whole subject ("mum"), or
  2. owned by the owner: right after "<owner>'s" or "my" ("user's mum",
     "the user's parents' meal logging system", "master nair's brother"), or
  3. itself possessive inside a longer phrase, opening the subject or after a
     small word such as "with", "for" or "about", and not owned by anyone else
     ("tailscale connection issue with mother's phone"). "project manager's
     report" and "the doctor's office" are not cards.
  The owner is the summariser's words for him ("user", "me", "the owner") and
  his names from git's `user.name`: full name, first name, and "master"
  before the surname. "Priya's sister" is Priya's relation, not his, so it is
  no card.
- **Merging.** Mum, mother, mom and mummy are one card, "Mum"; dad, father,
  daddy and papa are one card, "Dad"; "co-founder" and "neighbor" join their
  other spellings. Parents is its own card, linked to Mum and Dad, and each of
  those links back to it (only to cards that exist).
- **Evidence.** A relation in the subject is evidence enough; no pronoun is
  needed.
- **Named people are unchanged.** A subject that holds no relation goes
  through decision 0055's name rule and first-name merge exactly as before.
  Relation cards never take part in the first-name merge. Two edges move: a
  bare relation subject ("friend", "mother") is now a relation card rather
  than a named one, and "master <surname>" is the owner, so never a card.

## Why

The facts consolidation writes about family on the real data are all of this
shape, so the page was empty for the people who matter most. Reading the
relation from the subject is one more rule in the same file, with no store
and no change to the summariser. Requiring the owner's possessive, or a
possessive relation with no other owner, keeps "dad jokes", "mother tongue"
and "Priya's sister" off the page.

## Second choice

Ask the summariser to write family facts under a person's name ("Mum") rather
than "user's mum". That fixes new facts only; the owner's existing facts would
still give an empty page, and it spends a prompt change on what a read-time
rule can do.

## Gaps

- The owner's own names come from git's `user.name`. Without it, only "user",
  "me" and "my" count as him, so "vinay's mother's phone" would be read as
  someone else's mother and left out.
- A relation that opens a subject and owns a thing ("manager's report") is
  taken as the owner's manager.
- Two different friends ("user's friend" about two people) share one "Friend"
  card.
- A fact about the owner's relation filed under "user" ("the user's sister is
  Priya") is still not read; only the subject is.
- This has been run only on fixtures. The real subjects above are copied into
  the evals as the owner gave them, not read from his store.
