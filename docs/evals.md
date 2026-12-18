# Evals and tracing

The LLM-Ops pillar: two kinds of eval, a release gate that needs both, and a
trace of every turn.

## Two kinds of eval, never mixed

*"Did it create the right calendar event?"* is a unit test: 0 or 1, and no
model judges it. *"Was the reply helpful?"* is a judged score with a threshold.
Conflating the two is the most common eval mistake, so here they are separate
suites you can diff.

```bash
make eval          # deterministic: "did the right tool fire?" — 0 or 1, no model judges it
make eval-changed  # only the tests your uncommitted change touches; make eval before committing
make eval-judge    # LLM-as-judge: "was the reply helpful?" — a scored %, needs a key
make gate          # the release gate: deterministic must pass 100%, no case may flip, judge must clear threshold
make canary        # replay the golden fixtures against the current prompt and tools, writes stubbed
```

Decision 0014: `make gate` reads every case from pytest's junit XML and closes
on any case that passed at the last open gate and fails now, even when the
total is the same. It prints passed, failed, median latency, tokens and cost
per turn before and after, and appends a release record (config hash, counts,
commit, rollback command) to `~/.estate/releases.jsonl`, listed on the Evals
page under "Release record".

Deterministic tests are plain pytest in
[`evals/deterministic/`](../evals/deterministic); judged ones use DeepEval in
[`evals/judge/`](../evals/judge). CI runs the deterministic tier on every PR.
The judge tier needs an API key, so `make gate` runs it locally.

**Where the results show:** the terminal, and the dashboard's **Evals** page,
under Observability in the sidebar: below "Your turns" (the turn checks), how many deterministic tests and judge
suites exist, what the last `make gate` run passed and failed per suite, the
release-gate verdict, and an eval-history table with one row
per `make gate`.

**The scoreboard:** every whole `make eval` run also adds one row to
`~/.estate/self/self.db`: the time, the commit and branch, whether the tree had
uncommitted changes, how many tests passed, failed and skipped, the failing
test ids and the duration. pytest prints "scoreboard: recorded as run 12" when
it has. A narrower run, such as one file or `-k`, is not recorded.
[`evals/scoreboard.py`](../evals/scoreboard.py) decides which runs count.

**Regression and capability suites (decision 0012).** A test marked
`@pytest.mark.capability` is one Alfred is expected to fail today.
`evals/conftest.py` leaves it out of every plain run, so `make eval`, CI and
`make eval-changed` are the regression suite, which must stay at 100 percent.
`make eval-capability` runs only the capability tests, ends with a line such as
"capability: 0 of 1 passed (0%)", and records its own scoreboard row with
`suite` set to `capability` and the passing test ids. The trend, the reflector
and the red-scoreboard nudge read the regression rows only; the nudge also
skips runs over uncommitted edits (`dirty`). A capability test
that passed in each of the last 5 capability runs is listed on the Alfred page
as ready to graduate: take the marker off and it joins the regression suite.

**Flaky tests.** Each scoreboard row also keeps a 12-character hash of every
failing test's file, and of the files that failed in the run before. A test
that failed in one run and was not failing in the next run of the same suite,
with its file's hash unchanged, is listed under "Flaky tests" on the Alfred
page with how many times that happened in the last 200 runs. Only the test
file is hashed, so a test that went green because the code under it was fixed
is listed too; check the commits between the two runs before calling it flaky.

`pytest -m capability` also runs only the capability tests (any `-m` chooses
for itself), and `make eval-changed` counts a pick of only capability tests,
which the regression suite leaves out, as green.

## Golden trajectories

`estate golden save <turn_id>` ([`estate/ops/golden.py`](../estate/ops/golden.py))
keeps one traced turn's tool calls as a fixture in
[`evals/deterministic/golden/`](../evals/deterministic/golden): the message,
each call's tool, arguments and outcome (ran, queued by the approval queue, or
refused by a guard), and the reply's shape (a report or not, waiting for an
approval or not). `test_golden_trajectories.py` replays every fixture with a
scripted model that asks for the recorded calls and checks the harness makes
the same calls in the same order with the same outcomes. It grades the
harness, not a model. A fixture is committed, so a turn holding an email
address, a phone number, a home path, the owner's names or a fact from
personal memory is refused, and so is a turn that called a tool a replay would
really run outside the test's home (the web, a shell, a Mac app): a fixture
may call only `list_events`, `create_event`, `save_note`, `send_message` and
`manage_memory`. The trace trims long arguments, so read a saved file before
committing it. The
shipped fixture is synthetic: a calendar read, then one write five times, so
the queue holds four and the loop guard refuses the fifth.

## pass@k and pass^k for the judge evals

A judge eval is a model call, and one green run says little about the next.
`make judge-k K=3` ([`scripts/judge_k.py`](../scripts/judge_k.py)) runs
`pytest evals/judge` K times and reports, per case, how many of the K runs
passed, and overall pass@k (cases that passed at least once: the model can do
it) and pass^k (cases that passed every time: it does it reliably). It costs K
judge runs (each includes the 30 calibration calls below), needs the active provider's key, and refuses to start when `CI` is
set. `evals/deterministic/test_judge_k.py` checks only its arithmetic.

## Judge calibration

A judge is only worth its scores if it agrees with a person.
[`evals/judge/calibration/cases.jsonl`](../evals/judge/calibration/cases.jsonl)
holds 30 synthetic turns (a message, its tool outputs, a reply), 16 labelled
`pass` and 14 `fail` by hand: a reply that answers and stays grounded in the
tool outputs passes; one that invents a figure, claims a send that was only a
draft, or ignores a failed tool fails. `make judge-calibration` sends each to
the "Judge this turn" judge (same prompt, same 0.7 bar) and reports Cohen's
kappa between judge and human, with each disagreement.
`evals/judge/test_judge_calibration.py` does the same in `make eval-judge` and
warns when kappa is below 0.6. The cases hold no personal data, and a
deterministic test checks that and the kappa arithmetic.

## Turn checks: evals for your own turns

The suites above grade the Alfred code. Five turn checks grade the turns
you run, from the trace each turn already wrote (spec 015,
[`estate/ops/turn_evals.py`](../estate/ops/turn_evals.py)). Each one answers pass,
fail or n/a with a one-line note:

| Check | Passes when |
|---|---|
| `spend_claim` | every dollar figure, "free" or "no cost" the reply states for this turn matches the trace's dollars, or the named provider's own calls ("LeadsForge's free preview ($0.00)"); "four Aviato calls at $0.01 each" states $0.04 |
| `one_report` | a research turn saved exactly one report. The model's own `memory_remember` of a report counts as a save. A question answered from memory alone (no other tool ran, no save asked) is n/a, and so is a turn whose message asks for no report ("Just answer, no report", "don't save"); saving one anyway fails |
| `grounded_numbers` | 90% of the reply's money amounts, percentages, dates and numbers of two or more digits appear in a tool output, a memory or your message ($1.58M and 1575000, 275K and 274,812 match). The turn's own date is not counted. A JSON answer kept as text inside another is read decoded. |
| `errors_handled` | every failed tool call was retried, or the reply names it ("YouTube" for a `tikhub.youtube.*` call) or says it failed or did not run |
| `under_budget` | the turn cost at most `ESTATE_TURN_BUDGET_USD` (default $1.00) |

The dashboard runs the checks each time it reads your traces, so an old turn
is graded the first time the page opens and a fixed check re-grades every
turn. Nothing is written for a code check. A turn's row on Observability →
Turns carries one chip, "5 of 5 checks" or the first failure ("spend claim:
fail"), and its waterfall shows every check with its note. Evals → Your
turns counts passed, failed and n/a per check for today, 7 days or all, with
the newest failing turn. In a terminal, `estate evals turns --window 7d` prints
the same table and every failing turn. A check grades a finished turn: it
never stops or rewrites a reply, and a failed check is not shown in the chat.
A check fails only when a reader of the trace would agree; when the trace
cannot settle it, the check says n/a and its note says why.

One more check runs only when you ask. "Judge this turn" in a turn's
waterfall sends that stored turn's message, reply and tool outputs to the
small model of the provider you use now and
asks whether the reply answers the question and stays grounded in the tool
outputs. The button shows the estimated cost first ("about $0.002 with
claude-haiku-4-5"). The answer is written once to the trace as a `score`
event (`answer_grounded`, 0 to 1, passing at 0.7) with the model that judged
and what the call cost, and the chip reads "judge · answer grounded 0.3".
With your own key it is charged to that key. The route (`POST /api/turn-evals/judge`) reads the turn
from your own traces, makes one call of at most 300 output tokens, and
refuses a second judge of the same turn within 60 seconds. The judge is often
the same model family as the agent, which favours its own answers, so the
note names the model. `evals/judge/test_turn_judge.py` checks the judge
itself in `make gate`.

## Outcome graders

A tool can answer "Booked" and write nothing, so a tool eval should check what
the turn left behind, not only what it said. `evals/helpers.py` has three
readers of a home's end state: `calendar_rows(home)` (the local calendar in
`state.db`), `facts(home)` (personal memory) and `approval_rows(home)` (the
approval queue). `test_tool_trigger.py`, `test_approvals.py`,
`test_save_note_sends.py` and `test_golden_trajectories.py` assert on them.

## Catching bugs

When you catch a bug by using the thing live, you fix it AND add a
deterministic case so it can never come back. A real example from this repo:
the agent didn't know the current *time* and asked for it before scheduling
"in 30 minutes". The fix is in [`session.py`](../estate/runtime/session.py), and
[`test_working_memory.py`](../evals/deterministic/test_working_memory.py) locks
it in. Run `make gate` → green → the eval history records the run.

## Spend is permanent

Every LLM call's tokens are appended to `~/.estate/usage.jsonl`, an append-only
ledger that a demo reset never wipes. The **Spend** tab of the
**Observability** page shows the all-time cost and tokens, broken down per
model and per day. Tokens × list price is the estimate.

## Tracing is always on

Every turn appends readable lines to `~/.estate/traces/<date>.jsonl` with zero
setup. A trace is the record of one turn: its steps in order, each with its
input, output, time and cost. The **Turns** tab of the **Observability** page
lists the turns and opens each one into a waterfall of its steps, and the
**Tools** tab counts every tool call by where it went (local and MCP
tools). Each step carries a
span kind: `llm`, `tool`, `retrieval`, `memory_write` or `gate`. The OTel
export below uses the OpenTelemetry GenAI attribute names
(`gen_ai.operation.name`, `gen_ai.usage.input_tokens`, `gen_ai.tool.name`, …),
mapped in one table, `GENAI` in `estate/ops/observability.py`.

For span-waterfall views in Phoenix:

```bash
pip install -e '.[tracing]'
make trace                                            # Phoenix at localhost:6006
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317 make run
```

Langfuse cloud speaks the same OTel toggle.
