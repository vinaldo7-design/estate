"""Run the judge suite K times and report pass@k and pass^k per case.

    make judge-k K=3

A judge eval is a model call, so one run says little about the next. This runs
`pytest evals/judge` K times, reads each run's junit XML, and reports for every
case:

  pass@k   it passed at least once in K runs (the model CAN do it)
  pass^k   it passed in all K runs (the model DOES it, every time)

and the share of cases that meet each. A case skipped in every run (no key) is
left out; a case missing from a run counts as not passing that run.

Judge side only: it needs the active provider's key, costs K times a judge
run, and refuses to start when CI is set. Decision 0012. Standard library only.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = "evals/judge"


def outcomes(junit_xml: str) -> dict[str, bool | None]:
    """{case id: True passed, False failed or errored, None skipped}."""
    found: dict[str, bool | None] = {}
    for case in ET.fromstring(junit_xml).iter("testcase"):
        key = f"{case.get('classname', '')}::{case.get('name', '')}"
        if case.find("skipped") is not None:
            found[key] = None
        else:
            found[key] = case.find("failure") is None and case.find("error") is None
    return found


def score(runs: list[dict[str, bool | None]]) -> dict:
    """pass@k and pass^k per case and overall, from K runs' outcomes."""
    k = len(runs)
    names = sorted({name for run in runs for name, ok in run.items() if ok is not None})
    cases = {}
    for name in names:
        passes = sum(1 for run in runs if run.get(name) is True)
        cases[name] = {"passes": passes, "runs": k, "pass_at_k": passes > 0, "pass_hat_k": passes == k}
    n = len(cases) or 1
    return {"k": k, "cases": cases,
            "pass_at_k": sum(c["pass_at_k"] for c in cases.values()) / n,
            "pass_hat_k": sum(c["pass_hat_k"] for c in cases.values()) / n}


def render(report: dict) -> str:
    k = report["k"]
    lines = [f"judge-k: {len(report['cases'])} cases, {k} runs each",
             f"  pass@{k}: {report['pass_at_k']:.0%} of cases passed at least once",
             f"  pass^{k}: {report['pass_hat_k']:.0%} of cases passed every time", ""]
    width = max((len(name) for name in report["cases"]), default=0)
    for name, case in report["cases"].items():
        mark = "steady" if case["pass_hat_k"] else "sometimes" if case["pass_at_k"] else "never"
        lines.append(f"  {name:<{width}}  {case['passes']} of {case['runs']}  {mark}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if os.environ.get("CI"):
        print("judge-k: the judge evals call a model and are never in CI; not running.")
        return 2
    raw = argv[1] if len(argv) > 1 else "3"
    if not raw.isdigit() or int(raw) < 1:
        print(f"judge-k: K must be a whole number of 1 or more, not {raw!r}.")
        return 2
    k, runs = int(raw), []
    with tempfile.TemporaryDirectory(prefix="judge-k-") as tmp:
        for i in range(k):
            xml = Path(tmp) / f"run{i}.xml"
            print(f"judge-k: run {i + 1} of {k}", flush=True)
            subprocess.run([sys.executable, "-m", "pytest", "-q", SUITE, f"--junitxml={xml}"],
                           cwd=ROOT, check=False)
            runs.append(outcomes(xml.read_text(encoding="utf-8")) if xml.is_file() else {})
    print(render(score(runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
