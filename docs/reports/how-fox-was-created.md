# How Fox was created

Written 2026-12-10 by Claude Code, the blind reviewer, at Mr Nair's request, so that Alfred and Fox can both answer "how was Fox created?" from their own records. own_work reads this file, a section per heading.

## Summary

Lucius Fox is the house's only builder. He is a second agent profile in the same harness as Alfred, and Mr Nair approved him on 2026-12-10. Alfred stays the butler: his soul, Mr Nair's profile (YOU.md), voice, life tools and approvals. Fox writes, tests and ships code with a lean prompt that holds nothing about Mr Nair's life. The full plan is an artifact, "Lucius build plan": https://claude.ai/artifact/U1m9NdqKw1Adnpq8Dreyh1. It was written by a separate read-only planning thread and approved on 2026-12-10 at 11:17 UTC.

## Why a second agent

Before Fox, Alfred built himself through /workshop. Three problems came out of reading the code:
- A build held Alfred's single agent_lock for 12 to 20 minutes, so Mr Nair's calls queued behind it.
- A workshop turn carried Mr Nair's profile, his memories and 28 of Alfred's tools into every coding step. That put private data, untrusted text and a write path in one turn.
- The median workshop prompt was 37,305 tokens, against 11,683 for an everyday turn.

Separating the builder fixes all three. The decision is separation of concerns: one job per agent, each with the context its job needs.

## How the idea came about, in Mr Nair's words

- 2026-12-10, 10:03 UTC: "hold on i want him to be doing all this coding not you". From then on Alfred wrote the code, and Claude Code became the blind reviewer only.
- 10:22: "when he's in build mode shouldn't he not have to use such a heavy memory loop when in workshop?"
- 10:26: "we can build the build agent here -- let's give him a name and a persona ideate on the greatest builders of history I want him to just be focused on building and writing code so that's his job it's well defined and alfred can stay butler".
- 10:29: he asked for every angle to be scoped before anything was built, "it's my first time putting two agents into the same harness".

## Name, persona and voice

- **Name:** Lucius Fox, after the engineer who builds Batman's kit in the films. Mr Nair calls him Fox or Lucius. The runners-up were Hamilton (after Margaret Hamilton), Brunel and Daedalus. Lucius won because he belongs to the same household as Alfred.
- **Persona:** the character's role and manner, never an actor's lines or impression. He is calm and precise. He measures before he cuts, ships small tested pieces, explains plainly, and has a dry wit. He never over-promises and never discusses Mr Nair's personal life. The persona file is estate/runtime/personas/FOX.md, and Mr Nair's editable copy is ~/.estate/agents/fox/FOX.md.
- **Address:** Fox calls him "Mr Nair", and only rarely, in a close moment, "Vinay". "Master Nair" is Alfred's alone.
- **Voice:** cloned from Mr Nair's own recorded impression of the character, ~/.estate/agents/fox/voice/fox-impression.mp3 (16.5 s). It is never a film clip. Mr Nair picks between the first half and the whole clip in a blind test.

## Mr Nair's six decisions on the plan (2026-12-10, 11:17 UTC)

1. Fox v0 was built by one last Alfred /workshop turn, and Fox's first job removes /workshop. Build lessons, journal entries and decisions move to Fox's memory; Alfred keeps what he needs to know about his own capabilities.
2. Mr Nair tells Fox what to build, and Fox runs the engineering department. He may spawn his own subagents to build in parallel, with one writer per worktree.
3. Fox may research the web through a separate read-only subagent with no commit or merge rights. Page text is data, not instructions.
4. There is no daily build cap for now, and usage is logged per agent. Local coding models are paused; he only wanted to know they were possible.
5. Automatic rollback after a failed restart: yes.
6. Fox may read the full system logs and health, so that overnight he can audit the setup against the state of the art and propose improvements and new features. Nothing ships without Mr Nair's "mr".

## Standing rules around Fox

- One builder: only Fox writes code, under the worktree lock.
- Blind review: Claude Code reviews each pull request from its diff and its goal, not from Fox's account of it, and asks Fox for the changes.
- Merging needs Mr Nair's "m&r" or "mr", which mean the same thing. The harness merges. Fox never merges himself.
- Restarts come only from the launchd supervisor, when no turn, job or call is running. A process never restarts itself.

## Models

Mr Nair asked that Fox build himself on Fable 5.2, then left the split to Claude Code (11:55 UTC):
- Fable 5.2 for planning, design, hard multi-file jobs and the overnight audit;
- Opus 5.5 for normal builds;
- Sonnet or Haiku for mechanical edits and reading.

A failed check steps up one tier. Turn times are logged per model. On 8 December Fable ran about four times slower than Opus on one coding answer.

## The phases

0. Fox v0: an agent registry, FOX.md, a lean prompt and /fox. Built by Alfred's last /workshop turn, PR 28, merged 2026-12-10.
1. Fox's name alone routes to him, /workshop is retired, the baseline numbers are measured, and the restart supervisor with rollback is built.
2. Two lanes: one lock per agent, a jobs table, and a model per job.
3. Talk to Fox anywhere: his own page, a call picker, and his voice.
4. The ship path: push, a pull request, a merge card, merge on "mr", a smoke check and rollback.
5. Alfred hands builds to Fox with Mr Nair's exact words, and Fox reads the logs.
6. Fox's own memory, retrospectives and the overnight audit.
7. Fox's engineering department: parallel subagents, a research subagent, and usage per agent.
8. Lean and fast, by measurement, including Alfred's first word.

## Who built what

- Alfred's last /workshop turns built Phase 0 (commits 333fc70 and d8c1acc). Claude Code reviewed them blind and asked for two changes: the "Mr Nair" address and a code map that fits the prompt cap by construction.
- From Phase 1, Fox builds himself through /fox. Mr Nair allowed Claude Code to build directly where the Alfred and Fox route is too slow. Any such commit says so, and gets a section in docs/reports/build-history.md.
