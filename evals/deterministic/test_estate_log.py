"""Decision 0215: the Estate log's rules, offline, in tmp_path homes."""

import json
import sqlite3
from pathlib import Path

import pytest

from estate.runtime import estate_log as log


def test_a_row_cannot_be_changed_or_deleted(tmp_path):
    row = log.append(tmp_path, "fox", "build", "built a thing")
    conn = log.connect(tmp_path)
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        conn.execute("UPDATE estate_log SET summary = 'x' WHERE id = ?", (row,))
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        conn.execute("DELETE FROM estate_log WHERE id = ?", (row,))
    conn.close()
    assert log.stream(tmp_path, "owner")[0]["summary"] == "built a thing"


def test_superseding_marks_the_old_row_replaced(tmp_path):
    old = log.append(tmp_path, "fox", "fact", "the port is 1")
    new = log.supersede(tmp_path, old, "fox", "fact", "the port is 2")
    assert [r["id"] for r in log.read(tmp_path, "alfred")] == [new]
    rows = {r["id"]: r for r in log.stream(tmp_path, "fox")}
    assert rows[old]["replaced_by"] == new and rows[new]["replaced_by"] is None


def test_donna_never_reads_a_private_row(tmp_path):
    log.append(tmp_path, "fox", "fact", "public one")
    log.append(tmp_path, "fox", "fact", "private one", visibility="private")
    log.append(tmp_path, "alfred", "fact", "from mail", source="mail", visibility="public")
    rows = log.read(tmp_path, "oracle")
    assert [r["summary"] for r in rows] == ["public one"]
    assert all(r["visibility"] == "public" for r in rows)
    with pytest.raises(PermissionError):
        log.stream(tmp_path, "oracle")
    assert len(log.stream(tmp_path, "owner")) == 3


def test_private_sources_are_private_by_default(tmp_path):
    for source in log.PRIVATE_SOURCES:
        log.append(tmp_path, "alfred", "fact", f"from {source}", source=source)
    assert {r["visibility"] for r in log.stream(tmp_path, "owner")} == {"private"}


def test_raw_stream_only_for_allowed_agents(tmp_path):
    log.append(tmp_path, "fox", "build", "x")
    for agent in ("alfred", "oracle"):
        with pytest.raises(PermissionError):
            log.stream(tmp_path, agent)
    for agent in log.RAW_READERS:
        assert len(log.stream(tmp_path, agent)) == 1
    with pytest.raises(ValueError):
        log.read(tmp_path, "nobody")


def _fake_repo(root: Path) -> Path:
    (root / "docs" / "journal").mkdir(parents=True)
    (root / "docs" / "decisions").mkdir()
    (root / "docs" / "journal" / "a.json").write_text(json.dumps(
        {"date": "2026-12-01", "changed": "Did a thing. Then more.", "branch": "b",
         "relates_to": ["x.py"]}))
    (root / "docs" / "journal" / "bad.json").write_text("{not json")
    (root / "docs" / "PORT_LOG.md").write_text(
        "## First 2026-11-09\n\n| A | B |\n|---|---|\n| `x` | y |\n| z | w |\n\n"
        "## Second\n\n| C | D |\n|---|---|\n| 1 | 2 |\n")
    (root / "docs" / "decisions" / "0001-x.md").write_text(
        "# 0001: A choice\n\nDate: 2026-12-02. Written by Fox.\n")
    return root


def test_import_twice_adds_nothing(tmp_path):
    repo = _fake_repo(tmp_path / "repo")
    home = tmp_path / "home"
    home.mkdir()
    first = log.import_docs(home, repo)
    assert first == {"journal": 1, "port_log": 3, "decisions": 1}
    total = len(log.stream(home, "owner"))
    assert log.import_docs(home, repo) == {"journal": 0, "port_log": 0, "decisions": 0}
    rows = log.stream(home, "owner")
    assert len(rows) == total == 5
    by_source = {r["source"] + r["kind"]: r for r in rows}
    assert by_source["journalbuild"]["summary"] == "Did a thing."
    assert any(r["agent"] == "fox" and r["summary"] == "0001: A choice" for r in rows)


def test_import_reads_the_real_docs(tmp_path):
    repo = Path(__file__).parents[2]
    log.import_docs(tmp_path, repo)
    total = len(log.stream(tmp_path, "owner", limit=100000))
    assert total > 0
    assert log.import_docs(tmp_path, repo) == {"journal": 0, "port_log": 0, "decisions": 0}
    assert len(log.stream(tmp_path, "owner", limit=100000)) == total


def test_bad_agent_or_kind_is_refused(tmp_path):
    for bad in ({"agent": "nobody"}, {"kind": "gossip"}, {"summary": "  "},
                {"source": "rumour"}, {"visibility": "secret"}, {"supersedes": 99}):
        args = {"agent": "fox", "kind": "build", "summary": "ok", **bad}
        with pytest.raises(ValueError):
            log.append(tmp_path, **args)
    assert log.stream(tmp_path, "owner") == []


def test_record_never_raises(tmp_path):
    assert log.record(tmp_path, "nobody", "build", "x") is None
    assert log.record(tmp_path / "missing" / "dir", "fox", "build", "x") is None
    assert isinstance(log.record(tmp_path, "fox", "build", "  a \n b  "), int)
    assert log.stream(tmp_path, "owner")[0]["summary"] == "a b"
    assert log.summarise([]) == "The Estate log is empty."
    assert "fox build: a b" in log.summarise(log.stream(tmp_path, "owner"))


def test_origin_is_idempotent(tmp_path):
    assert log.append(tmp_path, "fox", "build", "x", origin="k:1") is not None
    assert log.append(tmp_path, "fox", "build", "x", origin="k:1") is None
    assert len(log.stream(tmp_path, "owner")) == 1
    view = log.rows_for_view(tmp_path)
    assert view["counts"] == {"fox": 1} and view["agents"] == log.AGENTS
