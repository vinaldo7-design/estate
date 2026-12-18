# 0058: The first interview

**Date:** 2026-12-09

Part of the owner's "second you" plan (ranked list of 2026-12-09, rank 3).

## The task

A friendly interview of about 20 minutes, by voice or text, so Alfred learns
the owner in one sitting instead of fact by fact: the people who matter, work,
routines, likes, dislikes, the health basics he chooses to share, what Alfred
must never do, and how he wants to be addressed. One question at a time, each
answer saved as a fact the owner said (confirmed provenance, decision 0021),
and an offer to stop at any point.

Files: `skills/first-interview/SKILL.md` (new),
`evals/deterministic/test_skill_triggers.py` (its messages both ways),
`evals/deterministic/test_first_interview.py` (new). Done means the skill
loads on its own messages, loads on none of the everyday ones, never takes a
job-interview message from `interview-prep`, and its rules are pinned.

## Chosen

A Markdown skill only, the lowest rung of the footprint ladder: no Python, no
new store, no new tool.

- **Saving.** Every answer goes through `save_note`, which already writes
  `source='user'` and `confirmed=1`: the provenance of something the owner
  said. A test pins that, since the skill depends on it. "Never do" rules and
  the form of address are also offered to `update_soul`, after he says yes, so
  they shape every later turn and not only retrieval.
- **Approvals.** `save_note` and `update_soul` are writes, so on the owner's
  ladder they may run at once or be queued (`estate/runtime/approvals.py`).
  The skill reads `save_note`'s answer: "Saved here" is counted as saved,
  "Queued for the owner's approval" as waiting, and he is told once which it
  is. No auto-approve rule was added: the ladder is the owner's to set, and
  the Rule of Two must still hold. A test pins the queued wording the skill
  reads.
- **Trigger.** The description is "First interview: an onboarding interview
  (or intake)." Its words of three letters or more are `first`, `interview`,
  `onboarding` and `intake`, and the loader needs two. A first draft also had
  `getting` and `know`; the reviewer found everyday pairs they make ("let me
  know when my interview is", "do you know what my first meeting is",
  "getting to know Alex"), now pinned as near misses. Words such as `alfred`,
  `about`, `likes`, `get`, `one`, `time` and `question` were left out for the
  same reason.
- **Health and Shared Memory.** With Shared Memory connected, `save_note`
  sends each fact there too. By the health question, earlier saves have said
  whether it is connected, and the skill says before he answers that health
  answers would go there too.
- **Later turns.** The loader matches each message on its own, so the skill's
  body is in the prompt only on the turn that starts the interview. The body
  therefore tells Alfred to label every question ("Interview, 3 of about 20:
  routines.") and to save before asking the next one. The label and the
  `[tools used: save_note ...]` note stay in the chat history and carry the
  pattern into the turns that follow.
- **Health.** Asked once, as an opt-in; nothing is pressed for, and nothing is
  saved without his yes.

## Why

The interview is a way of talking, not a new capability: every tool it needs
(`save_note`, `update_soul`, `search_memory`) exists. A skill is the house's
place for "how to act", and it loads only when asked for, so it costs the other
turns nothing. Voice and the phone cannot send slash commands (the phone
answers "Commands run from the Mac"), so a phrase trigger is the only one that
works on every channel.

## Second choice

A `/interview` chat command that pins the skill for the whole session. It
would fix the later-turns gap for certain, but it needs Python in the dashboard
and the session (a sticky skill), and it would work only from the Mac's
dashboard: not from voice or the phone, where an interview is most natural.
Worth building if real interviews show Alfred dropping the pattern after the
first question.

## Gaps

- **Later turns lean on history.** If Alfred stops saving answers part way
  through, the fix is the sticky skill above.
- **Only named phrasings load it.** "interview me" has one word of three
  letters or more, and "get to know me" shares none, so neither loads it.
  "start my first interview", "run the onboarding interview" and "let's do the
  intake interview" do. Precision was chosen over recall: a loose trigger
  would put a 20-minute interview into ordinary questions.
- **Queued answers and resuming.** A fact waiting for approval is not found
  by `search_memory`, so a resumed interview may ask about a topic again; the
  skill says to believe him and move on.
- **"my first job interview is tomorrow"** scores two for both this skill and
  `interview-prep`. `interview-prep` wins the tie (scan order) and loads
  first; this one loads second, and its body says to step aside for job
  interviews.
- No real interview has been run: the evals check the skill's trigger and
  text, not a model's behaviour.
