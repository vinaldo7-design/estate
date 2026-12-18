"""DETERMINISTIC EVAL: `estate backup` (decision 0022).

The archive holds every database whole, WAL rows included, leaves secrets out
unless asked, and the home folder is byte-for-byte the same afterwards.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tarfile
from datetime import datetime
from pathlib import Path

from estate.ops import upkeep

NOW = datetime(2026, 12, 8, 7, 30, 0)
SECRETS = [".env", "credentials.json", "gmail-token.json", "token.json", "mcp-auth/github.json",
           "mcp.json"]


def _snapshot(home: Path) -> dict[str, str]:
    """Every file's hash, but the -shm: SQLite's shared-memory lock index,
    which any reader updates (the dashboard too). It holds no rows."""
    return {p.relative_to(home).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(home.rglob("*")) if p.is_file() and not p.name.endswith("-shm")}


def _seed(tmp_path: Path):
    """A home with a WAL database whose newest rows are not yet checkpointed,
    held open by a writer as the running dashboard would."""
    home = tmp_path / ".estate"
    (home / "mcp-auth").mkdir(parents=True)
    (home / "corpus").mkdir()
    for rel in SECRETS:
        (home / rel).write_text("SECRET-VALUE", encoding="utf-8")
    (home / "SOUL.md").write_text("be dry", encoding="utf-8")
    (home / "corpus" / "2026-12.jsonl").write_text("{}\n", encoding="utf-8")
    writer = sqlite3.connect(home / "state.db")
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("CREATE TABLE facts (x)")
    writer.executemany("INSERT INTO facts VALUES (?)", [(i,) for i in range(50)])
    writer.commit()
    return home, writer


def _rows(db: Path) -> int:
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]


def test_backup_keeps_wal_rows_leaves_secrets_out_and_changes_nothing(tmp_path):
    home, writer = _seed(tmp_path)
    try:
        assert (home / "state.db-wal").exists()
        before = _snapshot(home)
        done = upkeep.backup(home, tmp_path / "backups", now=NOW)
        assert _snapshot(home) == before, "backup changed the home folder"
    finally:
        writer.close()
    archive = Path(done["archive"])
    assert archive.name == "estate-20261208-073000.tar.gz"
    assert archive.stat().st_mode & 0o777 == 0o600
    assert sorted(done["secrets_left_out"]) == sorted(SECRETS)
    out = tmp_path / "out"
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        tar.extractall(out, filter="data")
    assert not any(n.endswith(("-wal", "-shm")) for n in names)
    assert not any(Path(n).name in {".env", "token.json", "gmail-token.json"} for n in names)
    assert (out / ".estate" / "SOUL.md").read_text() == "be dry"
    assert _rows(out / ".estate" / "state.db") == 50
    assert done["databases"] == 1 and done["files"] == 2 and not done["problems"]


def test_a_raw_copy_of_the_same_database_loses_the_wal_rows(tmp_path):
    """The baseline the backup API is chosen over (scripts/demo_seed.py copies
    the folder raw)."""
    home, writer = _seed(tmp_path)
    try:
        shutil.copy2(home / "state.db", tmp_path / "raw.db")
    finally:
        writer.close()
    with sqlite3.connect(tmp_path / "raw.db") as conn:
        tables = conn.execute("SELECT name FROM sqlite_master").fetchall()
    assert tables == [], "the raw copy should hold none of the WAL's rows"


def test_with_secrets_includes_them_and_a_second_run_gets_its_own_name(tmp_path):
    home, writer = _seed(tmp_path)
    writer.close()
    first = upkeep.backup(home, tmp_path / "b", with_secrets=True, now=NOW)
    second = upkeep.backup(home, tmp_path / "b", now=NOW)
    assert first["secrets_left_out"] == [] and first["archive"] != second["archive"]
    with tarfile.open(first["archive"]) as tar:
        assert ".estate/.env" in tar.getnames() and ".estate/mcp-auth/github.json" in tar.getnames()


def test_is_secret_reads_the_path():
    assert upkeep.is_secret(Path(".env.local")) and upkeep.is_secret(Path("google-token.json"))
    assert upkeep.is_secret(Path("mcp-auth/x.json")) and upkeep.is_secret(Path("credentials.json"))
    assert not upkeep.is_secret(Path("state.db")) and not upkeep.is_secret(Path("SOUL.md"))
