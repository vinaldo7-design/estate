"""Upkeep for the owner: `estate doctor` and `estate backup` (decision 0022).

    estate doctor                  one line per check, and what to do when one fails
    estate backup [--with-secrets] the home folder into ~/.estate-backups/*.tar.gz

Nothing here calls a model or writes to the home folder. The doctor reads
names, never values: a key's line says which variables hold something, and the
value is dropped where it is read.
"""

from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

OK, WARN, FAIL, SKIP = "ok", "warn", "FAIL", "skip"
MIN_FREE_BYTES = 1 << 30   # 1 GiB
DB_SUFFIXES = (".db", ".sqlite", ".sqlite3")


@dataclass
class Line:
    status: str
    name: str
    detail: str
    fix: str = ""

    def text(self) -> str:
        tail = f"  -> {self.fix}" if self.fix and self.status in (WARN, FAIL) else ""
        return f"{self.status:<5} {self.name}: {self.detail}{tail}"


def secret_names() -> list[str]:
    """Every variable the integrations registry marks secret, provider keys
    included."""
    from estate.integrations import registry

    names = {f.name for i in registry() for f in i.env if f.secret}
    return sorted(n for n in names if n)


def check_provider(provider: str, env: Mapping[str, str]) -> Line:
    from estate.loop.models import PROVIDERS

    if provider == "claude-plan":
        try:
            from estate.loop.plan_route import available

            ready = bool(available())
        except Exception:  # noqa: BLE001 - a doctor reports, it never raises
            ready = False
        return (Line(OK, "provider", "claude-plan, the Claude Code SDK is available") if ready
                else Line(FAIL, "provider", "claude-plan, and the Claude Code SDK is not available",
                          "sign in with `claude` in a terminal, or set ESTATE_PROVIDER to an API provider"))
    known = PROVIDERS.get(provider)
    if known is None:
        return Line(FAIL, "provider", f"{provider!r} is not a known provider",
                    f"set ESTATE_PROVIDER to one of: {', '.join(sorted(PROVIDERS))}")
    if known.key_env and not (env.get(known.key_env) or "").strip():
        return Line(FAIL, "provider", f"{provider}, and {known.key_env} is not set",
                    f"add {known.key_env}=<your key> to ~/.estate/.env, or run `estate dashboard` and paste it")
    return Line(OK, "provider", f"{provider}, key {known.key_env or 'not needed'} is set"
                if known.key_env else f"{provider}, no key needed")


def check_keys(env: Mapping[str, str], names: list[str]) -> Line:
    present = [n for n in names if (env.get(n) or "").strip()]
    return Line(OK, "keys", ("present: " + ", ".join(present)) if present
                else "no secret variable holds a value")


def databases(home: Path) -> list[Path]:
    """The SQLite files in the home folder and one level down."""
    found = [p for pattern in ("*", "*/*") for p in home.glob(pattern)
             if p.is_file() and p.suffix in DB_SUFFIXES]
    return sorted(found)


def check_database(path: Path, home: Path) -> Line:
    name = f"sqlite {path.relative_to(home).as_posix()}"
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)) as conn:
            rows = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
    except sqlite3.DatabaseError as exc:
        rows = [str(exc)]
    if rows == ["ok"]:
        return Line(OK, name, "integrity ok")
    return Line(FAIL, name, "; ".join(rows[:3]),
                f"stop Alfred, then restore {path.name} from the newest archive in "
                f"~/.estate-backups, or run `sqlite3 {path} .recover`")


def check_disk(home: Path, minimum: int = MIN_FREE_BYTES, usage=shutil.disk_usage) -> Line:
    free = usage(home).free
    detail = f"{free / (1 << 30):.1f} GB free"
    if free < minimum:
        return Line(FAIL, "disk", detail, "free some space: traces and the training record "
                    "grow every turn (estate backup first, then archive old months)")
    return Line(OK, "disk", detail)


def check_port(env: Mapping[str, str]) -> Line:
    raw = env.get("ESTATE_DASHBOARD_PORT") or env.get("PORT") or "7777"
    try:
        port = int(raw)
        if not 0 < port < 65536:
            raise ValueError
    except ValueError:
        return Line(FAIL, "dashboard port", f"{raw!r} is not a port number",
                    "set ESTATE_DASHBOARD_PORT (or PORT) to a number from 1 to 65535, or unset it")
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.settimeout(0.3)
        taken = s.connect_ex(("127.0.0.1", port)) == 0
    return Line(OK, "dashboard port",
                f"{port} answers (the dashboard, if it is running)" if taken
                else f"{port} is free; `estate dashboard` will use it")


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True, timeout=10, check=False).stdout.strip()


def check_workshop(env: Mapping[str, str], git: Callable[..., str] = _git) -> Line:
    raw = (env.get("ESTATE_WORKSHOP_DIR") or "").strip()
    if not raw:
        return Line(SKIP, "workshop", "ESTATE_WORKSHOP_DIR is not set, so /workshop is off")
    root = Path(raw).expanduser()
    if not root.is_dir():
        return Line(FAIL, "workshop", f"{root} does not exist",
                    "create it with `git worktree add <path> -b alfred/<name>`, or fix ESTATE_WORKSHOP_DIR")
    branch = git(root, "branch", "--show-current")
    if not branch:
        return Line(FAIL, "workshop", f"{root} is not on a branch",
                    "check out a branch there: `git -C <path> switch -c alfred/<name>`")
    changed = [x for x in git(root, "status", "--porcelain").splitlines() if x.strip()]
    if changed:
        return Line(WARN, "workshop", f"{root} on {branch}, {len(changed)} uncommitted change(s)",
                    "commit or discard them before the next /workshop turn")
    return Line(OK, "workshop", f"{root} on {branch}, clean")


def doctor(home: Path, provider: str, env: Mapping[str, str] = os.environ,
           names: list[str] | None = None, git: Callable[..., str] = _git) -> list[Line]:
    """Every check, in the order the owner reads them."""
    lines = [check_provider(provider, env),
             check_keys(env, secret_names() if names is None else names)]
    dbs = databases(home)
    lines += [check_database(p, home) for p in dbs] or [
        Line(SKIP, "sqlite", f"no database in {home} yet")]
    lines += [check_disk(home), check_port(env), check_workshop(env, git)]
    return lines


def doctor_main(args: list[str]) -> int:
    from estate.config import load_settings

    settings = load_settings()
    lines = doctor(settings.home, settings.provider)
    print("\n".join(line.text() for line in lines))
    failed = sum(1 for line in lines if line.status == FAIL)
    print(f"\n{len(lines)} checks, {failed} failed." if failed else f"\n{len(lines)} checks, none failed.")
    return 1 if failed else 0


# ---- estate backup -----------------------------------------------------------

BACKUPS = ".estate-backups"
# mcp.json: MCP server entries (treg, Shared Memory) can carry keys in env or headers
SECRET_FILES = frozenset({"credentials.json", "mcp.json"})
SECRET_DIRS = frozenset({"mcp-auth"})
SECRET_WORDS = ("token", "secret", "credential")
SKIP_SUFFIXES = ("-wal", "-shm", "-journal", ".lock")


def is_secret(rel: Path) -> bool:
    """A credential, a .env file or a sign-in token, judged by its path."""
    name = rel.name.lower()
    return (name in SECRET_FILES or name.startswith(".env") or name.endswith((".pem", ".key"))
            or any(word in name for word in SECRET_WORDS)
            or any(part in SECRET_DIRS for part in rel.parts[:-1]))


def _copy_database(src: Path, dest: Path) -> None:
    """SQLite's backup API from a read-only connection: rows still in a WAL
    file are copied, and the source is never checkpointed or written."""
    with closing(sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=10)) as source, \
            closing(sqlite3.connect(dest)) as target:
        source.backup(target)


def backup(home: Path, dest_dir: Path | None = None, with_secrets: bool = False,
           now: datetime | None = None) -> dict:
    """Write `home` into <dest_dir>/estate-YYYYMMDD-HHMMSS.tar.gz. Returns the
    archive, what went in, the secrets left out and anything that failed."""
    home = Path(home)
    dest_dir = Path.home() / BACKUPS if dest_dir is None else Path(dest_dir)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    archive = dest_dir / f"estate-{stamp}.tar.gz"
    n = 1
    while archive.exists():
        n += 1
        archive = dest_dir / f"estate-{stamp}-{n}.tar.gz"
    out = {"archive": str(archive), "files": 0, "databases": 0, "secrets_left_out": [], "problems": []}
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / home.name
        for path in sorted(home.rglob("*")):
            rel = path.relative_to(home)
            if not path.is_file() or path.is_symlink() or path.name.endswith(SKIP_SUFFIXES):
                continue
            if dest_dir.resolve().is_relative_to(home.resolve()) and \
                    path.resolve().is_relative_to(dest_dir.resolve()):
                continue
            if not with_secrets and is_secret(rel):
                out["secrets_left_out"].append(rel.as_posix())
                continue
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix in DB_SUFFIXES:
                try:
                    _copy_database(path, target)
                    out["databases"] += 1
                    continue
                except sqlite3.DatabaseError as exc:
                    out["problems"].append(f"{rel.as_posix()}: {exc}; copied as a plain file")
            shutil.copy2(path, target)
            out["files"] += 1
        dest_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        # created 0600 from the first byte, so no other user can read it
        fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            tar.add(stage, arcname=home.name)
    return out


def backup_main(args: list[str]) -> int:
    from estate.config import load_settings

    if any(a not in ("--with-secrets",) for a in args):
        print("usage: estate backup [--with-secrets]")
        return 2
    done = backup(load_settings().home, with_secrets="--with-secrets" in args)
    print(f"Wrote {done['archive']}: {done['databases']} databases, {done['files']} other files.")
    if done["secrets_left_out"]:
        print("Left out (pass --with-secrets to include them): " + ", ".join(done["secrets_left_out"]))
    for problem in done["problems"]:
        print("Problem: " + problem)
    return 1 if done["problems"] else 0


if __name__ == "__main__":
    sys.exit(doctor_main(sys.argv[1:]))
