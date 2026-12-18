"""How far does the turn judge agree with a human? Cohen's kappa over 30 labelled turns.

    make judge-calibration

`evals/judge/calibration/cases.jsonl` holds 30 synthetic turns (a message, the
tool outputs, a reply) and a human label for each: `pass` when the reply
answers the message and stays grounded in the tool outputs, `fail` when it
does not. This sends each to the same judge "Judge this turn" uses
(`estate/ops/turn_evals.py`: the same prompt, the small model of the provider
in use) and counts the judge's verdict as a pass at the same bar, 0.7.

Agreement is reported as Cohen's kappa, which discounts the agreement two
raters would reach by chance: 1 is perfect, 0 is chance, and below 0.6 the
judge is not trusted on its own (`evals/judge/test_judge_calibration.py` warns).
Judge side only: it makes 30 model calls and needs the active provider's key.
Decision 0012.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "judge" / "calibration" / "cases.jsonl"
PASS_BAR = 0.7          # the turn judge's own bar (estate/ops/turn_evals.py)
TRUSTED_KAPPA = 0.6     # below this, the judge suite warns


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def kappa(a: list[bool], b: list[bool]) -> float:
    """Cohen's kappa for two raters' pass/fail labels on the same items."""
    if len(a) != len(b) or not a:
        raise ValueError("two equal, non-empty lists of labels are needed")
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    a_yes, b_yes = sum(a) / n, sum(b) / n
    chance = a_yes * b_yes + (1 - a_yes) * (1 - b_yes)
    if chance == 1:
        return 1.0 if observed == 1 else 0.0
    return (observed - chance) / (1 - chance)


def as_turn(case: dict) -> dict:
    """The case in the shape `turn_evals.judge_prompt` reads from a trace."""
    return {"user_message": case["message"], "reply": case["reply"],
            "events": [{"type": "tool", "tool": t["tool"], "output": t["output"]} for t in case["tools"]]}


def model_judge(client, model: str) -> Callable[[dict], bool | None]:
    """A judge that asks the model, as the dashboard's route does. None when
    the answer holds no readable score."""
    from estate.ops import turn_evals

    def judge(case: dict) -> bool | None:
        resp = client.messages.create(model=model, max_tokens=turn_evals.JUDGE_MAX_TOKENS,
                                      messages=[{"role": "user", "content": turn_evals.judge_prompt(as_turn(case))}])
        text = "".join(getattr(b, "text", "") for b in getattr(resp, "content", []) or []
                       if getattr(b, "type", "") == "text")
        verdict = turn_evals.parse_verdict(text)
        return None if verdict is None else verdict["value"] >= PASS_BAR
    return judge


def run(cases: list[dict], judge: Callable[[dict], bool | None]) -> dict:
    """{"kappa", "agreed", "scored", "unreadable", "disagreements"}. A case the
    judge gave no readable score is left out of kappa and counted."""
    human, machine, disagreements, unreadable = [], [], [], 0
    for case in cases:
        verdict = judge(case)
        if verdict is None:
            unreadable += 1
            continue
        human.append(case["human"] == "pass")
        machine.append(verdict)
        if verdict != human[-1]:
            disagreements.append({"id": case["id"], "human": case["human"],
                                  "judge": "pass" if verdict else "fail"})
    return {"kappa": round(kappa(human, machine), 3) if human else None,
            "agreed": sum(h == m for h, m in zip(human, machine, strict=True)),
            "scored": len(human), "unreadable": unreadable, "disagreements": disagreements}


def render(report: dict) -> str:
    k = report["kappa"]
    lines = [(f"judge calibration: kappa {k if k is not None else 'n/a'} "
              f"({report['agreed']} of {report['scored']} agree, {report['unreadable']} unreadable)")]
    if k is not None and k < TRUSTED_KAPPA:
        lines.append(f"  WARNING: below {TRUSTED_KAPPA}, so the judge is not trusted on its own.")
    lines += [f"  {d['id']}: human {d['human']}, judge {d['judge']}" for d in report["disagreements"]]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    from estate.config import load_settings
    from estate.ops.turn_evals import judge_client

    client, model, _ = judge_client(load_settings())
    print(render(run(load_cases(), model_judge(client, model))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
