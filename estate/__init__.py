"""alfred — a minimal, transparent, local-first Alfred.

Four pillars, one module each:
  harness  → estate/runtime + estate/gateway  (scaffolding around the raw LLM)
  loop     → estate/loop                      (observe → reason → act → repeat)
             estate/graph                     (opt-in structure around the loop — extends this pillar)
  memory   → estate/memory                    (procedural / semantic / episodic)
  ops      → estate/ops + evals/              (trace → eval → gate → release)
"""

__version__ = "0.1.9"
