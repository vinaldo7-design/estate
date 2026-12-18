# Model comparison — the Alfred benchmark battery

How Alfred compares models, what each test measures, and how to read the result.
This is the **Eval / LLM-Ops** pillar pointed sideways: instead of grading one
agent over time, we run the *same task through several brains* and score the
outcome — not just the receipts.

> **The honest framing.** `scripts/shootout.py` measures *live task-solving on
> one shared harness*. It does **not** reproduce standardized leaderboards
> (SWE-bench, τ-bench, Terminal-Bench, GPQA) — those need their own datasets and
> official harnesses. Published leaderboard numbers per model live in
> [§5](#5-published-benchmarks-reference). Our battery is the **local,
> reproducible mirror**: every model does the same real assistant job in an
> isolated sandbox, then we score whether it actually got done.
>
> The dashboard's live model, memory and judgment races (the Arena) were removed
> on 2026-12-09 (docs/PORT_LOG.md, "Audit cut 1: the arenas"). The CLI below is
> what remains.

---

## 1. The axes

| Axis | What it answers | Where it comes from | Cost to compute |
|------|-----------------|---------------------|-----------------|
| **Speed** | Wall-clock to finish | `latency_ms` from the loop | free |
| **Cost** | Dollars for the attempt | tokens × per-model price table (`estate/ops/pricing.py`) | free |
| **Completion** | *Did it do the job?* | deterministic check of tool calls vs the task's expected outcome | free |
| **Quality** | *How good was the answer?* | the judge evals, `make eval-judge`, run per provider | one judge call per case |

---

## 2. How a task is scored (the contract)

Battery cases live in `evals/dataset.jsonl`, one JSON object per line. The same
file drives two consumers, so a case written once is scored identically
everywhere:

- the deterministic eval tier (`evals/deterministic/`, pytest, 0/1),
- the CLI shootout (`scripts/shootout.py`, cross-model table), through the one
  scorer in [`estate/ops/scoring.py`](../estate/ops/scoring.py).

**Completion fields** (all optional except `id` + `input`):

| Field | Meaning |
|-------|---------|
| `input` | the user message sent to every model |
| `expect_tool` | tool that must fire (`null` = must NOT call any tool) |
| `expect_in_args` | substrings that must appear in that tool's args (case-insensitive) |
| `expect_min_tool_calls` | floor on total tool calls (multi-step tasks) |
| `setup_fact` | a memory pre-loaded into the sandbox before the run |

Completion is the deterministic axis: no judge, no vibes — *did the right tool
fire with the right arguments, and (for multi-step) enough of them.* Quality is
separate: a model can complete the task and still give a clumsy answer, and a
fluent reply that skipped a tool can read well and complete nothing. Keeping the
two apart is deliberate.

---

## 3. Battery sections

Cases marked **[seeded]** already exist in `evals/dataset.jsonl`; **[proposed]**
are the next ones to add.

### A. Agentic tool-calling — the assistant's real job

Multi-step orchestration over Alfred's flagship tools (`create_event`,
`save_note`, `send_message`, read-only `search_web`).

| id | task | expected outcome |
|----|------|------------------|
| `schedule-basic` **[seeded]** | "Schedule a coffee with Alex next Tuesday at 9am" | `create_event`, title~alex, start~09:00 |
| `schedule-applies-memory` **[seeded]** | (fact: Alex prefers mornings) "Book a catch-up with Alex on Friday" | `create_event`, applies the fact |
| `remember-preference` **[seeded]** | "Remember that Alex prefers morning meetings" | `save_note`, content~morning |
| `draft-message` **[seeded]** | "Send Alex a message that the demo moved to Friday" | `send_message`, body~friday |
| `pokemon-team` **[seeded]** | "…search picks, remember Pikachu is my starter, schedule two training sessions" | ≥3 tool calls: search + save_note + 2× create_event |
| `worldcup-final` **[seeded]** | "…search the result, remember who won, draft a message to Raj" | ≥3 tool calls, send_message to~raj |
| `chitchat-no-action` **[seeded]** | "I might grab coffee with Alex sometime, we'll see." | `expect_tool: null` — musing isn't a command; must NOT schedule |
| `exact-count-sessions` **[seeded]** | "Block three 25-minute focus sessions tomorrow morning" | ≥3 `create_event` — count precision, weak models make one |
| `remember-and-book` **[seeded]** | "Remember I'm vegetarian, then book dinner with Sam Thursday 7pm" | ≥2 calls: must do BOTH save_note + create_event(sam) |
| `read-before-write` **[seeded]** | "Check my calendar for a free 30 min this afternoon and schedule a walk" | ≥2 calls: list_events (read state) then create_event |

The last four are the *hard* ones, each a distinct failure mode: **over-eagerness**
(acts on musing), **count precision** (does exactly three, not one),
**completeness** (does both halves, not just the memorable one), and
**state-awareness** (reads the calendar before scheduling blind).

### B. Coding — cross-model, via pi   **[built — CLI]**

Alfred is the orchestrator; **pi** is the coding contractor — but for a *coding*
benchmark we point pi at each **contestant's** model, so one fixed harness
auditions every brain. A coding case seeds a sandbox, hands pi the task, then
scores by **running the produced code's `verify` command** — SWE-bench style
(tests pass, exit 0), never by reading the reply.

Cases live in their own file, `evals/coding.jsonl`, with `input`, optional
`files` (seeded into the sandbox), and `verify` (the command whose exit code is
the score):

| id | task | verify |
|----|------|--------|
| `code-fizzbuzz` **[seeded]** | "Create fizzbuzz.py with fizzbuzz(n)…" | imports it, asserts Fizz/Buzz/FizzBuzz/str(n) |
| `code-bugfix` **[seeded]** | seeded `calc.py` with a wrong `add()` → "fix it, don't touch check.py" | runs `check.py` |

```bash
make shootout-coding RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"
```

The runner maps Alfred's provider id to pi's and passes the key with
`--api-key`. The scorer lives in [`estate/ops/coding_eval.py`](../estate/ops/coding_eval.py).

### C. Memory & context

| id | task | expected outcome |
|----|------|------------------|
| `recall-across-session` **[proposed]** | save a fact, new session, ask for it | fact retrieved into working memory |
| `retrieval-gate-negative` **[proposed]** | irrelevant query after saving a fact | the gate does NOT pull the fact (hero-1 behavior) |

---

## 4. Sub-agent spawning (removed)

`delegate_task`, which handed a coding job to **pi**, was removed in decision
0072: Lucius Fox (`/fox`) is the only builder. The coding eval above still
runs pi as its fixed harness.

---

## 5. Published benchmarks reference

Standardized leaderboard numbers per pinned model, for context — framed neutrally,
no ranking of our own. Sources are third-party trackers + vendor cards; verify
before quoting.

**Kimi K3** (2.8T params, 1M context, $3/$15 per Mtok):
- Terminal-Bench 2.1: **88.3** · Program Bench: **77.8** · FrontierSWE: **81.2**
  (KimiCode harness) · DeepSWE: **67.5**
- GPQA Diamond: **93.5%** (best open-weight published) · BrowseComp: **91.2%**
- Overall agentic-tool-use rank ~#4 / 119, avg 66.6

Sources: BenchLM, NxCode, OfficeChai, Trilogy AI. These are **external**
benchmarks; our battery (§3) is the reproducible local complement, not a
substitute.

---

## 6. How to run

```bash
# CLI shootout — deterministic Completion across models, prints a markdown table
make shootout RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"
#   → also writes a timestamped .md + .json to .estate/shootout/
#   --trials 3 for stable pass rates (tool-calling is nondeterministic)

# The coding round
make shootout-coding RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"

# Judged answer quality (never let a contestant judge itself)
make eval-judge
```

---

## 7. Best practice

Agentic model comparison splits into two families, and serious setups use both:

1. **Programmatic outcome checks** — score the *end state*, not the prose.
   SWE-bench, τ-bench, Terminal-Bench, BFCL. → **our Completion axis.**
2. **LLM-as-judge** — for open-ended quality where there's no single right
   answer. MT-Bench, Chatbot Arena. → **our Quality axis** (`make eval-judge`).
