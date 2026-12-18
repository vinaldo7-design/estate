"""The Overview page's data (decision 0091): estate/ops/rooms.payload.

Every field is proved on made-up fixture homes: the thirteen rooms in their
order and groups, who is in each, each room's facts, today's visits and
seconds counted from the trace, the estate as /api/command sends it, today
in figures, and that an empty home answers with nothing made up and is left
as it was found.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.db import connect
from estate.ops import command, rooms
from estate.runtime import approvals, jobs, ship

KEYS = {"now", "estate", "rooms", "today"}
ROOM_KEYS = {"name", "group", "who", "facts", "visits", "seconds"}
TODAY_KEYS = {"turns", "jobs", "asked", "up_since", "records"}
ORDER = [("Briefing room", "alfred"), ("Office", "alfred"), ("Sorting room", "alfred"),
         ("Strongroom", "alfred"), ("Job board", "corridor"), ("Logbook", "corridor"),
         ("Your in-tray", "corridor"), ("Master switch", "corridor"), ("Drafting room", "fox"),
         ("Workshop", "fox"), ("Workshop copy", "fox"), ("Inspection bay", "fox"),
         ("Reference room", "fox")]
# Local noon today: approvals.db stamps its rows with the real clock, so the
# fixture's day must be the real one.
NOW = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)


def _at(minutes: float = 0, days: float = 0) -> str:
    """An ISO time that long before NOW."""
    return (NOW - timedelta(days=days, minutes=minutes)).isoformat(timespec="milliseconds")


def _trace(home: Path, *events) -> None:
    path = home / "traces" / (datetime.now().strftime("%Y-%m-%d") + ".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(e) + "\n" for e in events))


def _turn(turn_id: str, agent: str, begun: datetime, steps: list[tuple[float, dict]],
          end: float | None) -> list[dict]:
    """A made-up turn: turn_start at `begun`, each step at its offset in
    seconds, and a turn_end at `end` seconds unless it is still open."""
    def line(seconds: float, **more) -> dict:
        ts = (begun + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")
        return {"turn_id": turn_id, "agent": agent, "ts": ts, **more}

    out = [line(0, type="turn_start", user_message="A made-up question about the garden.")]
    out += [line(s, **step) for s, step in steps]
    if end is not None:
        out.append(line(end, type="turn_end", reply="A made-up answer."))
    return out


# The walk the decision names: Front door, Briefing room, Strongroom, Office.
WALK = [(2, {"type": "skill_match"}), (5, {"type": "gate"}), (7, {"type": "memory_injected"}),
        (10, {"type": "llm", "kind": "loop", "model": "made-up-model"})]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """command.payload, read here to compare the estate, probes no real voice service."""
    monkeypatch.delenv("ESTATE_SCHEDULER", raising=False)
    monkeypatch.setattr(command, "_voice", lambda: None)


def _by_name(out: dict) -> dict[str, dict]:
    return {r["name"]: r for r in out["rooms"]}


def _facts(out: dict, name: str) -> list[tuple[str, str]]:
    return [(f["k"], f["v"]) for f in _by_name(out)[name]["facts"]]


# ---------------------------------------------------------------------------
# An empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_gives_thirteen_rooms_and_writes_nothing(tmp_path):
    out = rooms.payload(tmp_path, now=NOW)
    assert set(out) == KEYS
    assert out["now"] == NOW.isoformat(timespec="seconds")
    assert [(r["name"], r["group"]) for r in out["rooms"]] == ORDER
    assert [(r["name"], r["group"]) for r in out["rooms"]] == list(rooms.ROOMS)
    assert all(set(r) == ROOM_KEYS for r in out["rooms"])
    assert all(r["facts"] == [] for r in out["rooms"])
    assert all(r["visits"] is None and r["seconds"] is None for r in out["rooms"])
    assert out["today"] is None
    assert out["estate"] == command.payload(tmp_path, now=NOW)["estate"]
    assert list(tmp_path.iterdir()) == []


def test_the_room_names_are_the_command_names():
    names = [name for name, _ in rooms.ROOMS]
    for name in (command.BRIEFING, command.OFFICE, command.SORTING, command.STRONGROOM,
                 command.IN_TRAY, command.MASTER_SWITCH, command.DRAFTING, command.WORKSHOP,
                 command.INSPECTION, command.LIBRARY):
        assert name in names
    assert (rooms.JOB_BOARD, rooms.LOGBOOK, rooms.WORKSHOP_COPY) == (
        "Job board", "Logbook", "Workshop copy")


def test_started_alone_gives_today_with_only_up_since(tmp_path):
    started = datetime(2026, 12, 11, 7, 30, tzinfo=UTC)
    today = rooms.payload(tmp_path, now=NOW, started=started)["today"]
    assert today == {"turns": None, "jobs": None, "asked": None,
                     "up_since": "2026-12-11T07:30:00+00:00", "records": None}
    naive = rooms.payload(tmp_path, now=NOW, started=datetime(2026, 12, 11, 7, 30))["today"]
    assert naive["up_since"] == "2026-12-11T07:30:00+00:00"
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# Visits and seconds
# ---------------------------------------------------------------------------

def test_a_walk_through_four_rooms_gives_visits_and_seconds(tmp_path):
    _trace(tmp_path, *_turn("t_walk", "alfred", NOW - timedelta(hours=1), WALK, end=30))
    out = rooms.payload(tmp_path, now=NOW)
    found = {r["name"]: (r["visits"], r["seconds"]) for r in out["rooms"]}
    assert found["Briefing room"] == (1, 3.0)
    assert found["Strongroom"] == (1, 5.0)       # two steps in a row are one visit
    assert found["Office"] == (1, 20.0)          # the last run ends at the turn's last step
    for name in ("Sorting room", "Master switch", "Drafting room", "Workshop", "Inspection bay",
                 "Reference room"):
        assert found[name] == (0, 0.0)
    for name in ("Job board", "Logbook", "Workshop copy"):
        assert found[name] == (None, None)
    assert found["Your in-tray"] == (0, None)


def test_visits_add_up_over_today_turns_only(tmp_path):
    begun = NOW - timedelta(hours=2)
    back = [(2, {"type": "gate"}), (4, {"type": "llm", "kind": "loop"}), (6, {"type": "gate"}),
            (9, {"type": "tool", "tool": "save_note", "args": {}})]
    _trace(tmp_path,
           *_turn("t_one", "alfred", begun, WALK, end=30),
           *_turn("t_two", "alfred", begun + timedelta(minutes=5), back, end=12),
           *_turn("t_old", "alfred", NOW - timedelta(days=2), WALK, end=30))
    found = {r["name"]: (r["visits"], r["seconds"]) for r in rooms.payload(tmp_path, now=NOW)["rooms"]}
    # t_one: Strongroom 5s; t_two: 2s then 6s (gate and save_note are one run)
    assert found["Strongroom"] == (3, 13.0)
    # t_one: 20s; t_two: 2s, then the turn_end alone, which is its last step
    assert found["Office"] == (3, 22.0)
    assert found["Briefing room"] == (1, 3.0)


def test_an_unreadable_time_is_not_shown_as_zero(tmp_path):
    lines = _turn("t_bad", "alfred", NOW - timedelta(hours=1), WALK, end=30)
    lines[2]["ts"] = "not a time"      # the gate step, first of the Strongroom run
    _trace(tmp_path, *lines)
    found = {r["name"]: (r["visits"], r["seconds"]) for r in rooms.payload(tmp_path, now=NOW)["rooms"]}
    # neither visit has a time that can be read, so the page shows none for them
    assert found["Strongroom"] == (1, None)
    assert found["Briefing room"] == (1, None)
    assert found["Office"] == (1, 20.0)


def test_fox_steps_land_in_his_rooms(tmp_path):
    steps = [(10, {"type": "tool", "tool": "build_slices", "args": {}}),
             (40, {"type": "tool", "tool": "Edit", "args": {"file_path": "estate/made_up.py"}}),
             (100, {"type": "tool", "tool": "Bash", "args": {"command": "make eval-changed"}}),
             (130, {"type": "tool", "tool": "Read", "args": {"file_path": "lessons/made_up.md"}}),
             (150, {"type": "tool", "tool": ship.MERGE_TOOL, "args": {}})]
    _trace(tmp_path, *_turn("t_fox", "fox", NOW - timedelta(hours=1), steps, end=160))
    found = {r["name"]: (r["visits"], r["seconds"]) for r in rooms.payload(tmp_path, now=NOW)["rooms"]}
    assert found["Drafting room"] == (1, 30.0)
    # the Edit, then the turn_end at his desk, which is the turn's last step
    assert found["Workshop"] == (2, 60.0)
    assert found["Inspection bay"] == (1, 30.0)
    assert found["Reference room"] == (1, 20.0)
    assert found["Master switch"] == (1, 10.0)
    assert found["Workshop copy"] == (None, None)


def test_the_in_tray_visits_are_the_approvals_asked(tmp_path):
    steps = [(3, {"type": "approval_queued", "id": 1, "tool": "send_mail"}),
             (4, {"type": "approval_queued", "id": 2, "tool": "send_mail"})]
    _trace(tmp_path, *_turn("t_ask", "alfred", NOW - timedelta(hours=1), steps, end=8))
    out = rooms.payload(tmp_path, now=NOW)
    tray = _by_name(out)["Your in-tray"]
    assert (tray["visits"], tray["seconds"]) == (2, None)
    assert out["today"]["turns"] == 1


# ---------------------------------------------------------------------------
# Who is in each room
# ---------------------------------------------------------------------------

def test_who_is_in_each_room_follows_the_estate(tmp_path):
    _trace(tmp_path, *_turn("t_open", "alfred", NOW - timedelta(minutes=1),
                            [(2, {"type": "skill_match"}), (5, {"type": "gate"})], end=None))
    out = rooms.payload(tmp_path, now=NOW)
    who = {r["name"]: r["who"] for r in out["rooms"]}
    assert who["Strongroom"] == ["alfred"]
    assert who["Workshop"] == ["fox"]
    assert all(w == [] for n, w in who.items() if n not in ("Strongroom", "Workshop"))
    assert out["estate"] == command.payload(tmp_path, now=NOW)["estate"]
    assert _facts(out, "Office")[-1] == ("Now", "remembering")


def test_both_agents_at_home_share_nothing(tmp_path):
    out = rooms.payload(tmp_path, now=NOW)
    who = {r["name"]: r["who"] for r in out["rooms"]}
    assert who["Office"] == ["alfred"] and who["Workshop"] == ["fox"]
    assert _facts(out, "Workshop") == []


def test_fox_busy_keeps_his_long_turn_active(tmp_path):
    steps = [(5, {"type": "tool", "tool": "Bash", "args": {"command": "pytest evals"}})]
    _trace(tmp_path, *_turn("t_long", "fox", NOW - timedelta(minutes=40), steps, end=None))
    idle = _by_name(rooms.payload(tmp_path, now=NOW))
    assert idle["Workshop"]["who"] == ["fox"] and idle["Inspection bay"]["who"] == []
    busy = rooms.payload(tmp_path, now=NOW, fox_busy=True)
    assert _by_name(busy)["Inspection bay"]["who"] == ["fox"]
    assert _facts(busy, "Workshop") == [("Now", "testing")]
    assert busy["estate"] == command.payload(tmp_path, now=NOW, fox_busy=True)["estate"]


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------

@pytest.fixture
def full_home(tmp_path):
    conn = connect(tmp_path)
    for n in range(1234):
        conn.execute("INSERT INTO facts (subject, content) VALUES (?, ?)", ("garden", f"made-up {n}"))
    for consolidated in (0, 0, 0, 1):
        conn.execute("INSERT INTO chat_log (role, content, consolidated) VALUES ('user', 'x', ?)",
                     (consolidated,))
    made = [jobs.create(conn, "A made-up drafted job", status=jobs.DRAFTED, model=jobs.OPUS),
            jobs.create(conn, "A made-up queued job", model=jobs.OPUS),
            jobs.create(conn, "Another made-up queued job", model=jobs.OPUS),
            jobs.create(conn, "An old made-up job", model=jobs.OPUS)]
    conn.execute("UPDATE jobs SET created_at = ? WHERE id = ?", (_at(days=3), made[-1]))
    conn.execute("UPDATE jobs SET created_at = ? WHERE id != ?", (_at(minutes=30), made[-1]))
    conn.commit()
    conn.close()
    store = approvals.Store(tmp_path)
    store.queue("send_mail", {"to": "made-up@example.invalid"}, said="A made-up mail.")
    merged = store.queue(ship.MERGE_TOOL, {"pr": 7, "job": made[0]}, said="Merge PR 7")
    declined = store.queue(ship.MERGE_TOOL, {"pr": 8, "job": made[1]}, said="Merge PR 8")
    old = store.queue(ship.MERGE_TOOL, {"pr": 6, "job": made[2]}, said="Merge PR 6")
    with sqlite3.connect(tmp_path / approvals.FILE) as db:
        db.execute("UPDATE requests SET status = 'approved', decided_at = ? WHERE id = ?",
                   (_at(minutes=10), merged))
        db.execute("UPDATE requests SET status = 'declined', decided_at = ? WHERE id = ?",
                   (_at(minutes=10), declined))
        db.execute("UPDATE requests SET status = 'approved', decided_at = ?, created_at = ? "
                   "WHERE id = ?", (_at(days=2), _at(days=2), old))
    db.close()
    (tmp_path / "self").mkdir()
    with sqlite3.connect(tmp_path / "self" / "self.db") as db:
        db.execute("CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT, status TEXT, jobs TEXT)")
        db.executemany("INSERT INTO skills (name, status) VALUES (?, ?)",
                       [("made-up-a", "trial"), ("made-up-b", "kept"), ("made-up-c", "")])
        db.execute("CREATE TABLE lessons (id INTEGER PRIMARY KEY, status TEXT, jobs TEXT)")
        db.executemany("INSERT INTO lessons (status) VALUES (?)", [("candidate",)] * 5)
        db.execute("CREATE TABLE eval_runs (id INTEGER PRIMARY KEY, suite TEXT, passed INTEGER)")
        db.execute("INSERT INTO eval_runs (suite, passed) VALUES ('regression', 2048)")
    db.close()
    _trace(tmp_path,
           *_turn("t_a", "alfred", NOW - timedelta(hours=1), WALK, end=30),
           *_turn("t_b", "alfred", NOW - timedelta(minutes=50), WALK, end=20),
           *_turn("t_c", "alfred", NOW - timedelta(minutes=45), WALK, end=None),
           *_turn("t_f", "fox", NOW - timedelta(minutes=40), [], end=5),
           *_turn("t_y", "alfred", NOW - timedelta(days=1), WALK, end=30))
    return tmp_path


def test_each_room_shows_its_real_facts(full_home):
    out = rooms.payload(full_home, now=NOW)
    assert _facts(out, "Briefing room") == []
    assert _facts(out, "Office") == [("Replies today", "2")]     # t_c is still open
    assert _facts(out, "Sorting room") == [("Waiting", "3 lines")]
    assert _facts(out, "Strongroom") == [("Facts kept", "1,234")]
    assert _facts(out, "Job board") == [("Jobs today", "3")]
    assert _facts(out, "Logbook") == [("Turns today", "4")]
    assert _facts(out, "Your in-tray") == [("Waiting", "1")]
    assert _facts(out, "Master switch") == [("Merges today", "1")]
    assert _facts(out, "Drafting room") == [("Drafted", "1"), ("Queued", "3")]
    assert _facts(out, "Workshop") == []
    assert _facts(out, "Workshop copy") == []
    assert _facts(out, "Inspection bay") == [("Tests passing", "2,048")]
    assert _facts(out, "Reference room") == [("Recipes", "2"), ("Lessons", "5")]
    assert all(len(r["facts"]) <= rooms.FACTS_MAX for r in out["rooms"])
    assert all(set(f) == {"k", "v"} and isinstance(f["v"], str)
               for r in out["rooms"] for f in r["facts"])


def test_today_in_figures(full_home):
    started = NOW - timedelta(hours=5)
    today = rooms.payload(full_home, now=NOW, started=started)["today"]
    assert set(today) == TODAY_KEYS
    assert today["turns"] == 4
    assert today["jobs"] == 3
    assert today["asked"] == 3
    assert today["up_since"] == started.isoformat(timespec="seconds")
    with sqlite3.connect(full_home / "state.db") as db:
        tables = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    db.close()
    assert today["records"] == {"tables": tables, "bytes": (full_home / "state.db").stat().st_size}
    assert tables > 0


def test_reading_a_full_home_changes_no_file(full_home):
    def snapshot():
        return {p: p.read_bytes() for p in sorted(full_home.rglob("*")) if p.is_file()}

    before = snapshot()
    out = rooms.payload(full_home, now=NOW, started=NOW)
    after = snapshot()
    assert {p: after.get(p) for p in before} == before
    # SQLite may leave its own -shm or -wal beside a WAL database it read; nothing else is new
    new = {p.name for p in set(after) - set(before)}
    assert all(name.endswith(("-shm", "-wal")) for name in new), new
    assert json.loads(json.dumps(out))["rooms"][0]["name"] == "Briefing room"


def test_a_trace_without_stores_gives_only_trace_facts(tmp_path):
    _trace(tmp_path, *_turn("t_a", "alfred", NOW - timedelta(hours=1), WALK, end=30))
    out = rooms.payload(tmp_path, now=NOW)
    with_facts = {r["name"]: _facts(out, r["name"]) for r in out["rooms"] if r["facts"]}
    assert with_facts == {"Office": [("Replies today", "1")], "Logbook": [("Turns today", "1")]}
    assert out["today"] == {"turns": 1, "jobs": None, "asked": None, "up_since": None,
                            "records": None}


def test_a_state_db_with_no_tables_gives_no_counts(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("CREATE TABLE made_up (x)")
    db.close()
    out = rooms.payload(tmp_path, now=NOW)
    assert all(r["facts"] == [] for r in out["rooms"])
    assert out["today"]["records"]["tables"] == 1
    assert out["today"]["jobs"] is None and out["today"]["turns"] is None


def test_a_failing_reader_never_raises(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(command, "_turns", broken)
    monkeypatch.setattr(command, "_estate", broken)
    _trace(tmp_path, *_turn("t_a", "alfred", NOW - timedelta(hours=1), WALK, end=30))
    out = rooms.payload(tmp_path, now=NOW)
    assert out["estate"] is None
    assert [(r["name"], r["group"]) for r in out["rooms"]] == ORDER
    assert all(r["who"] == [] for r in out["rooms"])
