"""DETERMINISTIC EVAL — the evals never take the shell's provider.

A workshop turn runs `make eval` from a shell that exports
ESTATE_PROVIDER=claude-plan. On 2026-12-08 that made every test that builds an
Alfred import claude_agent_sdk, and about 130 failed on a machine without the
`plan` extra. evals/conftest.py now sets the provider before estate.config is
imported. This case loads conftest in a fresh process whose shell names another
provider, because inside this process the pin has already been applied.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_conftest_overrides_a_provider_exported_by_the_shell(tmp_path):
    script = (
        "import runpy, sys\n"
        "runpy.run_path(sys.argv[1])\n"
        "from estate.config import Settings\n"
        "print(Settings().provider)\n"
    )
    env = {**os.environ, "ESTATE_PROVIDER": "claude-plan", "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-c", script, str(ROOT / "evals" / "conftest.py")],
                         cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip().splitlines()[-1] == "anthropic"
