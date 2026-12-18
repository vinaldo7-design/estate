"""An optional requirement is there because something imports it (decisions 0042, 0052).

The `langmem` package sat in the `arena` extra while nothing imported it. Then
the hosted memory backends went (decision 0052), and with them the `arena` and
`supabase` extras. These pin that none of their packages comes back into an
extra, and that no code imports them.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The hosted memory packages, by distribution name and by import name.
GONE_DISTS = {"langmem", "mem0ai", "zep-cloud", "langgraph", "supabase"}
GONE_IMPORTS = ("langmem", "mem0", "zep_cloud", "langgraph", "supabase")


def _extras() -> dict[str, list[str]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["optional-dependencies"]


def _names(reqs: list[str]) -> set[str]:
    return {re.split(r"[<>=!~\[; ]", r, maxsplit=1)[0].lower() for r in reqs}


def test_no_extra_lists_a_hosted_memory_package():
    extras = _extras()
    assert "arena" not in extras and "supabase" not in extras
    listed = {name for reqs in extras.values() for name in _names(reqs)}
    assert listed & GONE_DISTS == set()


def test_no_code_imports_a_hosted_memory_package():
    pattern = re.compile(r"^\s*(import|from)\s+(" + "|".join(GONE_IMPORTS) + r")\b", re.MULTILINE)
    importers = [str(p.relative_to(ROOT)) for folder in ("estate", "scripts", "evals")
                 for p in (ROOT / folder).rglob("*.py")
                 if pattern.search(p.read_text(encoding="utf-8"))]
    assert importers == []
