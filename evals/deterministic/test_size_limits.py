"""DETERMINISTIC EVAL: no new oversized file, long function or dead name.

Stage 5 of the code cut. Gordon's daily inspection already measures these
three, with his own limits (`FILE_MAX`, 800 lines a file; `FUNC_MAX`, 80 lines
a function) and his own dead-name rule, in `estate/runtime/gordon/estate.py`.
He only reports. This eval runs the same functions in CI, so a new offender
fails the push instead of showing red on the next morning's report.

The offenders that already existed are listed in `size_baseline.json`, next to
this file. The list may only shrink:

- an offender not on the list fails (split the file or function, or delete
  the dead name);
- an entry that is no longer an offender also fails, until it is taken off
  the list, so a fix is recorded and cannot quietly grow back.

An offender is named the way Gordon names it (`estate._key`): the path, and
for a function its name, with no line number or size. A listed file or
function that grows stays the same offender; Gordon's report shows its size.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate.runtime.gordon import estate

REPO = Path(__file__).resolve().parents[2]
BASELINE_FILE = Path(__file__).with_name("size_baseline.json")
BASELINE = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))

WHAT = {
    "files": f"files over {estate.FILE_MAX} lines",
    "functions": f"functions over {estate.FUNC_MAX} lines",
    "dead": "dead names (defined, never used)",
}
FIX = {
    "files": "Split the file along a seam.",
    "functions": "Split the function into named steps.",
    "dead": "Delete the name.",
}


@pytest.fixture(scope="module")
def found() -> dict[str, set[str]]:
    spread = estate.sprawl(REPO)
    return {
        "files": {estate._key(i) for i in spread["files"]},
        "functions": {estate._key(i) for i in spread["functions"]},
        "dead": {estate._key(i) for i in estate.dead_names(REPO)},
    }


@pytest.mark.parametrize("kind", ["files", "functions", "dead"])
def test_no_new_offender(found, kind):
    new = sorted(found[kind] - set(BASELINE[kind]))
    assert new == [], (
        f"New {WHAT[kind]}. {FIX[kind]} The baseline in {BASELINE_FILE.name} "
        f"only shrinks, so do not add to it:\n  " + "\n  ".join(new))


@pytest.mark.parametrize("kind", ["files", "functions", "dead"])
def test_the_baseline_only_shrinks(found, kind):
    fixed = sorted(set(BASELINE[kind]) - found[kind])
    assert fixed == [], (
        f"These {WHAT[kind]} are no longer offenders. Take them off the list in "
        f"{BASELINE_FILE.name} so they stay fixed:\n  " + "\n  ".join(fixed))


def test_the_baseline_is_sorted_and_has_no_repeats():
    """A sorted list keeps a diff to the baseline one readable line."""
    for kind in ("files", "functions", "dead"):
        assert BASELINE[kind] == sorted(set(BASELINE[kind])), kind
