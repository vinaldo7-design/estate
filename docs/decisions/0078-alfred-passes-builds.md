# 0078: Alfred passes builds, and Fox reads the logs

Date: 2026-12-10. Written by Fox, on Fable 5.2 (Phase 5 of the Fox plan).

## The task

Alfred could not hand a build to Fox, tell the owner what Fox reported, or read the job board. Fox could not see how Alfred was running. Done means:
- Alfred has three tools: `pass_to_fox`, `forward` and `builds`, and none of Fox's.
- A passed build is a typed brief that carries the owner's words byte for byte.
- Fox reads the brief back, and starts only on the owner's go.
- A job with a brief cannot be marked done until its checks pass and its report is filed.
- Alfred cannot say "merged" unless the job board says so.
- Fox reads the system's health and its logs, and nothing he reads there enters self.db.

Files: `estate/runtime/brief.py`, `estate/runtime/quotes.py`, `estate/ops/health.py`, `estate/tools/fox_desk.py` (new); `estate/runtime/jobs.py`, `estate/runtime/fox.py`, `estate/runtime/selfmem.py`, `estate/tools/__init__.py`, `estate/app.py`, `estate/ops/dashboard.py`, `estate/ops/interchange.py` (changed).

## Chosen

- **The brief is a contract with nine fields** (`estate/runtime/brief.py`): goal, his words, message ids, done-means checks (two to five), out of scope, pointers, size, confirmed by, confirmed when. It is stored as JSON in a new `contract` column on the job, beside the text Fox builds from.
- **Alfred never types the owner's words.** `pass_to_fox` takes only the five fields Alfred writes. The harness copies the owner's message of this turn, and up to five earlier ones if asked, from the turn and the chat log, with their ids. So the words survive byte for byte by construction, and a paraphrase has nowhere to go.
- **The filter strips the chat.** Any argument that is not one of the five fields is dropped. Pointers must look like a repo path, "job N" or "PR N". Each field has a length cap.
- **The callback logs and can refuse.** Every pass, accepted or refused, is one line in `<home>/logs/handoffs.jsonl`, without the words. It is refused when the allowlist does not let the caller call Fox, when the owner's message does not name Fox or Lucius, when the message is a shared text, when a field is missing or too long, or when the brief is over Fox's 1,500 tokens.
- **Read back, then go.** A passed job is created as drafted. The read-back is built from the contract by code, and the harness puts it under Alfred's reply word for word. "Fox, go" confirms the newest drafted job, records who confirmed and when, and starts it. A drafted job is never picked up on its own.
- **Done is refused until the checks pass.** Fox binds each check to a test with `bind_check`, and files a report with `file_report`. When his turn ends the harness runs each bound test itself, from a command built of constants. `jobs.move` refuses in_review for a job with a contract unless every check has passed and a report is filed. A refused job goes to needs_you with the reason, and "Fox, go" sends it back to the bench.
- **The report has fixed fields:** what changed by file, tests before, tests after, the reviewer's verdict, the pull request, what he is unsure of, follow-ups, and steps and minutes (filled in by the harness from the board).
- **`forward` quotes, it does not retell.** The harness appends the report to Alfred's reply word for word when his reply does not already hold it.
- **"Merged" needs the status.** A reply about a build that says merged, shipped or live is checked against the job board, and gets a correction line when the board disagrees.
- **Fox's view of the house** (`estate/ops/health.py`): `health` gives numbers only (latency, errors, tool failures, eval scores, gate decisions). `logs` gives the trace with its text, as the owner decided on 2026-12-10, marked as data.
- **Log text and his words stay out of self.db and out of commits** (`estate/runtime/quotes.py`). Everything `logs` shows Fox is recorded. self.db's one write gate refuses any text that repeats eight words in a row from a shown log or from a brief's words. `ship_push`, `ship_open_pr` and the Done gate each refuse when the branch's commits, or the PR's title and summary, do so. A check that cannot read its sources refuses: it does not pass.
- **A report is untrusted text to Alfred.** It may quote mail or a web page Fox read in the logs, so `forward` and `builds` taint Alfred's turn like any other read of someone else's words.
- **Alfred holds none of Fox's tools.** `build_registry` drops any tool named in `fox_desk.BUILDER_TOOLS`, and an eval pins it.

## Why

- The MAST study puts most multi-agent failures down to lost context. The cheapest guard is to make the paraphrase impossible, not to ask for care: the model never has the chance to retype his words or retell the report.
- A check a test can make is the only kind the harness can hold a job to. Putting the refusal in `jobs.move` means no caller can skip it.
- The owner widened Fox's view from numbers to the full logs. The guard therefore moved from "he cannot see it" to "it cannot leave": the three places a log line could persist (self.db, a lesson, a commit) each have a check.

## Second choice

- **Let Alfred pass `his_words` as an argument and check it against the chat log.** It lost because it lets the model choose which words to carry, and a substring match accepts a quote cut in a misleading place.
- **Have Fox draft the read-back with a model call.** It lost because a read-back that can paraphrase defeats its purpose, and it would spend the plan allowance before the go.
- **Keep the health view to numbers only,** as the plan first said. The owner decided otherwise on 2026-12-10.

## Still needs Mr Nair

- `run_command`, the sandboxed terminal behind `ALFRED_EXPERIMENTAL`, is still Alfred's. It runs in a throwaway container and cannot reach the repo, so I did not count it as a code tool. Say so if it should go.
- A build typed straight to Fox still starts at once, with no contract and no checks. Only a passed build has the read-back, the go and the Done gate. Giving the direct door the same contract needs a model call to draft the brief, and is a job of its own.
- The size field is recorded but does not yet set the steps or minutes.
