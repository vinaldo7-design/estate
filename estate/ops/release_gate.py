"""Release gate — the diamond before "Release" on the whiteboard.

Changed the prompt? Swapped the model? Tuned retrieval top-k? Run the gate:

    python -m estate.ops.release_gate     (or: make gate)

Deterministic evals must pass 100% — they are unit tests; one failure blocks.
Judge evals run when a key is present and report scores. Exit code 0 = ship.

Decision 0014 adds a baseline. Every case's result is read from pytest's junit
XML, and a case that passed at the last OPEN gate and fails now closes the
gate, even when the total is the same: one fixed test does not pay for one
broken one. A closed gate keeps the old baseline, so running the gate again on
a broken tree still names the case. Each run writes:

    <home>/eval_report.json   the latest verdict (the Evals page's cards)
    <home>/eval_runs.jsonl    every verdict
    <home>/gate_cases.json    each case's result at the last open gate
    <home>/releases.jsonl     one release record per run: config hash, eval
                              counts, cost per turn, commit, rollback command
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TURNS_MEASURED = 50      # the latest turns the latency, tokens and cost are read from
RELEASES_SHOWN = 20


def run(suite: str, junit: Path | None = None) -> tuple[int, dict, dict]:
    """Run a pytest suite; return (exit_code, {passed, failed}, {case: result}).
    Counts come from the -q summary line; each case from the junit XML."""
    print(f"\n=== {suite} ===")
    cmd = [sys.executable, "-m", "pytest", "-q", str(REPO / "evals" / suite)]
    if junit is not None:
        cmd.append(f"--junitxml={junit}")
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, check=False)
    print(proc.stdout, end="")
    print(proc.stderr, end="", file=sys.stderr)
    counts = {k: (int(m.group(1)) if (m := re.search(rf"(\d+) {k}", proc.stdout)) else 0)
              for k in ("passed", "failed")}
    return proc.returncode, counts, cases_from_junit(junit) if junit else {}


def cases_from_junit(path: Path) -> dict[str, str]:
    """{classname::name: "pass" | "fail" | "skip"} from pytest's junit XML,
    or {} when it cannot be read."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return {}
    cases = {}
    for case in root.iter("testcase"):
        tags = {child.tag for child in case}
        cases[f"{case.get('classname', '')}::{case.get('name', '')}"] = (
            "fail" if tags & {"failure", "error"} else "skip" if "skipped" in tags else "pass")
    return cases


def flipped(before: dict, after: dict) -> list[str]:
    """Cases that passed in `before` and fail in `after`, sorted. A case that
    is new, removed or skipped is not a flip."""
    return sorted(k for k, v in after.items() if v == "fail" and before.get(k) == "pass")


def turn_stats(home: Path, limit: int = TURNS_MEASURED) -> dict:
    """Median latency, median tokens (in plus out) and mean dollars per turn
    over the latest `limit` traced turns, and the newest turn's config hash."""
    from statistics import median

    from estate.ops import observability as obs

    try:
        events, _, _ = obs.read_events(home)
        raw = obs.group_turns(events)[-limit:]
        built = [obs.build_turn(t) for t in raw]
    except Exception as exc:   # a gate never fails on the trace
        print(f"(turn stats not read: {exc})", file=sys.stderr)
        raw, built = [], []
    latency = [b["latency_ms"] for b in built if isinstance(b.get("latency_ms"), int)]
    tokens = [(b.get("tokens_in") or 0) + (b.get("tokens_out") or 0) for b in built]
    usd = [b.get("usd") or 0 for b in built]
    return {"turns": len(built), "config_hash": raw[-1].get("config_hash") if raw else None,
            "median_latency_ms": int(median(latency)) if latency else None,
            "median_tokens": int(median(tokens)) if tokens else None,
            "cost_per_turn_usd": round(sum(usd) / len(usd), 6) if usd else None}


def comparison(before: dict | None, after: dict) -> str:
    """The before and after table the gate prints. Each side is a release
    record (or the one being built); a missing number prints as a dash."""
    def cell(record, *path):
        value = record
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        return "-" if value is None else str(value)

    rows = [("passed", ("deterministic", "passed")), ("failed", ("deterministic", "failed")),
            ("median latency ms", ("turns", "median_latency_ms")),
            ("tokens per turn", ("turns", "median_tokens")),
            ("cost per turn usd", ("turns", "cost_per_turn_usd"))]
    lines = [f"{'':20}{'before':>12}{'after':>12}"]
    lines += [f"{label:20}{cell(before, *path):>12}{cell(after, *path):>12}" for label, path in rows]
    return "\n".join(lines)


def releases(home: Path, limit: int = RELEASES_SHOWN) -> list[dict]:
    """The latest release records, newest first."""
    rows = []
    try:
        for line in (home / "releases.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):   # a stray list or string would crash the gate
                rows.append(row)
    except OSError:
        return []
    return rows[::-1][:limit]


def baseline_of(home: Path) -> dict:
    """The last open gate's case results, or {} when the file is missing,
    broken or not the shape the gate wrote."""
    try:
        data = json.loads((home / "gate_cases.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("cases", {}), dict):
        return {}
    return data


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                              text=True, timeout=10, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def report(deterministic: str, judge: str, suites: dict | None = None, home: Path | None = None) -> None:
    """Persist the latest verdict AND append it to the run history."""
    if home is None:
        from estate.config import load_settings

        settings = load_settings()
        settings.ensure_home()
        home = settings.home
    record = {
        "deterministic": deterministic,
        "judge": judge,
        "suites": suites or {},
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (home / "eval_report.json").write_text(json.dumps(record), encoding="utf-8")
    with (home / "eval_runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def build_verdict(home: Path) -> dict:
    """Decision 0081: Fox's build-speed gate, from the workshop trace."""
    from estate.ops import workshop_stats  # noqa: PLC0415

    try:
        return workshop_stats.build_gate(workshop_stats.summarize(workshop_stats.read(home)))
    except Exception as exc:   # an unreadable trace never closes the gate
        return {"ok": None, "builds": 0, "reasons": [f"the trace could not be read ({exc})"]}


def gate(home: Path, runner: Callable = run, judge: bool = False,
         commit: Callable[[], str] = _commit) -> int:
    """One gate run at `home`; returns the exit code. `runner` runs a suite as
    `run` does; `judge` says whether a key for the judge suite is present."""
    home.mkdir(parents=True, exist_ok=True)
    baseline = baseline_of(home)
    with tempfile.TemporaryDirectory() as tmp:
        code, counts, cases = runner("deterministic", Path(tmp) / "junit.xml")
    suites = {"deterministic": counts}
    flips = flipped(baseline.get("cases") or {}, cases)
    det = "fail" if code or flips else "pass"
    judge_verdict = "not run"
    if det == "pass":
        if judge:
            judge_code, suites["judge"], _ = runner("judge", None)
            judge_verdict = "fail" if judge_code else "pass"
        else:
            judge_verdict = "skipped"
    report(det, judge_verdict, suites, home=home)
    builds = build_verdict(home)

    sha, now = commit(), datetime.now(UTC).isoformat(timespec="seconds")
    is_open = det == "pass" and judge_verdict != "fail" and builds["ok"] is not False
    stats = turn_stats(home)
    last_open = next((r for r in releases(home, 10_000) if r.get("verdict") == "open"), None)
    previous = (releases(home, 1) or [None])[0]
    good = (last_open or {}).get("commit") or ""
    record = {"ran_at": now, "commit": sha, "verdict": "open" if is_open else "closed",
              "config_hash": stats.pop("config_hash"), "deterministic": counts,
              "judge": suites.get("judge") or judge_verdict, "flipped": flips, "turns": stats,
              "builds": builds,
              "rollback": f"git revert --no-edit {good}..{sha}" if good and sha and good != sha else ""}
    with (home / "releases.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    if is_open and cases:
        # A case skipped now keeps the pass it had, so its next failure is a flip.
        old = baseline.get("cases") or {}
        kept = {k: "pass" if v == "skip" and old.get(k) == "pass" else v for k, v in cases.items()}
        (home / "gate_cases.json").write_text(
            json.dumps({"commit": sha, "ran_at": now, "cases": kept}), encoding="utf-8")
    elif is_open:
        print("\n(no case results were read, so the baseline was left as it was)")

    print("\n" + comparison(previous, record))
    if flips:
        print(f"\n{len(flips)} case(s) passed at the last open gate and fail now:")
        print("\n".join(f"  {case}" for case in flips))
    if det == "fail":
        print("\nGATE CLOSED — deterministic evals failed. Fix before releasing.")
        return 1
    if judge_verdict == "fail":
        print("\nGATE CLOSED — judge scores below threshold.")
        return 1
    if builds["ok"] is False:
        print("\nGATE CLOSED — Fox's builds are too slow: " + "; ".join(builds["reasons"]) + ".")
        return 1
    if builds["ok"] is None:
        print(f"\n(build gate not read yet: {builds['reasons'][0]})")
    if judge_verdict == "skipped":
        print("\n(judge suite skipped: no API key for the active provider)")
    print("\nGATE OPEN — safe to release.")
    return 0


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()  # the key check below must see .env, same as the app does

    # judge needs the ACTIVE provider's key (anthropic, openrouter, ...), same
    # rule as evals/helpers.HAS_KEY
    from estate.config import load_settings
    from estate.loop.models import PROVIDERS

    settings = load_settings()
    settings.ensure_home()
    provider = PROVIDERS.get(settings.provider)
    has_key = bool(settings.api_key or (provider and os.getenv(provider.key_env)))
    sys.exit(gate(settings.home, judge=has_key))


if __name__ == "__main__":
    main()
