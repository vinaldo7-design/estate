"""The restart supervisor: restarts the dashboard when asked, never mid-work (decision 0072).

It runs the dashboard as its child, under launchd (scripts/launchd/). It
restarts the child when a restart-request file appears, but only once no turn,
job or call is running. After each restart it runs a smoke check; if the check
fails it rolls the live checkout back to the last commit that passed, restarts
again, and logs why.

    request     <home>/run/restart-request     any text: the reason, logged
    busy flags  <home>/run/busy/<kind>-<name>  one file per turn, job or call
                                               in progress, holding its pid
    last good   <home>/run/last-good           the commit the last good check saw
    log         <home>/logs/supervisor.jsonl   one JSON line per thing it did

A busy flag whose pid is no longer alive is stale: it is ignored and
deleted, so a crash never holds a restart for ever. A restart that waits
longer than LONG_WAIT_SECONDS is logged again ("still waiting", with the
minutes) every LONG_WAIT_SECONDS. A "call" flag holds the request while any
piece of speech touched it in the last CALL_SECONDS: a call is never cut
off, however long it runs. Other flags are waited on too; the log says which
kind, so "waiting" and "holding during a call" read apart. The supervisor
imports nothing from estate/, so a broken checkout cannot break it.

The rollback is `git checkout --detach <last good>`: it moves the running
code back without moving any branch, and git refuses it if it would
overwrite uncommitted work. Nothing is ever reset or deleted.

Standard library only (hard rule 3). Not installed by anything in this repo:
scripts/install_supervisor.sh does that, and the owner runs it himself.

    python scripts/supervisor.py --repo ~/code/alfred --home ~/.estate
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REQUEST = "restart-request"
BUSY = "busy"
LAST_GOOD = "last-good"
KINDS = ("turn", "job", "call")
CALL_SECONDS = 300      # the same as estate/runtime/busy.py; an eval holds them equal
POLL_SECONDS = 2.0
# A restart that has waited this long is logged again, with how long, so a
# queue of back-to-back jobs that never leaves a gap shows in the log. On
# 2026-12-10 a request waited behind Fox's chained jobs for hours, and the
# log's last line was one "waiting" from before it.
LONG_WAIT_SECONDS = 1800
SMOKE_SECONDS = 60.0
SMOKE_URL = "http://127.0.0.1:7777/"


def run_dir(home: Path) -> Path:
    return Path(home) / "run"


def alive(pid: int) -> bool:
    """True when a process with this pid exists. Signal 0 checks, never kills."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:   # it exists, it is just not ours
        return True
    return True


def busy(home: Path, is_alive: Callable[[int], bool] = alive,
         clock: Callable[[], float] = time.time, sweep: bool = False) -> list[str]:
    """The kinds of work in progress, sorted, one entry per live flag.

    A flag that is empty, unreadable or names a dead pid is stale and left
    out, and so is a call flag no piece of speech has touched for
    CALL_SECONDS (estate/runtime/busy.py writes them). An unknown kind counts
    as a turn, so a new kind of work is waited on rather than cut off.

    With `sweep`, a flag whose pid is dead is also deleted: its process is
    gone and can never lower it. Only a whole-number pid that is not alive
    is swept; an unreadable flag is left for a person to look at."""
    folder = run_dir(home) / BUSY
    if not folder.is_dir():
        return []
    kinds = []
    for flag in folder.iterdir():
        try:
            pid = int(flag.read_text(encoding="utf-8").strip() or "0")
            age = clock() - flag.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not is_alive(pid):
            if sweep and pid > 0:
                flag.unlink(missing_ok=True)
            continue
        if flag.name.startswith("call-") and age > CALL_SECONDS:
            continue
        kind = flag.name.split("-", 1)[0]
        kinds.append(kind if kind in KINDS else "turn")
    return sorted(kinds)


def smoke(url: str = SMOKE_URL, seconds: float = SMOKE_SECONDS) -> tuple[bool, str]:
    """(passed, why). The dashboard must answer its home page with a 200
    within `seconds`."""
    deadline, why = time.monotonic() + seconds, "no answer"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:   # noqa: S310 (loopback only)
                if r.status == 200:
                    return True, "200"
                why = f"HTTP {r.status}"
        except Exception as exc:   # refused while it starts; try again
            why = f"{type(exc).__name__}: {exc}"
        time.sleep(1)
    return False, f"no 200 from {url} in {seconds:.0f}s ({why})"


@dataclass
class Git:
    """The only two git commands the supervisor runs, built here, never from input."""
    repo: Path

    def head(self) -> str:
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()

    def checkout(self, commit: str) -> tuple[bool, str]:
        p = subprocess.run(["git", "-C", str(self.repo), "checkout", "--detach", commit],
                           capture_output=True, text=True, check=False)
        return p.returncode == 0, (p.stderr or p.stdout).strip()


@dataclass
class Child:
    """The dashboard process. `command` comes from the plist, not from a request."""
    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)   # ESTATE_HOME, so its flags land where we look
    proc: subprocess.Popen | None = None

    def start(self) -> None:
        self.proc = subprocess.Popen(self.command, cwd=self.cwd, env={**os.environ, **self.env})

    def stop(self, grace: float = 20.0) -> None:
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.send_signal(signal.SIGTERM)
        try:
            self.proc.wait(grace)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None


@dataclass
class Supervisor:
    home: Path
    child: Child
    git: Git
    smoke: Callable[[], tuple[bool, str]] = smoke
    is_alive: Callable[[int], bool] = alive
    clock: Callable[[], float] = time.time
    _said: str = field(default="", repr=False)   # the last waiting line, logged once
    _since: float = field(default=0.0, repr=False)   # when the current wait began
    _told: float = field(default=0.0, repr=False)    # when a long wait was last logged

    @property
    def request(self) -> Path:
        return run_dir(self.home) / REQUEST

    @property
    def last_good(self) -> Path:
        return run_dir(self.home) / LAST_GOOD

    def log(self, event: str, **detail) -> None:
        path = Path(self.home) / "logs" / "supervisor.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        line = {"ts": datetime.now(UTC).isoformat(timespec="seconds"),
                "event": event, **detail}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def tick(self) -> str:
        """One look at the world. Returns what it did, for the log and the evals:
        "idle", "waiting", "holding", "restarted" or "rolled back"."""
        if not self.request.exists():
            if not self.child.running():
                # It died by itself. Bring it back through the same smoke check,
                # so a bad commit rolls back, and the check's wait paces retries.
                return self.restart("the dashboard exited by itself")
            return "idle"
        work = busy(self.home, self.is_alive, sweep=True)
        if work:
            state = "holding" if "call" in work else "waiting"
            said = f"{state}:{','.join(work)}"
            now = self.clock()
            if not self._since:
                self._since = self._told = now
            if said != self._said:   # once per change, not every poll
                self.log(state, busy=work)
                self._said = said
            elif now - self._told >= LONG_WAIT_SECONDS:
                self.log("still waiting", busy=work, minutes=int((now - self._since) // 60))
                self._told = now
            return state
        self._said, self._since, self._told = "", 0.0, 0.0
        try:
            reason = self.request.read_text(encoding="utf-8").strip()[:500]
        except OSError:
            reason = ""
        self.request.unlink(missing_ok=True)
        return self.restart(reason)

    def restart(self, reason: str) -> str:
        head = self.git.head()
        self.log("restarting", reason=reason, commit=head)
        self.child.stop()
        self.child.start()
        passed, why = self.smoke()
        if passed:
            self.last_good.parent.mkdir(parents=True, exist_ok=True)
            self.last_good.write_text(head + "\n", encoding="utf-8")
            self.log("live", commit=head)
            return "restarted"
        good = self.last_good.read_text(encoding="utf-8").strip() if self.last_good.exists() else ""
        if not good or good == head:
            self.log("smoke failed, nothing to roll back to", commit=head, why=why)
            return "failed"
        moved, git_says = self.git.checkout(good)
        if not moved:
            self.log("smoke failed, rollback refused", commit=head, to=good, why=why, git=git_says)
            return "failed"
        self.log("rolled back", commit=head, to=good, why=why)
        self.child.stop()
        self.child.start()
        passed, again = self.smoke()
        self.log("live" if passed else "smoke failed after rollback", commit=good,
                 **({} if passed else {"why": again}))
        return "rolled back"

    def run(self, poll: float = POLL_SECONDS) -> None:
        # The first start is checked like any restart, so there is a last good
        # commit before the first request ever comes.
        self.restart("the supervisor started")
        try:
            while True:
                self.tick()
                time.sleep(poll)
        finally:
            self.child.stop()


def default_home(user_home: Path | None = None) -> Path:
    """~/.estate, or ~/.alfred while the data still lives under the old name.
    The same rule as estate/config.py resolve_home; an eval holds them equal."""
    user_home = Path.home() if user_home is None else user_home
    new, old = user_home / ".estate", user_home / ".alfred"
    if not (new / "state.db").exists() and (old / "state.db").exists():
        return old
    return new


OPEN_FILES = 4096   # decision 0193: macOS gives a launched app 256, and the 2026-12-11 startup ran out


def raise_open_files(want: int = OPEN_FILES) -> int:
    """Lift this process's open-file limit (the dashboard child inherits it) to
    `want`, or to the hard limit if that is lower. Returns the soft limit now."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    target = want if hard == resource.RLIM_INFINITY else min(want, hard)
    if soft < target:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
        except (ValueError, OSError):
            return soft
    return resource.getrlimit(resource.RLIMIT_NOFILE)[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", type=Path, required=True, help="the live checkout")
    ap.add_argument("--home", type=Path, default=default_home())
    ap.add_argument("--python", default=sys.executable, help="the venv's python")
    ap.add_argument("--url", default=SMOKE_URL, help="the page the smoke check asks for")
    args = ap.parse_args(argv)
    repo, home = args.repo.expanduser(), args.home.expanduser()
    raise_open_files()
    child = Child([args.python, "-m", "estate", "dashboard"], cwd=repo,
                  env={"ESTATE_HOME": str(home)})
    sup = Supervisor(home, child, Git(repo), smoke=lambda: smoke(args.url))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))   # launchd's stop runs `finally`
    sup.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
