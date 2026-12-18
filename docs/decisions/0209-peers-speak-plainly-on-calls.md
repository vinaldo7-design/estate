# 0209: On a call, Donna and Gordon speak for the ear

Date: 2026-12-12. Written by Claude Code, not Fox, from the owner's call with Gordon at 01:10 SGT on 12 Dec.

## What happened on that call

He asked Gordon "what failed?". That question is answered by code from the record, with no model (`peers._failed`), and the answer was read out exactly as it is shown on a screen: "11 failing, Mr Nair", then seven lines such as "review, PR 149, flag permissions: 1 item(s): estate/runtime/gordon/profile.py: registry.register(tool)". He could not follow it. The talk prompts had no rule for a call at all, because the call flag never reached a turn with Donna or Gordon.

## Chosen

- **The call flag reaches them**: `dashboard._peer_turn` passes `spoken` to `peers.respond`.
- **`CALL_NOTE` joins the talk prompt on a call**: lead with the one thing that matters, at most two more short sentences, never read out an id, a file path, a hash, code, a flag name or a list of numbers, and (Gordon) offer the full list on the screen.
- **An answer from the records that is longer than one short line (`SPOKEN_ACT_CHARS`, 200) is retold by a talk turn** on a call, with the answer given as data in the prompt and the order to invent nothing. A short one ("Inspecting now, Mr Nair.") is spoken as it stands, with no model call.
- **Off the plan route** no talk turn can run, so the ear gets the first line and "The full list is on your screen."
- Typed, nothing changes: the list stays exact.

## Why

The owner's words: Gordon "started spewing it in a manner I couldn't understand". The record's list is right for a screen and wrong for an ear; a listener needs the one thing that matters first.

## Second choice

- **A fixed spoken template for each answer** (count, then the PRs, then the flags). Rejected: there are a dozen answer shapes across Donna and Gordon, each would need its own template, and a template still cannot choose what matters most.

## Not done

- The retelling adds a model call, about three seconds, to a long answer on a call. A short one costs nothing.

Eval: `evals/deterministic/test_peer_calls_plain.py`.
