"""DETERMINISTIC EVAL: the supervisor says when a restart has waited long, and clears dead flags.

On 2026-12-10 a restart request ("PRs 52 54 55 merged") waited behind Fox's
jobs, which start one after another in the same second, so the supervisor
never saw a gap. Its log's last line was one "waiting" from before the
request. Three flags left by dead processes also sat in run/busy/ for hours.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("supervisor_lw", ROOT / "scripts" / "supervisor.py")
supervisor = importlib.util.module_from_spec(_spec)
sys.modules["supervisor_lw"] = supervisor
_spec.loader.exec_module(supervisor)

LIVE, DEAD = 4242, 9999


class Child:
    starts = stops = 0

    def start(self):
        self.starts += 1

    def stop(self):
        self.stops += 1

    def running(self):
        return True


class Git:
    def head(self):
        return "new"

    def checkout(self, commit):
        return True, ""


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def _sup(home, clock):
    return supervisor.Supervisor(home, Child(), Git(), smoke=lambda: (True, "200"),
                                 is_alive=lambda pid: pid == LIVE, clock=clock)


def _flag(home, name, pid):
    path = home / "run" / "busy" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid), encoding="utf-8")
    return path


def _log(home):
    path = home / "logs" / "supervisor.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_a_long_wait_is_logged_every_half_hour_with_its_length(tmp_path):
    clock = Clock()
    sup = _sup(tmp_path, clock)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "restart-request").write_text("merged")
    _flag(tmp_path, "turn-4242-1", LIVE)
    for _ in range(3):
        sup.tick()
        clock.now += 600
    assert [e["event"] for e in _log(tmp_path)] == ["waiting"]
    clock.now += 600          # 40 minutes in
    sup.tick()
    assert _log(tmp_path)[-1] == {**_log(tmp_path)[-1], "event": "still waiting",
                                  "minutes": 40, "busy": ["turn"]}
    clock.now += 600
    sup.tick()
    assert len(_log(tmp_path)) == 2      # not again until another half hour


def test_the_wait_clock_starts_again_after_a_restart(tmp_path):
    clock = Clock()
    sup = _sup(tmp_path, clock)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "restart-request").write_text("merged")
    turn = _flag(tmp_path, "turn-4242-1", LIVE)
    sup.tick()
    turn.unlink()
    assert sup.tick() == "restarted"
    assert sup._since == 0.0


def test_flags_of_dead_processes_are_swept_and_live_ones_kept(tmp_path):
    live = _flag(tmp_path, "turn-4242-1", LIVE)
    dead = [_flag(tmp_path, "call-9999", DEAD), _flag(tmp_path, "turn-9999-3", DEAD)]
    junk = tmp_path / "run" / "busy" / "turn-junk"
    junk.write_text("not a pid")
    assert supervisor.busy(tmp_path, lambda pid: pid == LIVE, sweep=True) == ["turn"]
    assert live.exists() and junk.exists()
    assert not any(p.exists() for p in dead)


def test_without_sweep_nothing_is_deleted(tmp_path):
    dead = _flag(tmp_path, "call-9999", DEAD)
    assert supervisor.busy(tmp_path, lambda pid: pid == LIVE) == []
    assert dead.exists()
