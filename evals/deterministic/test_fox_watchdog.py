"""Decision 0193: a dead start thread no longer strands Fox's queue, and the
supervisor lifts the open-file limit that ran out on 2026-12-11."""
from __future__ import annotations

import importlib.util
import plistlib
import resource
import sys
from pathlib import Path

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import jobs, yard

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("supervisor_0193", ROOT / "scripts" / "supervisor.py")
supervisor = importlib.util.module_from_spec(_spec)
sys.modules["supervisor_0193"] = supervisor   # dataclasses look the module up by name
_spec.loader.exec_module(supervisor)


def test_a_queue_with_nothing_building_and_a_free_lane_is_stalled(tmp_path):
    conn = connect(tmp_path)
    assert not dashboard.fox_stalled(conn, lane_busy=False, restart=False)   # empty queue
    jobs.create(conn, "build the voices", model=jobs.OPUS)
    assert dashboard.fox_stalled(conn, lane_busy=False, restart=False)
    assert not dashboard.fox_stalled(conn, lane_busy=True, restart=False)
    assert not dashboard.fox_stalled(conn, lane_busy=False, restart=True)


def test_a_job_waiting_behind_a_building_jobs_file_is_not_a_stall(tmp_path):
    # Decision 0211: a building job no longer holds the whole queue, only its files.
    conn = connect(tmp_path)
    first = jobs.create(conn, "change estate/ops/dashboard.py", model=jobs.OPUS)
    jobs.create(conn, "and estate/ops/dashboard.py again", model=jobs.OPUS)
    jobs.move(conn, first, jobs.BUILDING, attempts=1)
    yard.note_predicted(conn, jobs.get(conn, first))
    assert not dashboard.fox_stalled(conn, lane_busy=False, restart=False)


def test_a_building_job_on_other_files_leaves_the_next_job_stalled(tmp_path):
    conn = connect(tmp_path)
    first = jobs.create(conn, "build the voices", model=jobs.OPUS)
    jobs.create(conn, "group chat", model=jobs.OPUS)
    jobs.move(conn, first, jobs.BUILDING, attempts=1)
    assert dashboard.fox_stalled(conn, lane_busy=False, restart=False)


def test_the_watchdog_starts_with_the_dashboard():
    src = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'target=_fox_watchdog, name="fox-watchdog"' in src
    assert dashboard.STALL_AFTER == 300 and dashboard.WATCH_EVERY == 60


def test_the_supervisor_lifts_the_open_file_limit():
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    try:
        now = supervisor.raise_open_files(512)
        want = 512 if hard == resource.RLIM_INFINITY else min(512, hard)
        assert now >= min(want, max(soft, want))
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_the_launchd_template_sets_4096_open_files():
    plist = plistlib.loads((ROOT / "scripts" / "launchd" / "com.estate.supervisor.plist").read_bytes()
                           .replace(b"__PYTHON__", b"/x").replace(b"__REPO__", b"/r").replace(b"__HOME__", b"/h"))
    assert plist["SoftResourceLimits"]["NumberOfFiles"] == 4096
    assert plist["HardResourceLimits"]["NumberOfFiles"] == 4096
