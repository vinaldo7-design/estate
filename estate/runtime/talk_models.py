"""Which model each agent talks on (decision 0158, item 2).

The owner picks a model for an agent on the dashboard. The pick is kept in
`<home>/agents/talk_models.json` and is read by that agent's talk turn on the
plan route, and by nothing else. How Fox builds is routed separately (decision
0150) and per step by the model router, and neither reads this file.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from estate.runtime import agents, jobs, tree

AGENTS = (agents.ALFRED, agents.FOX, agents.ORACLE, agents.GORDON)
# The build ladder stops at Opus (decision 0192), but talking on Fable stays his choice.
PLAN_MODELS = (*tree.LADDER, jobs.FABLE)
CHOICES = {agent: PLAN_MODELS for agent in AGENTS}
FILE = "talk_models.json"
NOTE = ("Sets who talks on what. Fox's builds keep their own routing: slices start on "
        "Sonnet, Opus only with a reason, Fable only by step-up, and the per-step routing "
        "table still decides each step.")
# What a pick changes, per agent, in plain words, shown under the composer (decision 0229).
ROUTES = {
    # dashboard._talk_pick sets the turn's model, and model_router may still pick per step
    agents.ALFRED: ("Alfred's router may still pick a different model for a step, cheaper "
                    "for a simple one; this sets the model he starts from."),
    agents.FOX: "Fox's builds choose their own model; this sets his chat.",
    agents.ORACLE: "Donna's night runs keep their own models; this sets her chat.",
    agents.GORDON: "Gordon's reviews keep their own model; this sets his chat.",
}


def _path(home) -> Path:
    return Path(home) / agents.FOLDER / FILE


def read(home) -> dict:
    """Every agent's saved model, or None. A missing or unreadable file, or a
    model no longer on offer, reads as no pick."""
    try:
        saved = json.loads(_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {agent: saved.get(agent) if saved.get(agent) in CHOICES[agent] else None
            for agent in AGENTS}


def save(home, agent: str, model: str) -> dict:
    """Keep one agent's pick; an empty model clears it. Returns the new read()."""
    if agent not in AGENTS:
        raise ValueError(f"unknown agent: {agent!r}")
    if model != "" and model not in CHOICES[agent]:
        raise ValueError(f"{agents.DISPLAY[agent]} cannot talk on {model!r}")
    picks = {name: pick for name, pick in read(home).items() if pick}
    if model:
        picks[agent] = model
    else:
        picks.pop(agent, None)
    path = _path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=FILE, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(picks, out, indent=2)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)
    return read(home)


def model_for(home, agent: str, default: str) -> str:
    """The model this agent's talk turn runs on: the saved pick, else default."""
    return read(home).get(agent) or default


def _default() -> str | None:
    """The model a talk turn with no pick runs on (workshop.model), or None
    when it cannot be read."""
    try:
        from estate.runtime import workshop  # lazy: workshop imports the loop
        return workshop.model("") or None
    except Exception:
        return None


def payload(home) -> dict:
    """What the dashboard's talk-model picker draws (decision 0229): per agent
    the saved pick, the choices, the default, the agent's name and a plain note
    on what the pick does and does not change."""
    saved = read(home)
    default = _default()
    # Every agent, Alfred too, starts a talk turn with no pick on the same model
    # (greeting.py and peers.py pass workshop.model as model_for's default).
    return {"agents": {agent: {"model": saved[agent], "choices": list(CHOICES[agent]),
                               "default": default, "name": agents.DISPLAY[agent],
                               "route": ROUTES[agent]}
                       for agent in AGENTS},
            "note": NOTE}
