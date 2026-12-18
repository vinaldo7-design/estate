"""A pending restart request holds Fox's queue.

The supervisor restarts the dashboard only when no job is running. Fox used to
start the next queued job the moment one ended, so a restart could wait for as
long as the queue lasted (one waited over three hours on 11 December). Now the
queue holds while a restart request is waiting, and fox_resume() starts it
again after the restart.
"""

from __future__ import annotations

from types import SimpleNamespace

from estate.ops import dashboard


def _started(monkeypatch, tmp_path, request: bool) -> list:
    (tmp_path / "run").mkdir()
    if request:
        (tmp_path / "run" / "restart-request").write_text("merged")
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard.jobs, "queued", lambda conn: [{"id": 7, "brief": "b"}])
    # decision 0211: the yard picks what may start; here, the one queued job
    monkeypatch.setattr(dashboard.yard, "startable", lambda conn, free: ([{"id": 7, "brief": "b"}], {}))

    class _Conn:
        def close(self):
            pass

    monkeypatch.setattr(dashboard, "connect", lambda home: _Conn())
    started = []

    class _Thread:
        def __init__(self, target, args, name, daemon):
            started.append(name)

        def start(self):
            pass

    monkeypatch.setattr(dashboard.threading, "Thread", _Thread)
    dashboard._fox_next()
    return started


def test_queue_starts_with_no_restart_waiting(monkeypatch, tmp_path):
    assert _started(monkeypatch, tmp_path, request=False) == ["fox-job-7"]


def test_queue_holds_while_restart_waits(monkeypatch, tmp_path):
    assert _started(monkeypatch, tmp_path, request=True) == []


def test_restart_pending_reads_the_supervisor_file(tmp_path):
    assert dashboard.restart_pending(tmp_path) is False
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "restart-request").write_text("x")
    assert dashboard.restart_pending(tmp_path) is True
