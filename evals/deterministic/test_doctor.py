"""DETERMINISTIC EVAL: `estate doctor` (decision 0022).

One line per check, a fix on every failing line, key names but never values.
"""

from __future__ import annotations

import sqlite3
from collections import namedtuple
from pathlib import Path

from estate.ops import upkeep

SECRET = "sk-ant-doctor-must-never-print-this-123"


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / "self").mkdir(parents=True)
    for path in (home / "state.db", home / "self" / "self.db"):
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE t (x)")
    return home


def _git(branch: str, status: str):
    return lambda root, *args: branch if args[0] == "branch" else status


def test_every_check_has_one_line_and_a_healthy_home_passes(tmp_path):
    home, tree = _home(tmp_path), tmp_path / "tree"
    tree.mkdir()
    env = {"ANTHROPIC_API_KEY": SECRET, "ESTATE_WORKSHOP_DIR": str(tree), "ESTATE_DASHBOARD_PORT": "1"}
    lines = upkeep.doctor(home, "anthropic", env, names=["ANTHROPIC_API_KEY", "TAVILY_API_KEY"],
                          git=_git("alfred/scoreboard", ""))
    names = [line.name for line in lines]
    assert names == ["provider", "keys", "sqlite self/self.db", "sqlite state.db", "disk",
                     "dashboard port", "workshop"]
    assert all(line.status == upkeep.OK for line in lines), [line.text() for line in lines]
    text = "\n".join(line.text() for line in lines)
    assert "ANTHROPIC_API_KEY" in text and "TAVILY_API_KEY" not in text
    assert SECRET not in text and "alfred/scoreboard, clean" in text


def test_a_corrupt_database_fails_with_what_to_do(tmp_path):
    home = _home(tmp_path)
    (home / "inbox.db").write_bytes(b"not a database at all" * 200)
    (line,) = [x for x in upkeep.doctor(home, "anthropic", {"ANTHROPIC_API_KEY": "x"}, names=[])
               if x.name == "sqlite inbox.db"]
    assert line.status == upkeep.FAIL and "backups" in line.fix and "->" in line.text()


def test_a_missing_key_and_an_unknown_provider_fail_with_a_fix():
    missing = upkeep.check_provider("anthropic", {})
    assert missing.status == upkeep.FAIL and "ANTHROPIC_API_KEY" in missing.fix
    unknown = upkeep.check_provider("no-such-provider", {})
    assert unknown.status == upkeep.FAIL and "ESTATE_PROVIDER" in unknown.fix


def test_low_disk_fails_and_a_dirty_worktree_warns(tmp_path):
    usage = namedtuple("u", "total used free")
    low = upkeep.check_disk(tmp_path, usage=lambda _: usage(0, 0, 10))
    assert low.status == upkeep.FAIL and low.fix
    dirty = upkeep.check_workshop({"ESTATE_WORKSHOP_DIR": str(tmp_path)},
                                  git=_git("alfred/x", " M a.py\n?? b.py"))
    assert dirty.status == upkeep.WARN and "2 uncommitted" in dirty.detail
    detached = upkeep.check_workshop({"ESTATE_WORKSHOP_DIR": str(tmp_path)}, git=_git("", ""))
    assert detached.status == upkeep.FAIL
    assert upkeep.check_workshop({}).status == upkeep.SKIP


def test_a_bad_port_value_is_a_failing_line_not_a_crash():
    line = upkeep.check_port({"PORT": "http"})
    assert line.status == upkeep.FAIL and "ESTATE_DASHBOARD_PORT" in line.fix


def test_secret_names_come_from_the_registry():
    names = upkeep.secret_names()
    assert "ANTHROPIC_API_KEY" in names and len(names) >= 3


def test_doctor_reads_the_database_without_changing_it(tmp_path):
    home = _home(tmp_path)
    before = (home / "state.db").read_bytes()
    upkeep.check_database(home / "state.db", home)
    assert (home / "state.db").read_bytes() == before
    assert sorted(p.name for p in home.rglob("*")) == ["self", "self.db", "state.db"]
