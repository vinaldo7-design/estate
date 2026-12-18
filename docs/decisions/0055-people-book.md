# 0055: The people book

**Date:** 2026-12-09

Part of the owner's "second you" plan (ranked list of 2026-12-09, rank 8).

## The task

A read-only dashboard page, `#people`, with one card per person Alfred knows
about: who they are to the owner, the facts about them with each fact's
source, when they were last mentioned, and the open promises either way. It is
built on request from what state.db already holds: the semantic facts whose
subject is a person, and the promises ledger (decision 0054). No new store.

Files: `estate/memory/people.py` (the reading and merging), one route
`GET /api/people` in `estate/ops/dashboard.py`, the view
`estate/ops/static/views/people.js` with `people.css`, the rail link in
`index.html`, its title in `js/main.js`, and `evals/deterministic/test_people.py`.
Done means the route serves the cards from a tmp state.db, the merge and
person rules below are pinned by evals, and the page is wired in with the
rail count, route pins and design tokens the dashboard tests check.

## Chosen

Decision 0057 adds a second path, tried first: a subject naming the owner's
relation ("user's mum", "vinay's mother's phone") goes on that relation's
card. The name rule below is unchanged for everything else.

A pure read, computed per request, from state.db opened read-only:

- **Who counts as a person.** A fact's subject is a person when its shape is a
  name (one to three words of letters, no digits, colons, slashes or
  possessives like "vinay's", and no word such as "project" or "vault") and
  there is evidence it is a person: it is named in a promise, or one of its
  facts uses a relation word ("sister", "colleague", "manager"), a pronoun
  ("he", "her") or a person verb ("birthday", "lives in", "works at").
  "Client" and "partner" are not evidence, because a company is one too.
  Letters in any script count ("José"), and trailing full stops are dropped.
  The owner is never a card: the summariser's words for him ("user", "me"),
  and his full and first name from git's `user.name`, which selfmem already
  uses for him. His surname alone is not him, since a relative shares it.
- **Merging name variants.** Two subjects are one person when they are the
  same name after case, spacing and a leading title ("Dr", "Mr", "Ms", "Mrs")
  are dropped. A first name alone ("Sam") joins a full name ("Sam Patel")
  only when exactly one known full name starts with it; with two ("Sam Patel"
  and "Sam Lee") the bare "Sam" stays its own card and lists both as possible
  matches, because guessing would put one person's facts on another's card.
  Promise names merge by the same rules.
- **What a card shows.** The display name (the longest variant, title-cased
  when it was written in lower case), the variants merged, the relation word
  and the fact it came from ("who they are to you"), every current fact (not
  closed or superseded) with its source (`user` or `consolidation`), its
  third-party origin (decision 0021), whether the owner confirmed it and its
  episodes, the last mention (the latest of its facts, its promises and the
  episodes whose summary names it), and the open and waiting promises, marked
  "you owe" or "owes you". Cards are newest mention first.

## Why

The facts and promises already hold everything the page needs, so a second
store would be a copy to keep in step. A people table to merge variants was
the one store the task allowed; the two merge rules above cover the variants
consolidation writes (case, a title, first name versus full name) without one,
and a rule in code can be pinned and read, where a table is one more thing to
fill. Requiring evidence before a subject counts as a person keeps subjects
such as "acme" or "python" off the page, at the cost of a person whose only
fact says nothing personal.

## Second choice

A `people` table that consolidation fills, with an alias column the owner
could edit to merge "Sam" into "Sam Patel" by hand. It would fix the
ambiguous first-name case, but it adds a store and a write path from the page
(which the task kept read-only). If the ambiguous cards prove common, an alias
list is the next step.

## Gaps

- A person whose facts carry no relation word, pronoun or person verb, and who
  is in no promise, does not get a card.
- Any name-shaped party to a promise becomes a card, so an organisation
  in a promise ("HMRC owes you a refund") shows as a person.
- A subject that is a thing but has a pronoun in a fact ("Acme: she runs it")
  also shows as a person.
- Nicknames ("Bob" for "Robert") are not merged.
- Facts about a person filed under another subject ("the user's sister is
  Priya" under "user") are not found; only the subject is read.
- The page has never been opened against real data: the tests use a tmp state.db.
  A read-only run of `people_data()` on the owner's store later found 0 people,
  because his facts name family by relation; decision 0057 fixes that.
