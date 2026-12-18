# Making Gordon a good inspector: research and picks

Date: 2026-12-18. Asked by the owner: is Gordon still an untrained classifier,
what makes the best code inspector, will Gordon-to-Fox feedback turn into
agents loosely prompting each other, and are skill files the right way to give
each agent its procedures.

## 1. Is Gordon still an untrained classifier?

Partly fixed, partly not. What the code and his records show on 18 Dec:

- **Fixed since 14 Dec (decision 0247):** he no longer judges on the diff
  alone. He runs the whole suite himself at the PR head and at the trunk, reads
  GitHub CI, and a second look must confirm every judge failure before it goes
  back to Fox.
- **Still a zero-shot classifier:** the judging is one model call per PR with
  a fixed four-sentence rubric, answering pass, fail or cannot_tell per Done
  means line. He reads only the diff, never the files around it. He has no
  memory of outcomes: the learning-loop job (Fox job 58) failed and was never
  rebuilt, so the owner's overrides teach him nothing.
- **The real cause of "I can't tell why he blocked it":** his cards were not
  reading his decision. The gate decides after the second look and after
  sorting problems from notes, but the card's word ("Blocked", "Concerns")
  and its reasons were read from the raw first-pass rows. On 18 Dec PR 223
  had passed his gate and its card still said "Blocked: line 2 failed".
  Permission changes, which the gate treats as a note, showed as "Failed".
- **His numbers, jobs 72 to 94:** 53 verdicts: 17 passed first time, 26 sent
  back, 10 stuck. Of 95 problems, 48 were the model's line judgements, 38 a
  test failing on the PR, 9 a test removed. Since 14 Dec his stored first-pass
  verdicts were 5 pass, 62 fail, 15 cannot tell.
- **His persona told him not to help:** GORDON.md said "Do not suggest the
  fix", so Fox received a fault with no target.

## 2. What makes a strong code inspector

| Practice | Evidence | Pick |
|---|---|---|
| Precision over recall when the reviewer can block | Blocking reviewers need high precision; advisory ones can favour recall ([Augment](https://www.augmentcode.com/guides/ai-code-review-accuracy)). Benchmarked tools sit near 20 to 65 percent precision ([Augment benchmark](https://www.augmentcode.com/blog/we-benchmarked-7-ai-code-review-tools-on-real-world-prs-here-are-the-results)). | Yes: a fail needs a file-and-line pointer, else cannot tell |
| Separate finder and verifier | A model grading its own output grades it generously; adversarial stage gates cut false positives ([Refute-or-Promote](https://arxiv.org/pdf/2604.19049), [CR-Bench](https://arxiv.org/pdf/2603.11078)) | Already built (second look); keep |
| Locked, checklist rubric with evidence anchoring | Locked rubrics with quoted evidence raise agreement with people without retraining ([Rulers](https://arxiv.org/html/2601.08654)) | Yes: the review-pr skill is the locked procedure |
| Calibrate on people's labels | A small calibration layer fit on human labels doubles agreement ([LLM-Rubric](https://arxiv.org/html/2501.00274v1)) | Next: the owner's "Approve anyway" and "Gordon was right" become labels (the learning loop) |
| Missing context causes false positives | Callers and config the reviewer never saw ([Qodo](https://www.qodo.ai/?p=22524)) | Next: let him read whole files, not only the diff |
| Deterministic checks as the fixed reference | Loops without a fixed reference drift ([Sonar](https://www.sonarsource.com/resources/library/what-happens-when-two-ai-agents-review-code/)) | Already built: tests and CI decide first |

## 3. Will Gordon-to-Fox feedback become agents prompting each other?

It can, and the failure modes are known: doom loops where a fix brings back the
last bug, vague feedback that makes the builder change random things, a
reviewer that negotiates with the builder forever, and anchoring on the other
agent's reasoning ([Google Cloud, 720 runs](https://cloud.google.com/blog/topics/developers-practitioners/designing-better-loops-how-to-build-reliable-guardrails-for-multi-agent-coding),
[Harness Engineering ch. 5](https://kshirol-dev.github.io/learnAI/HarnessEngineering/05-review-pipelines.html),
[Tallyfy](https://tallyfy.com/two-agent-reviewer-pattern/)). In that trial the
items a reviewer left unflagged failed more often than with no reviewer at all.

**Verdict: good, if the handoff is a form and not a conversation.** The design:

1. **Fixed schema both ways.** Gordon sends numbered findings, each with
   `where`, `expected` and `check`. Fox answers each id as `fixed: <commit>` or
   `disputed: <evidence>`, and nothing else. No free prose crosses.
2. **Neither agent controls the loop.** Code decides rounds: at most three, and
   no-progress ends it at once (already built).
3. **Isolation.** Gordon never sees Fox's reasoning or report, only the diff,
   the brief, the results and, on a dispute, Fox's evidence for that one id.
4. **Fixed reference.** Tests and CI decide first; the model only decides what
   they cannot.
5. **The owner gets the last word,** in one line he can read.

## 4. Are skill files the right way to give each agent procedures?

Yes, with one adjustment. Skills are the right home for procedures an agent
follows only for one job; always-on identity stays in the persona file
([survey](https://arxiv.org/pdf/2605.07358),
[levelup](https://levelup.gitconnected.com/why-skill-md-beats-stuffing-everything-into-a-prompt-dce29eef6fbe)).
The adjustment: Gordon, Fox and Donna run fixed pipelines, so code loads the
skill at the step that needs it rather than leaving it to a description match.
That keeps the format (readable, editable, versioned) without the risk of a
skill not loading. A skill on its own does not make a better inspector: the
gains come from grounding, structure and calibration, and the skill is where
that procedure is written down.

| Agent | Skill | Why it helps |
|---|---|---|
| Gordon | review-pr | the locked procedure: pointer or cannot tell, four-part findings |
| Fox | answer-review | fixed reply form, check before change, never weaken a test |
| Fox | describe-pr | the "For Mr Nair" block: what changes, how to try it, risk, undo |
| Donna | write-finding | one-line findings with date, source and how sure |
| Alfred | explain-a-card | a reason line and plain "what happens on approve" |

## 5. Picks and runners-up

| Built now | Runner-up, for later |
|---|---|
| One record of Gordon's decision; every card reads it | Retrain nothing; calibrate on overrides (learning loop) |
| Structured findings with ids, both registers | A separate manager agent deciding fix or stop (code already does it) |
| Locked review procedure as a skill | Multi-judge panel (cost triples per PR) |
| Builds shown only on Fox's page | Gordon reading whole files with tools |
| Plain cards for Fox, Gordon, Alfred, Donna | Confidence threshold on notes, once there are labels |
