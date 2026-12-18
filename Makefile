# estate — one command per pillar.
#
# Make is not a framework — it's a 45-year-old command shortcut tool that
# ships with every Mac/Linux. Each target below is just the shell command
# you'd otherwise type. `make run` = "run the python below", nothing more.
#
# PY picks the project venv automatically so you never need to remember
# `source .venv/bin/activate` — both work, this is just fewer steps.
#
# A git worktree (Fox's workshop copies, the pool's slices) has no .venv of
# its own, so it borrows the main checkout's, found through git's common dir.
# `python -m` puts the worktree first on sys.path, so its own code is tested.
# The last resort is python3: macOS ships no bare `python`.
MAIN_VENV := $(abspath $(shell git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)/../.venv/bin/python)
PY := $(if $(wildcard .venv/bin/python),.venv/bin/python,$(if $(wildcard $(MAIN_VENV)),$(MAIN_VENV),python3))

# The home is chosen the same way as for `estate` itself (estate/config.py,
# resolve_home): ESTATE_HOME if set, otherwise ~/.estate. So `make dashboard` and
# `estate dashboard` show the same memory. Tests never touch it: evals/conftest.py
# gives every test a throwaway home.

.PHONY: run voice discord whatsapp brief gather dashboard trace eval
.PHONY: eval-capability recall consolidate-preview eval-changed workshop-stats
.PHONY: curate propose checks eval-judge judge-k judge-calibration gate
.PHONY: route-replay canary shootout shootout-coding lint e2e

run:            ## chat with Alfred in the terminal
	$(PY) -m estate

voice:          ## talk to it — push-to-talk, or always-on with ALFRED_WAKE_WORD
	$(PY) -m estate voice

discord:        ## Discord → laptop (needs DISCORD_BOT_TOKEN in .env)
	$(PY) -m estate discord
whatsapp:       ## WhatsApp → laptop (needs WHATSAPP_TOKEN in .env, public URL)
	$(PY) -m estate whatsapp

brief:          ## morning briefing from calendar + mail + memory (as a LOOP)
	$(PY) -m estate brief

gather:         ## same job as a GRAPH: 4 sources in parallel, then one digest
	$(PY) -m estate gather

# The server holds dashboard.py in memory: static JS/CSS reload on refresh, but
# Python routes do NOT. After pulling a change that touches dashboard.py (or any
# imported module), stop this and re-run it, or the UI shows stale backend data.
dashboard:      ## everything on one page — http://localhost:7777 (restart after a backend pull)
	$(PY) -m estate.ops.dashboard

trace:          ## deep trace waterfalls (Phoenix) at http://localhost:6006
	$(PY) -m phoenix.server.main serve

eval:           ## deterministic evals (0/1, no judge involved)
	$(PY) -m pytest -q evals/deterministic

e2e:            ## the dashboard in headless Chromium: views, chat, approvals, phone; no key, no network (decision 0023)
	$(PY) -m pytest -q -rs evals/e2e

eval-capability: ## capability tests, expected to fail today: prints a pass rate (decision 0012)
	-$(PY) -m pytest -q --capability evals/deterministic

recall:         ## memory recall@5 on the labelled fact set and the LongMemEval-style scores (decision 0020)
	$(PY) -m pytest -q -s evals/deterministic/test_memory_recall.py evals/deterministic/test_memory_lme.py

consolidate-preview: ## what the next consolidation would add, change and hold for you, written nowhere (one model call, decision 0021)
	$(PY) -m estate.memory.consolidation

eval-changed:   ## only the deterministic evals this branch's changes touch; run `make eval` before committing
	$(PY) scripts/eval_changed.py

workshop-stats: ## steps, minutes and eval runs of each /workshop turn, from the trace
	$(PY) -m estate.ops.workshop_stats

curate:         ## fade old candidate lessons, fold duplicates, list promotion proposals
	$(PY) -m estate.runtime.curator

propose:        ## write docs/journal/proposals.md: up to five next workshop tasks, ranked, with evidence; starts nothing (decision 0014)
	$(PY) -m estate.runtime.proposals

checks:         ## run every scheduled check once and print what it found (decision 0008)
	$(PY) -m estate checks

eval-judge:     ## LLM-as-judge evals (scored %, needs an API key)
	$(PY) -m pytest -q evals/judge

K ?= 3
judge-k:        ## run each judge case K times: pass@k and pass^k (needs a key, never in CI): make judge-k K=3
	$(PY) scripts/judge_k.py $(K)

judge-calibration: ## judge-human agreement (Cohen's kappa) on 30 labelled turns; 30 model calls, needs a key
	$(PY) scripts/judge_calibration.py

gate:           ## the release gate: deterministic must pass, judge must clear threshold
	$(PY) -m estate.ops.release_gate

route-replay:   ## list the last N routed turns (N=20) with what the other model choice was; calls no model (decision 0016)
	$(PY) -m estate.ops.route_replay $(or $(N),20)

canary:         ## replay the golden fixtures against the current prompt and tools, writes stubbed; list changed calls (decision 0014)
	$(PY) -m estate.ops.canary

shootout:       ## same tasks, different brains: make shootout RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"
	$(PY) scripts/shootout.py $(RUNS)

shootout-coding: ## coding round via pi, scored by tests: make shootout-coding RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"
	$(PY) scripts/shootout.py $(RUNS) --coding

lint:
	$(PY) -m ruff check estate evals scripts
