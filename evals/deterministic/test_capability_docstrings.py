"""CAPABILITY EVAL (decision 0012): every deterministic test file says what it checks.

A capability test is one Alfred is expected to fail today. `make eval` and CI
leave it out; `make eval-capability` runs it and reports a pass rate. When it
has passed in five capability runs in a row, the Alfred page lists it as ready
to graduate: take the marker off and it joins the regression suite.

On 2026-12-08 one file, test_models.py, opens without a docstring.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent


@pytest.mark.capability
def test_every_test_file_opens_with_a_docstring():
    missing = [path.name for path in sorted(SUITE.glob("test_*.py"))
               if not ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))]
    assert missing == []
