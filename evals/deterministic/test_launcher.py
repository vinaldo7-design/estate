"""DETERMINISTIC EVAL: Alfred.app, the launcher Full Disk Access is given to (decision 0171).

The program is built into a temp folder and run on plain commands. Nothing
is installed and no launchd agent is touched.
"""

from __future__ import annotations

import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts" / "launcher" / "alfred_launcher.c"
needs_mac = pytest.mark.skipif(sys.platform != "darwin" or shutil.which("clang") is None,
                               reason="builds with Apple's clang")


@pytest.fixture(scope="module")
def app(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("launcher")
    subprocess.run(["bash", str(ROOT / "scripts" / "build_launcher.sh"), "--out", str(out)],
                   check=True, capture_output=True, timeout=120)
    return out / "Alfred.app"


@needs_mac
def test_it_runs_the_command_and_exits_as_the_command_did(app):
    exe = str(app / "Contents" / "MacOS" / "Alfred")
    ran = subprocess.run([exe, "/bin/echo", "hello", "there"], capture_output=True, text=True, timeout=10, check=False)
    assert (ran.returncode, ran.stdout) == (0, "hello there\n")
    assert subprocess.run([exe, "/bin/sh", "-c", "exit 7"], timeout=10, check=False).returncode == 7
    missing = subprocess.run([exe, "/no/such/program"], capture_output=True, text=True, timeout=10, check=False)
    assert missing.returncode == 127 and "could not start" in missing.stderr
    assert subprocess.run([exe], capture_output=True, timeout=10, check=False).returncode == 64


@needs_mac
def test_a_signal_from_launchd_reaches_the_child(app):
    """launchd stops the agent with SIGTERM: the supervisor must get it, or
    the dashboard it runs would be left behind."""
    exe = str(app / "Contents" / "MacOS" / "Alfred")
    proc = subprocess.Popen([exe, "/bin/sh", "-c", "trap 'exit 42' TERM; while :; do sleep 0.05; done"])
    time.sleep(0.4)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=10) == 42


@needs_mac
def test_the_app_has_its_own_name_for_the_access_list(app):
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "com.alfred.launcher" and info["CFBundleExecutable"] == "Alfred"


def test_the_program_only_starts_a_command():
    """No file read, no socket, no setting: it cannot be told to do anything
    but run its arguments."""
    code = SOURCE.read_text(encoding="utf-8")
    for call in ("fopen(", "open(", "socket(", "getenv(", "system(", "dlopen("):
        assert call not in code, call
    assert "posix_spawnp(&child, argv[1], NULL, NULL, argv + 1, environ)" in code


def test_the_installer_uses_the_launcher_only_when_asked_and_checks_before_it_writes():
    script = (ROOT / "scripts" / "install_supervisor.sh").read_text(encoding="utf-8")
    assert 'if [ "${1:-}" = "--launcher" ]' in script
    assert 'plutil -insert ProgramArguments.0 -string "$LAUNCHER" "$TARGET"' in script
    # a missing app stops the install before the installed agent is overwritten
    assert script.index('[ ! -x "$LAUNCHER" ]') < script.index('> "$TARGET"')
    # the dry run still changes nothing, and the template is as it was
    assert script.index('"")') < script.index("launchctl bootstrap")
    template = (ROOT / "scripts" / "launchd" / "com.estate.supervisor.plist").read_text(encoding="utf-8")
    assert "Alfred.app" not in template
    build = (ROOT / "scripts" / "build_launcher.sh").read_text(encoding="utf-8")
    assert "launchctl" not in build and "LaunchAgents" not in build     # building installs nothing
