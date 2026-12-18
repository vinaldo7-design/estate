"""DETERMINISTIC EVAL: the restart supervisor (decision 0072).

scripts/supervisor.py restarts the dashboard when a restart-request file
appears, only once no turn, job or call is running, and rolls back to the
last good commit when the smoke check fails. These drive it with a fake child
process, a fake git and a scripted smoke check: nothing is started, no
checkout moves, and nothing is installed.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import plistlib
import sys
import time
from pathlib import Path

import pytest

from estate.runtime import busy as busy_flags

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("supervisor", ROOT / "scripts" / "supervisor.py")
supervisor = importlib.util.module_from_spec(_spec)
sys.modules["supervisor"] = supervisor      # dataclasses look the module up by name
_spec.loader.exec_module(supervisor)

LIVE, DEAD = 4242, 9999


class Child:
    def __init__(self, up=True):
        self.starts = self.stops = 0
        self.up = up

    def start(self):
        self.starts += 1
        self.up = True

    def stop(self):
        self.stops += 1

    def running(self):
        return self.up


class Git:
    def __init__(self, head="new", refuse=False):
        self._head, self.refuse, self.moves = head, refuse, []

    def head(self):
        return self._head

    def checkout(self, commit):
        if self.refuse:
            return False, "error: your local changes would be overwritten"
        self.moves.append(commit)
        self._head = commit
        return True, ""


def _sup(home, smokes=((True, "200"),), git=None):
    checks = iter(smokes)
    return supervisor.Supervisor(home, Child(), git or Git(), smoke=lambda: next(checks),
                                 is_alive=lambda pid: pid == LIVE)


def _flag(home, name, pid=LIVE, age=0.0):
    path = home / "run" / "busy" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid), encoding="utf-8")
    if age:
        then = time.time() - age
        os.utime(path, (then, then))
    return path


def _ask(home, why="merged 0072"):
    (home / "run").mkdir(parents=True, exist_ok=True)
    (home / "run" / "restart-request").write_text(why, encoding="utf-8")


def _log(home):
    path = home / "logs" / "supervisor.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


# ---- 1. it waits while busy ----------------------------------------------------

def test_no_request_means_no_restart(tmp_path):
    sup = _sup(tmp_path)
    assert sup.tick() == "idle" and sup.child.starts == 0


def test_it_waits_while_a_turn_runs_then_restarts(tmp_path):
    sup = _sup(tmp_path)
    _ask(tmp_path)
    turn = _flag(tmp_path, "turn-4242-1")
    assert sup.tick() == "waiting" and sup.tick() == "waiting"
    assert sup.child.starts == 0 and (tmp_path / "run" / "restart-request").exists()
    assert [e["event"] for e in _log(tmp_path)] == ["waiting"]      # said once, not per poll

    turn.unlink()
    assert sup.tick() == "restarted"
    assert sup.child.stops == 1 and sup.child.starts == 1
    assert not (tmp_path / "run" / "restart-request").exists()
    assert (tmp_path / "run" / "last-good").read_text().strip() == "new"
    assert _log(tmp_path)[-2]["reason"] == "merged 0072"


def test_a_job_is_waited_on_and_an_unknown_kind_counts_as_a_turn(tmp_path):
    _flag(tmp_path, "job-4242")
    _flag(tmp_path, "rebuild-4242")
    assert supervisor.busy(tmp_path, lambda pid: pid == LIVE) == ["job", "turn"]


def test_a_flag_left_by_a_dead_process_does_not_hold_a_restart(tmp_path):
    sup = _sup(tmp_path)
    _ask(tmp_path)
    _flag(tmp_path, "turn-9999-1", pid=DEAD)
    _flag(tmp_path, "call-9999", pid=DEAD)
    (tmp_path / "run" / "busy" / "turn-junk").write_text("not a pid")
    assert sup.tick() == "restarted"


# ---- 2. it holds during a call ---------------------------------------------------

def test_it_holds_a_restart_during_a_call(tmp_path):
    sup = _sup(tmp_path)
    _ask(tmp_path)
    _flag(tmp_path, "call-4242", age=60)
    assert sup.tick() == "holding" and sup.child.starts == 0
    assert _log(tmp_path)[-1] == {**_log(tmp_path)[-1], "event": "holding", "busy": ["call"]}


def test_a_call_with_no_speech_for_five_minutes_is_over(tmp_path):
    sup = _sup(tmp_path)
    _ask(tmp_path)
    _flag(tmp_path, "call-4242", age=supervisor.CALL_SECONDS + 5)
    assert sup.tick() == "restarted"


def test_the_two_call_limits_agree():
    assert supervisor.CALL_SECONDS == busy_flags.CALL_SECONDS


# ---- 3. it rolls back on a failed smoke check ------------------------------------

def test_a_failed_smoke_check_rolls_back_to_the_last_good_commit(tmp_path):
    git = Git(head="bad")
    sup = _sup(tmp_path, smokes=[(False, "no 200 in 60s (ConnectionRefusedError)"), (True, "200")],
               git=git)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "last-good").write_text("good\n")
    _ask(tmp_path)

    assert sup.tick() == "rolled back"
    assert git.moves == ["good"] and sup.child.starts == 2
    back = next(e for e in _log(tmp_path) if e["event"] == "rolled back")
    assert back["commit"] == "bad" and back["to"] == "good"
    assert "ConnectionRefusedError" in back["why"]
    assert _log(tmp_path)[-1] == {**_log(tmp_path)[-1], "event": "live", "commit": "good"}
    assert (tmp_path / "run" / "last-good").read_text().strip() == "good"


def test_with_no_last_good_commit_it_says_so_and_moves_nothing(tmp_path):
    git = Git(head="bad")
    sup = _sup(tmp_path, smokes=[(False, "HTTP 500")], git=git)
    _ask(tmp_path)
    assert sup.tick() == "failed" and git.moves == []
    assert _log(tmp_path)[-1]["event"] == "smoke failed, nothing to roll back to"


def test_a_rollback_git_refuses_is_logged_not_forced(tmp_path):
    git = Git(head="bad", refuse=True)
    sup = _sup(tmp_path, smokes=[(False, "HTTP 500")], git=git)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "last-good").write_text("good\n")
    _ask(tmp_path)
    assert sup.tick() == "failed"
    assert "local changes" in _log(tmp_path)[-1]["git"]


def test_a_dashboard_that_died_by_itself_comes_back_through_the_smoke_check(tmp_path):
    git = Git(head="bad")
    sup = _sup(tmp_path, smokes=[(False, "HTTP 500"), (True, "200")], git=git)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "last-good").write_text("good\n")
    sup.child.up = False
    assert sup.tick() == "rolled back" and git.moves == ["good"]
    assert _log(tmp_path)[0]["reason"] == "the dashboard exited by itself"


def test_the_first_start_records_a_last_good_commit(tmp_path):
    sup = _sup(tmp_path)
    assert sup.restart("the supervisor started") == "restarted"
    assert (tmp_path / "run" / "last-good").read_text().strip() == "new"
    src = (ROOT / "scripts" / "supervisor.py").read_text(encoding="utf-8")
    run = src[src.index("    def run("):src.index("def main(")]
    assert 'self.restart("the supervisor started")' in run


def test_the_dashboard_child_is_given_the_same_home():
    src = (ROOT / "scripts" / "supervisor.py").read_text(encoding="utf-8")
    assert 'env={"ESTATE_HOME": str(home)}' in src


def test_the_rollback_is_a_detached_checkout_never_a_reset():
    src = (ROOT / "scripts" / "supervisor.py").read_text(encoding="utf-8")
    assert '"checkout", "--detach"' in src
    for word in ("reset", "--hard", "clean", "push", "rmtree"):
        assert f'"{word}"' not in src, word


# ---- 4. the busy flags the dashboard writes --------------------------------------

def test_the_turn_lock_raises_a_flag_while_held_and_lowers_it_after(tmp_path):
    lock = busy_flags.FlaggedLock("turn", home=lambda: tmp_path)
    with lock:
        assert supervisor.busy(tmp_path) == ["turn"] and lock.locked()
    assert supervisor.busy(tmp_path) == [] and not lock.locked()
    assert lock.acquire(blocking=False) and not lock.acquire(blocking=False)
    lock.release()
    assert supervisor.busy(tmp_path) == []


def test_a_flag_that_cannot_be_written_never_stops_the_turn(tmp_path):
    (tmp_path / "run").write_text("a file where the folder should be")
    lock = busy_flags.FlaggedLock("turn", home=lambda: tmp_path)
    with lock:
        assert lock.locked()


def test_the_dashboards_one_lock_is_flagged_and_a_call_piece_touches_the_call_flag():
    from estate.ops import browser_agent, dashboard

    assert isinstance(browser_agent.agent_lock, busy_flags.FlaggedLock)
    src = Path(dashboard.__file__).read_text(encoding="utf-8")
    body = src[src.index("def voice_stream"):]
    assert "busy.touch_call(" in body[:body.index("\ndef ")]


def test_a_touched_call_reads_as_a_call(tmp_path):
    busy_flags.touch_call(tmp_path)
    assert supervisor.busy(tmp_path) == ["call"]


# ---- 5. files only: nothing installs it ------------------------------------------

def test_the_supervisor_imports_only_the_standard_library():
    tree = ast.parse((ROOT / "scripts" / "supervisor.py").read_text(encoding="utf-8"))
    names = {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)
              for a in n.names}
    assert "alfred" not in names
    assert names - {"__future__"} <= set(sys.stdlib_module_names)


def test_the_plist_runs_the_supervisor_and_keeps_it_alive():
    plist = plistlib.loads((ROOT / "scripts" / "launchd" / "com.estate.supervisor.plist").read_bytes())
    assert plist["Label"] == "com.estate.supervisor" and plist["KeepAlive"] is True
    assert plist["ProgramArguments"][1] == "__REPO__/scripts/supervisor.py"


def test_the_installer_changes_nothing_without_yes_and_nothing_calls_it():
    script = (ROOT / "scripts" / "install_supervisor.sh").read_text(encoding="utf-8")
    dry = script[script.index('  "")'):script.index("  *)")]
    assert "launchctl" not in dry and "exit 0" in dry
    callers = [p for p in [ROOT / "Makefile", *(ROOT / "estate").rglob("*.py"),
                           *(ROOT / "scripts").glob("*.py")]
               if p.name != "supervisor.py"      # its docstring names the installer
               and "install_supervisor" in p.read_text(encoding="utf-8")]
    assert callers == []


@pytest.mark.parametrize("name", ["restart-request", "last-good"])
def test_its_files_live_under_home_run(tmp_path, name):
    sup = _sup(tmp_path)
    assert {"restart-request": sup.request, "last-good": sup.last_good}[name] == tmp_path / "run" / name
