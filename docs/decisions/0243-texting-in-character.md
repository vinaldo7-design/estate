# 0243: Texting in character

Date: 2026-12-13. Builds on 0238, 0239 and 0241 (job 65). Landed on trunk by 0244.

## Context

Mr Nair liked Alfred's texts to his sister (approvals requests 52 and 55):
witty and well written. Since 0238 the texting skill says short, plain and
written to the reader, and the risk is that a model reads that as flat. Short
and written to the person does not mean without personality.

Spec: `skills/texting/SKILL.md` gains a step saying each agent texts in its
own personality (Alfred: dry butler wit and good manners, from his SOUL.md;
Lucius and Donna: their own), with one light touch of wit welcome, still
short, to the reader and never as Mr Nair. The "Bad and good" section gains
requests 52 and 55 (the name opener dropped, since texts are signed "Alfred
here: ") beside a flat report as the contrast. The report check,
`imessage.register_problem`, keeps refusing only lists of more than three
items, report phrases and the recipient written about as "her"; a rhetorical
question, an aside or a witty line passes. Fixtures 52 and 55 sit in
`evals/rosa_fixture.py`.

Done means: `evals/deterministic/test_texting_personality.py` proves the skill
names personality, fixtures 52 and 55 pass the check and are queued, and
request 73 is still refused; `evals/judge/test_texting_personality.py` scores
a draft on the Rosa fixture for warmth and wit as well as plainness.

## Chosen

A skill step and examples, with the check left as it is and pinned by tests.
The check already passes 52 and 55: neither has a list, a report phrase or
"her" wording, and both say "you". Its docstring now says wit passes.

## Why

Wit is a matter of register, which a model learns from examples, not a
regex. The code's job is to refuse the clear failures (a report, speaking as
Mr Nair); widening it to judge tone would refuse good texts. The judge eval,
kept apart from the deterministic ones, is where warmth and wit are scored.

## Second choice

A wit detector in `imessage.py` that warns when a text is too flat. Rejected:
it would guess at tone with word lists, flag plain texts Mr Nair asked for,
and add a refusal path with no clear rewrite instruction.
