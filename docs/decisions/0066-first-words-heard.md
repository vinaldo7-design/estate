# 0066: His first words after a reply are heard

**Date:** 2026-12-09

The owner said Alfred missed his first sentence each time he spoke. After every
reply the phone ignored the mic for 700 ms (the echo tail, decision 0032).
In Speaker it then reopened the mic it had released for playback (decision
0033), and iOS takes a moment more to do that. All the while the screen said
"Listening". Anything he said in that gap was dropped.

## Chosen

- In Speaker the mic reopens as soon as the last line ends. Nothing was
  recorded during playback, so there is no echo in the buffer, and the reopen
  takes longer than the room's echo lasts anyway.
- In Handset, where the mic stays open with echo cancellation, the tail is
  `PH_HANDSET_TAIL_MS` (250 ms) instead of 700.
- The label says "One moment" until the mic is live, and "Listening" only
  then.
- The pre-roll kept from before his voice crosses the bar goes from 4 chunks
  to `PH_PRE` (6, about half a second).

## Why

Each closes part of the gap without letting his own echo back in: the
Speaker mic was closed during playback, and Handset still has a tail.

## Second choice

Keep the mic open in Speaker too, as Handset does. It would close the gap
completely, but iOS then plays through the earpiece route at a lower volume,
the problem decision 0033 fixed.

## Not checked

A real call on his iPhone. The evals pin the code, not the timing on a phone.

## Evals

`evals/deterministic/test_first_words.py`.
