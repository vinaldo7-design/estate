# 0253: Reapply PRs 182 and 184 on current trunk

Date: 2026-12-14. Carries decisions 0226 (PR 182) and 0229 (PR 184) onto
trunk unchanged in intent.

## Problem

PR 182 (give a verdict while a turn runs, with Gordon's fix of the lock
race in `_when_lane_frees`) and PR 184 (one talk-model picker next to Send
in every chat composer) both passed review, but were branched from
`fb0b1447` and trunk has moved on (Gordon checks first, decision 0247;
the `checking` status; centre and command page changes). Job 76 could not
merge trunk into those branches, because the workshop cannot push to them.

Spec: start from trunk in this job's worktree and reapply each PR's change
by hand, one commit per PR, resolving overlap with trunk. Files touched are
exactly those the two PRs touched. Done means `test_verdict_while_busy.py`
and `test_talk_picker.py` pass on trunk with the rest of the deterministic
suite no worse than the scoreboard.

## Chosen

Reapply each PR as one commit on this job's branch, with the old PR's
decision record and evals carried over, and one new PR whose body says
which old PR each commit replaces. Where trunk changed a file the PR also
changed, trunk's change is kept and the PR's change is laid on top.

One overlap needed a choice. PR 184 set a real `disabled` on the room
Send while a pick saves, but trunk's decision 0223 keeps the room Send
enabled and only `aria-disabled`, so a press can say why it did nothing.
Trunk wins: the room Send is `aria-disabled` while a pick saves, and
`ctrSend` refuses with a note under the composer. `test_talk_picker.py`
checks the guard, and decision 0229 says so.

## Why

It is the way jobs 65 and 68 reapplied passed work, and it keeps each PR's
change reviewable as its own commit.

## Second choice

Two separate PRs from two branches. The workshop gives one branch per job,
so one PR with two commits is simpler and says the same.
