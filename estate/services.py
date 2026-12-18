"""Helper services that start when Alfred needs them and stop when idle
(decision 0034).

Heavy helpers, the cloned voice and the Crawl4AI browser, hold memory while
they wait. With ESTATE_ON_DEMAND=on, Alfred starts one the moment he needs it
and stops it once nobody has used it for `idle_minutes` (30 by default). The
services and their commands are listed in estate/services.toml.

    ensure(name)              start it if it is down, wait until it answers
    warm_in_background(name)  the same, without waiting: call it early to hide
                              the cold start (the phone does, when a call opens)
    reap()                    stop every service idle for too long
    start_reaper(home)        reap() once a minute, in a daemon thread

The last use of each service is the modified time of a small file in
<home>/services/, so the dashboard, `make voice` and any other process share
one idle clock. With the setting off, every function here does nothing and
callers behave as before.

Addresses must be on this Mac (loopback); commands run without a shell.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

CONFIG = Path(__file__).with_name("services.toml")
REPO = Path(__file__).resolve().parent.parent
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
DEFAULT_IDLE_MINUTES = 30
START_TIMEOUT = 90       # seconds to wait for a started service to answer
WARM_TIMEOUT = 120       # loading a model can take this long on a cold disk
REAP_EVERY = 60
# Where docker (OrbStack, Homebrew) lives when the dashboard was started
# without a login shell's PATH.
EXTRA_PATH = ("~/.orbstack/bin", "/opt/homebrew/bin", "/usr/local/bin")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


@dataclass(frozen=True)
class Service:
    name: str
    url: str
    start: str
    stop: str
    warm: str = ""
    idle_minutes: float = DEFAULT_IDLE_MINUTES


def enabled(env=os.environ) -> bool:
    return env.get("ESTATE_ON_DEMAND", "").strip().lower() in {"on", "1", "true", "yes"}


def _loopback(url: str, name: str) -> str:
    if url and urlparse(url).hostname not in LOOPBACK:
        raise ValueError(f"services.toml: {name} must be on this Mac (127.0.0.1), not {url}")
    return url


def load(path: Path = CONFIG) -> dict[str, Service]:
    """The services in services.toml, by name. A service off this Mac is refused."""
    with path.open("rb") as f:
        raw = tomllib.load(f)
    out = {}
    for name, t in raw.items():
        out[name] = Service(name, _loopback(t["url"], name), t["start"], t["stop"],
                            _loopback(t.get("warm", ""), name),
                            float(t.get("idle_minutes", DEFAULT_IDLE_MINUTES)))
    return out


def _home() -> Path:
    from estate.config import resolve_home

    return resolve_home().path


def _stamp(home: Path, name: str) -> Path:
    return home / "services" / f"{name}.last-used"


def touch(name: str, home: Path | None = None, now: float | None = None) -> None:
    """Restart the idle clock of one service."""
    f = _stamp(home or _home(), name)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    if now is not None:
        os.utime(f, (now, now))


def touch_if_enabled(name: str) -> None:
    """touch(name) when on-demand is on; a call that just finished counts as use."""
    if enabled():
        touch(name)


def last_used(name: str, home: Path) -> float | None:
    try:
        return _stamp(home, name).stat().st_mtime
    except FileNotFoundError:
        return None


def is_up(url: str, timeout: float = 2) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except urllib.error.HTTPError as exc:
        exc.close()   # decision 0246: a caught HTTPError holds its socket open
        return exc.code < 500     # it answered; a 401 or 404 still means it is up
    except OSError:
        return False


def _argv(command: str) -> list[str]:
    """A command from services.toml as argv: ~ expanded, and a path like
    scripts/x.sh taken from the repo."""
    argv = [os.path.expanduser(a) for a in shlex.split(command)]
    if "/" in argv[0] and not os.path.isabs(argv[0]):
        argv[0] = str(REPO / argv[0])
    return argv


def run(command: str, log: Path | None = None) -> int:
    """Run a start or stop command and wait for it (a start command returns
    once it has launched the service)."""
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([env.get("PATH", ""), *map(os.path.expanduser, EXTRA_PATH)])
    out = subprocess.DEVNULL
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        out = log.open("ab")
    try:
        return subprocess.run(_argv(command), env=env, stdout=out, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, timeout=START_TIMEOUT,
                              check=False).returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1
    finally:
        if log is not None:
            out.close()


def _post(url: str) -> None:
    req = urllib.request.Request(url, data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=WARM_TIMEOUT):
        pass


def _lock(name: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(name, threading.Lock())


def ensure(name: str, *, services: dict[str, Service] | None = None, home: Path | None = None,
           runner: Callable[[str, Path | None], int] = run,
           probe: Callable[[str], bool] = is_up, warmer: Callable[[str], None] = _post,
           sleep: Callable[[float], None] = time.sleep, timeout: float = START_TIMEOUT) -> bool:
    """Make sure `name` is up, starting it if it is down. True when it answers
    (or when on-demand is off, so the caller goes on as before). Each call
    restarts its idle clock."""
    if services is None:
        if not enabled():
            return True
        services = load()
    svc = services.get(name)
    if svc is None:
        return True
    home = home or _home()
    touch(name, home)
    with _lock(name):
        if probe(svc.url):
            return True
        runner(svc.start, home / "services" / f"{name}.log")
        waited = 0.0
        while not probe(svc.url):
            if waited >= timeout:
                return False
            sleep(0.5)
            waited += 0.5
        if svc.warm:
            try:
                warmer(svc.warm)
            except OSError:
                pass        # the first real request loads the model instead
        touch(name, home)
        return True


def warm_in_background(name: str) -> None:
    """ensure(name) in a daemon thread, so a cold start overlaps other work."""
    if enabled():
        threading.Thread(target=ensure, args=(name,), daemon=True,
                         name=f"warm-{name}").start()


def reap(*, services: dict[str, Service] | None = None, home: Path | None = None,
         now: float | None = None, runner: Callable[[str, Path | None], int] = run,
         probe: Callable[[str], bool] = is_up) -> list[str]:
    """Stop every service unused for its idle_minutes. A service that is up
    but was never used through Alfred starts its idle clock now, so one
    started by hand is stopped too, after the same wait. Returns the names
    stopped."""
    if services is None:
        if not enabled():
            return []
        services = load()
    home = home or _home()
    now = time.time() if now is None else now
    stopped = []
    for name, svc in services.items():
        with _lock(name):
            seen = last_used(name, home)
            if seen is not None and now - seen < svc.idle_minutes * 60:
                continue
            if not probe(svc.url):
                continue
            if seen is None:
                touch(name, home, now)
                continue
            runner(svc.stop, home / "services" / f"{name}.log")
            stopped.append(name)
    return stopped


def start_reaper(home: Path | None = None) -> bool:
    """reap() once a minute in a daemon thread. False (and no thread) when
    on-demand is off."""
    if not enabled():
        return False

    def loop():
        while True:
            time.sleep(REAP_EVERY)
            try:
                reap(home=home)
            except Exception as exc:
                print(f"(on-demand services: {exc})")

    threading.Thread(target=loop, daemon=True, name="services-reaper").start()
    return True
