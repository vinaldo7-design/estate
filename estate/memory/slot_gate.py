"""Jev decides which memories earn a slot (spec 005).

Two decisions, both opt-in and both failing open:

  select  which retrieved facts enter the prompt. One Jev call scores every
          fact against the person's message, with the upstream jev-system-one experiment's
          question: "how much does leaving this one out change the answer?".
          Facts at or above ESTATE_SLOT_GATE_KEEP (0.5, measured 12 of 12 on the
          lab's cases in this shape) are kept.
  keep    which facts consolidation proposes are stored. "Would a future
          answer need this?"; at or above ESTATE_KEEP_GATE_MIN are kept.

On only with ESTATE_SLOT_GATE=jev and a TYPESAFE_API_KEY. Off, or any failure --
the network, a timeout, an answer without a score -- and every fact goes
through, exactly as before: a slow or broken judge must never cost a memory.
"""

from __future__ import annotations

import os

from estate.memory import jev

SLOT_LEVELS = [
    "Not at all. Irrelevant here.",
    "A little. Nice colour, not needed.",
    "A lot. The answer would be vaguer or need a question asked.",
    "Completely. Without this the request cannot be answered.",
]
KEEP_LEVELS = [
    "Never. Small talk, or true only for this moment.",
    "Rarely. A detail nobody is likely to ask about again.",
    "Often. A fact, preference or decision a later answer would use.",
    "Always. Getting this wrong later would be a real mistake.",
]
# Measured 2026-10-02 on this module's one-call shape: the lab's 12 memory
# cases score keep >= 0.75 and drop <= 0.34, so 0.5 is 12/12 with margin on
# both sides (a pricing example, 5/5, too). The lab's 1.8 was set for its
# one-fact-per-call shape and scores 6/12 here.
DEFAULT_SLOT_KEEP = 0.5
DEFAULT_KEEP_MIN = 1.0      # drops only what Jev rates "never"; tuned in spec 005 B2

# What the last `keep` call scored, for the dashboard's memory ledger:
# {"scores": [one per proposed fact], "minimum": the bar}. Empty when the gate
# was off or failed, so every fact went through unscored. Consolidation clears
# it before the call and reads it straight after; nothing decides from it.
KEEP_TRACE: dict = {}


def enabled() -> bool:
    return (os.environ.get("ESTATE_SLOT_GATE", "").strip().lower() == "jev"
            and bool(os.environ.get("TYPESAFE_API_KEY")))


def _threshold(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _scores(state: str, items: list[str], instructions, levels) -> list[float] | None:
    questions = {f"fact_{i}": jev.score(instructions(item), levels)
                 for i, item in enumerate(items)}
    try:
        answers = jev.ask(state, questions)
        return [float(answers[f"fact_{i}"]["score"]) for i in range(len(items))]
    except Exception:
        return None


def select(message: str, facts: list[str]) -> tuple[list[str], list[dict]]:
    """(the facts to put in the prompt, one verdict per fact). With the gate
    off or failing, every fact and no verdicts."""
    if not facts or not enabled():
        return facts, []
    scores = _scores(message, facts, lambda fact: (
        "An assistant is answering the user's current message and can only carry "
        "a few remembered facts into it. How much does leaving this one out change "
        f"the answer? Memory: {fact}"), SLOT_LEVELS)
    if scores is None:
        return facts, []
    keep = _threshold("ESTATE_SLOT_GATE_KEEP", DEFAULT_SLOT_KEEP)
    verdicts = [{"fact": f, "score": round(s, 2), "kept": s >= keep}
                for f, s in zip(facts, scores, strict=True)]
    return [v["fact"] for v in verdicts if v["kept"]], verdicts


def keep(proposed: list[dict]) -> list[dict]:
    """The facts consolidation proposed that are worth storing."""
    if not proposed or not enabled():
        return proposed
    texts = [f"{f.get('subject', '')}: {f.get('content', '')}" for f in proposed]
    scores = _scores("Facts an assistant distilled from a conversation with its user.",
                     texts, lambda fact: (
                         "How often would a later answer to this user need this fact? "
                         f"Fact: {fact}"), KEEP_LEVELS)
    if scores is None:
        return proposed
    minimum = _threshold("ESTATE_KEEP_GATE_MIN", DEFAULT_KEEP_MIN)
    KEEP_TRACE.update(scores=list(scores), minimum=minimum)
    return [f for f, s in zip(proposed, scores, strict=True) if s >= minimum]
