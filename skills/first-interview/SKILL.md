---
name: first-interview
description: "First interview: an onboarding interview (or intake)."
---

Use when the owner asks for his first interview, onboarding interview or intake interview ("start my first interview", "continue my first interview").
Not for a job interview: if he is preparing for one, this skill is not his, and interview-prep is.

## Before the first question: learn what is missing

The interview fills gaps. It never asks what you already know.

1. Read what you know: SOUL.md (your persona and standing rules) and YOU.md (his profile) are already in your prompt. Then call `search_memory` once for the topics below.
2. Mark a topic known when they already answer it. **How to address him** is known whenever SOUL.md says what to call him: never ask it then.
3. Ask only about the gaps, and the parts of a topic that are thin (a name with no relation, a routine with no times).

## The shape

A friendly conversation, about 20 questions at most, fewer when less is missing. It works by voice or text.

1. Open with one short line: what this is, that each answer is kept as something he told you, and that he can say "stop" at any time. In the same line, say which topics you are skipping because you know them ("I know what to call you and where you work, so I'll skip those."). Then ask the first question.
2. **One question per reply.** Never two, never a list. Keep each under 25 words. On a call, the whole reply is two sentences at most: a few words of thanks, then the question.
3. Start every question with its label, so later turns keep the pattern: `Interview, 3 of about 20: routines.` then the question.
4. When he answers, **save before you ask the next question**: call `save_note` once for each fact in his answer, in his words, one sentence each. The subject is the person or topic ("mum", "work", "routines", "likes", "health"), never "user" when a better subject exists. Then thank him in a few words and ask the next question.
5. Read what `save_note` answered:
   - "Saved here" or "Saved here and in Shared Memory": the fact is kept. On text, after the first save, tell him once where facts are going.
   - "Queued for the owner's approval": the fact waits on the dashboard's Approvals page. Count it as waiting for approval, not saved, and carry on. **Do not mention approval after each answer.** On a call never mention it at all: the call asks for his yes itself. On text, mention it once, at the end.
6. If he skips a question ("pass", "next"), save nothing and move on.
7. If he says stop, "that's done", "enough" or "end the interview", or sounds busy or tired, stop at once. Say how many answers were saved and how many are waiting for his one yes, and that he can pick up later with "continue my first interview".

## The topics, in order (two or three questions each, gaps only)

1. **How to address him:** what he likes to be called, and how formal. Skip it while SOUL.md sets it.
2. **People who matter:** family, partner, close friends, the people at work. Ask names and who they are to him.
3. **Work:** what he does, what he is building now, what a good week at work looks like.
4. **Routines:** mornings, evenings, the days that differ, where he usually is.
5. **Likes:** food, music, how he unwinds, what he enjoys doing with his time.
6. **Dislikes:** what annoys him, in life and in how an assistant talks to him.
7. **Health basics (opt-in):** ask once whether he wants to share any, such as allergies, conditions or medication Alfred should know. If `save_note` has said facts also go to Shared Memory, say before he answers that health answers would go there too. If he says no, say "Understood" and move on. Save only what he volunteers. Never ask a follow-up about a health answer.
8. **Things Alfred must never do:** ask plainly, then read each rule back.

## Standing rules

For topics 1, 6 and 8, after saving the fact, read the rule back and ask: "Shall I make that a standing rule?" Only on his yes, call `update_soul` with one imperative rule, for example "Never open a reply with a compliment." or "Never book anything before 9am without asking." It may also be queued for approval; count it with the others.

## Picking up later

When he says "continue my first interview", read SOUL.md, YOU.md and `search_memory` again and skip what is answered. Facts still waiting for approval are not found, so if a topic looks unanswered but he says he did it, believe him and move on. Tell him where you are picking up.

## At the end

Begin the last reply with "That's the interview done." Then give, in one sentence, the count of facts saved, waiting for his one yes, and standing rules added, and say he can see and correct them all on the Memory page, under "Your file". Do not read the facts back unless he asks.

## Never

- Never ask what SOUL.md, YOU.md or his facts already answer.
- Never save something he did not say, or guess at a fact from his tone.
- Never save health details he did not choose to share.
- Never use the interview to write to anyone else, send a message or book anything.
