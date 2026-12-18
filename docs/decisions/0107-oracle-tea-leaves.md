# 0107: The Oracle, step 7, first part: reading the tea leaves

Date: 2026-12-11. Built by Claude Code from the Oracle build spec (step 7, "later") and her persona.

## Frame

Mr Nair asked her to "read the tea leaves". Her persona says what that means to her: one mention is noise; a third week running is a pattern. Step 7 also lists the Sunday digest, prediction scoring, talking to her by name and her own voice.

## Chosen

- **The editor names the topic; code counts it.** Each scored finding carries a two-to-four-word topic label, normalised by `editor.topic_key` and stored on the finding. `patterns.recurrence` counts the ISO weeks running (ending this week) a topic has surfaced, the distinct sites it came from and all mentions.
- **A pattern is three weeks running from at least two sites.** The brief adds "Week N running ... A pattern now." to such an item, and "Seen N times ... Not yet a pattern." to a repeat that is not one.
- **The Sunday digest by code.** On Sunday night the run writes `digests/<year>-W<week>.md`: the week's brief items by desk and the week's patterns. No model call.
- **Prediction scoring stays with Gordon** (his step 6), who scores her ledger's predictions past their check-by dates. Talking to her by name and her voice wait for the call and chat pages, which Fox is rebuilding tonight.

## Why

A model asked "is this a pattern?" will find one. A count over stored labels cannot, and the persona's words for it are then true by construction.

## Second choice

Cluster findings by the words of their claims, with no label. Rejected: two reports of one subject rarely share enough words, and the counts would be noise.

## Done means

`evals/deterministic/test_oracle_patterns.py` passes: labels normalised; one mention is noise; three weeks from two sites is a pattern; a gap breaks the run and one site is never a pattern; the digest lists only this week; the night run writes it on Sunday. `make eval` shows no new failure.

## Out of scope

Talking to her by name, her voice, and prediction scoring (Gordon's).
