"""DETERMINISTIC EVAL: the code map's quick word check changes no answer.

Every Fox turn builds the code map. It ran two regexes for each module
against each test file, 3.1 s on this repo, and two evals that build Fox's
prompt took 6.6 s each. `build` now checks that a test holds the module's
last name as a word before it runs them. These pin that the map is the same.
"""
from __future__ import annotations

from pathlib import Path

from estate.runtime import code_map

REPO = Path(__file__).resolve().parents[2]


def test_entries_list_the_same_tests_as_the_full_check():
    """Every sixth module against every test, the old way: the full check
    on all of them is the 3 s this change saves."""
    texts = {p.name: p.read_text(encoding="utf-8", errors="replace")
             for p in sorted((REPO / code_map.SUITE).glob("test_*.py"))}
    entries = code_map.build(REPO)
    assert entries
    for e in entries[::6]:
        module = e["module"][:-3].replace("/", ".").removesuffix(".__init__")
        assert e["tests"] == [n for n, t in texts.items() if code_map._imports(t, module)], \
            e["module"]


def _repo(tmp_path: Path, tests: dict[str, str]) -> Path:
    (tmp_path / "estate" / "ops").mkdir(parents=True)
    (tmp_path / "estate" / "ops" / "__init__.py").write_text('"""Ops."""\n')
    (tmp_path / "estate" / "ops" / "corpus.py").write_text('"""The corpus."""\n')
    suite = tmp_path / code_map.SUITE
    suite.mkdir(parents=True)
    for name, text in tests.items():
        (suite / name).write_text(text)
    return tmp_path


def test_imports_are_found_and_lookalikes_are_not(tmp_path):
    root = _repo(tmp_path, {
        "test_a.py": "from estate.ops import corpus\n",
        "test_b.py": "import estate.ops.corpus as c\n",
        "test_c.py": "from estate.ops import corpus_export\n",
        "test_d.py": "from estate.ops import (\n    corpus,\n)\n",
    })
    tests = {e["module"]: e["tests"] for e in code_map.build(root)}
    assert tests["estate/ops/corpus.py"] == ["test_a.py", "test_b.py"]
    assert tests["estate/ops/__init__.py"] == ["test_a.py", "test_b.py", "test_c.py", "test_d.py"]
