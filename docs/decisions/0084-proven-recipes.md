# 0084: Proven recipes from shipped builds

Date: 2026-12-10. Written by Fox. The owner approved the job the same day.

Frame: Fox learns one reusable recipe from each build that shipped and stayed live, and the harness offers the best-matching recipe as guidance when a similar build starts. A recipe earns or loses trust from how the builds that followed it ended. It touches `estate/runtime/recipes.py` (new), `selfmem.py`, `jobs.py`, `brief.py`, `ship.py`, `fox.py`, `audit.py`, `estate/ops/dashboard.py`, `self_view.py` and the Fox and Self-memory pages. Done means the five checks in `evals/deterministic/test_recipes.py` pass and the full suite is no redder than before.

## Chosen

- **A recipe is a row in the `skills` table of self.db.** The table gains `pitfalls`, `status`, `stale`, `reason` and `updated_at`. A row with an empty status is a self-skill from a journal file, as before. A row with a status is a recipe and sits on the ladder: trial, proven, retired. There is no second store.
- **Induction is by rule, at live only** (`recipes.settle`, called from `ship.retrospect`). A job induces when it is live, has a brief whose checks all passed, has a filed report and did not roll back. A failed, cancelled or rolled-back job induces nothing.
- **Steps come from the job's trace and report, with specifics blanked.** Each Fox tool call in the job's time window becomes one step by rule: `estate/runtime/selfmem.py` becomes `estate/runtime/<file>.py`, a test becomes `evals/deterministic/test_<name>.py`, a decision record becomes `docs/decisions/<number>-<slug>.md`. Repeats are dropped, and the list is held to 3 to 10 steps. Paths named in the report's "changed" field fill in when the trace is thin. The board proves three more steps for any job with a brief: the checks were bound, the report was filed and the pull request was opened.
- **Pitfalls are the retrospective's own rules** (`retro.candidates`): the same evidence that proposes a lesson is the recipe's pitfall.
- **The class of task is the set of areas the build changed** (the dashboard's pages, the runtime, tools and so on). The recipe's name and `when_to_use` are built from it. A new live job in the same class revises the recipe (new steps, new pitfalls, one more evidence line) instead of adding another. A job that followed an offered recipe revises that one.
- **No recipe text quotes the brief.** Every field passes self.db's write gate, which already refuses the owner's message text (decision 0078). `induce` takes an optional `summarise` callable, the seam for one summarising model call on the plan route. When its text is refused by the gate, the rule-built text is stored instead. Nothing calls a model by default in this first cut.
- **Offered once, in the first build message.** `recipes.for_job` picks at most one trial or proven recipe that is not stale, by the brief's pointers against the recipe's files and areas, then by the goal's words. It is appended to the build message under the heading "A recipe that worked before (guidance, depart from it when the code says so)". Fox's standing system prompt is not touched. His new `recipe` tool reads any recipe by name.
- **The trust ladder is counted from the job board.** `jobs` gains `recipe_id`, `followed` and `path`. `followed` is an optional field of `file_report`: yes, partly or no. Only a "yes" counts. Two followed jobs that went live with no rework promote a trial recipe to proven. Two followed jobs that failed, rolled back or needed rework retire it. The owner can confirm or retire a recipe on the Self-memory page. A retired recipe stays retired and is never offered.
- **Staleness is checked at the overnight audit.** A step that names a repo path that no longer exists flags the recipe, and a flagged recipe is not offered until the path is back or the recipe is revised.
- **The graph view reads data only.** Fox's page draws, per recipe, the steps most runs share as the spine and the rest as detours, each with the number of runs and the job numbers. The audit lists the top detours as proposals.

## Why

Only builds with real evidence of success should teach. The board already knows which those are, so the decision to induce needs no model. Blanking by rule makes the privacy rule hold by construction: a step is a tool name and a blanked path, never a sentence from a message. Counting trust from the board means the ladder cannot claim what did not happen.

## Second choice

- **A plan cache that replays steps, or switches Fox to a cheaper model on a hit.** It lost: too few builds repeat, and the repo drifts under a stored plan.
- **A model call writes every recipe.** It lost for the first cut. The rule-built text is plainer but cannot quote the owner, costs nothing, and is the same every time. The seam is there when the bank is large enough to judge what a summary adds.
- **A separate `recipes` table.** It lost because the `skills` table was built for this and had no writer.
