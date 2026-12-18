# 0068: Alfred and his owner each have their own file

**Date:** 2026-12-10

The owner's profile had been written into `SOUL.md`, the file that says who
Alfred is. Both shared the soul's one cap (2,000 tokens), and loading his
profile meant cutting four of Alfred's own manner lines. He asked for a soul
of his own.

## Chosen

`~/.alfred/YOU.md` is the owner's profile: who he is and how he wants
answers. `SOUL.md` stays Alfred: who he is, his manner, his rules.
`session.load_owner` reads `YOU.md` (never creating it), and `build_system`
puts it straight after the soul, under a heading, with its own cap
(`BUDGETS["you"]`, 1,200 tokens). `ALWAYS_LOADED_TOKENS` goes from 3,300 to
4,500 to hold both caps. The config hash covers both files, and the Memory
data carries `you` beside `soul`. Detail about him stays in facts, found by
topic.

## Why

Each file can grow to its own cap without cutting the other, and what is
about him can be read and changed without touching who Alfred is.

## Second choice

A larger soul cap. One number to change, but the two would still crowd each
other, and his profile would still be inside Alfred's persona.

## Evals

`evals/deterministic/test_owner_profile.py`, with `test_always_loaded.py`
and `test_block_budgets.py` extended to `YOU.md`.
