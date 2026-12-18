"""The Memory page's data (decision 0092): estate/ops/memorybook.payload.

Every panel of GET /api/memorybook is proved on a made-up home: the store
sizes as the Graph page counts them, the entries of each store and the search
over them, the picked entry with its source and history, the set-aside pile
and what needs the owner's word, the facts kept each day, where facts come
from, what was used this week, the newest sorting from a made-up trace, and
that an empty home answers with null panels and is left as it was found.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.db import connect
from estate.memory.semantic.store import SqliteFactStore
from estate.ops import memory_health, memorybook, wiring
from estate.runtime import selfmem

# The top-level keys of the answer's shape in decision 0092.
KEYS = {"now", "stores", "kept", "unused_30d", "events", "store", "q", "entries", "entry",
        "sorting", "sources", "used_week", "needs"}
ENTRY_KEYS = {"id", "store", "title", "text", "quote", "said_at", "said_where", "said_by",
              "source", "learnt", "uses", "last_used", "sure", "history", "jobs", "can"}
ROW_KEYS = {"id", "title", "text", "uses", "last_used", "when"}
# A fixed local noon, so today does not move under the test.
NOW = datetime(2026, 12, 11, 12, 0).astimezone()


def _at(days: float = 0, hours: float = 0) -> datetime:
    return NOW - timedelta(days=days, hours=hours)


def _sql_time(when: datetime) -> str:
    """A time as SQLite's datetime('now') writes it: naive UTC."""
    return when.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def _fact(conn, subject: str, content: str, learnt: datetime, *, used: int = 0,
          last_used: datetime | None = None, said_where: str = "", quote: str = "",
          said_by: str = "", valid_to: datetime | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO facts (subject, content, source, learnt_at, valid_from, used, last_used, "
        "said_where, quote, said_at, said_by, valid_to) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (subject, content, "user", _sql_time(learnt), _sql_time(learnt), used,
         _sql_time(last_used) if last_used else None, said_where, quote,
         _sql_time(learnt) if quote else "", said_by, _sql_time(valid_to) if valid_to else None))
    conn.commit()
    return int(cur.lastrowid)


def _self_db(home: Path) -> None:
    """self.db with the real schema and made-up rows: a candidate lesson, a
    confirmed one, a retired one, a recipe and a self-skill."""
    (home / "self").mkdir(exist_ok=True)
    with sqlite3.connect(home / "self" / "self.db") as db:
        db.executescript(selfmem.SCHEMA)
        made = _iso(_at(days=2))
        db.executemany(
            "INSERT INTO lessons (text, evidence, source, confidence, status, created_at, updated_at, "
            "jobs) VALUES (?,?,?,?,?,?,?,?)",
            [("A made-up candidate lesson.", "Job 4 made-up evidence.", "test_result", 0.6,
              "candidate", _iso(_at(days=3)), made, "[4]"),
             ("A made-up confirmed lesson.", "The owner said a made-up thing.", "owner_words", 0.9,
              "confirmed", _iso(_at(days=2)), made, "[]"),
             ("A made-up retired lesson.", "Made-up old evidence.", "review", 0.3,
              "retired", _iso(_at(days=1)), made, "[]")])
        db.executemany(
            "INSERT INTO skills (name, when_to_use, steps, evidence, created_at, status, jobs) "
            "VALUES (?,?,?,?,?,?,?)",
            [("made-up-recipe", "Use when a made-up build.", "[]", "Job 7 made up.", made,
              "trial", "[7]"),
             ("made-up-self-skill", "Not a recipe.", "[]", "made up", made, "", "[]")])
    db.close()


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs" / "decisions").mkdir(parents=True)
    (repo / "docs" / "journal").mkdir(parents=True)
    (repo / "docs" / "decisions" / "0001-made-up.md").write_text(
        "# 0001: A made-up choice\n\nFrame.\n\n## Chosen\n\nThe made-up option.\n\n## Why\n\nMade up.\n",
        encoding="utf-8")
    (repo / "docs" / "decisions" / "0002-made-up.md").write_text("# 0002: Another made-up choice\n",
                                                                 encoding="utf-8")
    (repo / "docs" / "decisions" / "README.md").write_text("# Not a decision\n", encoding="utf-8")
    (repo / "docs" / "journal" / "2026-12-10-made-up.json").write_text(json.dumps(
        {"date": "2026-12-10", "asked": "A made-up ask.", "changed": "A made-up change."}),
        encoding="utf-8")
    return repo


def _trace(home: Path, *events, name: str = "made-up-day.jsonl") -> None:
    """A trace file of made-up events. The trace reader caches by path, so a
    second trace in one test takes a new name."""
    path = home / "traces" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


@pytest.fixture
def home(tmp_path):
    """A made-up home: facts open and closed, waiting facts, events, chat
    rows, a profile, a skill, self.db and a made-up repository."""
    home = tmp_path / "home"
    home.mkdir()
    conn = connect(home)
    blue = _fact(conn, "widget", "The made-up widget is blue.", _at(days=1), used=3,
                 last_used=_at(days=1), said_where="chat", quote="My widget is blue.", said_by="owner")
    small = _fact(conn, "gadget", "The made-up gadget is small.", _at(days=3), used=5,
                  last_used=_at(days=8), said_where="chat")
    _fact(conn, "lamp", "The made-up lamp is old.", _at(days=40))
    _fact(conn, "widget", "The made-up widget was red.", _at(days=2), valid_to=_at(days=1))
    _fact(conn, "kettle", "The made-up kettle is loud.", _at(hours=2), used=1,
          last_used=_at(hours=1), said_where="mail")
    conn.executemany(
        "INSERT INTO pending_facts (subject, content, reason, contradicts, status, created_at, quote, "
        "said_where) VALUES (?,?,?,?,?,?,?,?)",
        [("gadget", "The made-up gadget is large.", "contradicts a kept fact", small, "waiting",
          _sql_time(_at(days=1)), "My gadget is large.", "chat"),
         ("lamp", "The made-up lamp is new.", "made up", None, "rejected", _sql_time(_at(days=1)),
          "", "")])
    conn.executemany("INSERT INTO episodes (happened_at, summary, channel) VALUES (?,?,?)",
                     [("2026-12-01", "A made-up morning.", "cli"),
                      ("2026-12-10", "A made-up afternoon.", "phone")])
    conn.executemany("INSERT INTO chat_log (role, content, consolidated) VALUES (?,?,?)",
                     [("user", "made up", 0), ("assistant", "made up", 0), ("user", "made up", 1)])
    conn.commit()
    conn.close()
    (home / wiring.PROFILE).write_text("A made-up owner.\n", encoding="utf-8")
    skill = home / "skills" / "made-up-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: made-up-skill\ndescription: Use when a made-up thing.\n---\nDo it.\n",
                     encoding="utf-8")
    _self_db(home)
    return home, _repo(tmp_path), {"blue": blue, "small": small}


def _ask(home, **kwargs) -> dict:
    home, repo, _ = home
    return memorybook.payload(home, now=NOW, repo=repo, **kwargs)


# ---------------------------------------------------------------------------
# An empty home
# ---------------------------------------------------------------------------

def test_the_payload_has_every_panel_on_an_empty_home_and_writes_nothing(tmp_path):
    out = memorybook.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert set(out) == KEYS
    assert out["now"] == NOW.isoformat(timespec="seconds")
    assert out["store"] == "facts" and out["q"] == ""
    assert [s["key"] for s in out["stores"]["alfred"]] == ["who", "facts", "events", "skills"]
    assert [s["key"] for s in out["stores"]["fox"]] == ["lessons", "recipes", "decisions", "journal"]
    assert all(s["count"] is None for s in out["stores"]["alfred"] + out["stores"]["fox"])
    assert out["stores"]["aside"] == {"key": "aside", "label": "Set aside", "count": None}
    for panel in ("kept", "unused_30d", "events", "entries", "entry", "sorting", "sources",
                  "used_week", "needs"):
        assert out[panel] is None, panel
    assert list(tmp_path.iterdir()) == []
    assert json.loads(json.dumps(out)) == out


# ---------------------------------------------------------------------------
# The stores
# ---------------------------------------------------------------------------

def test_the_store_counts_are_the_graph_page_own(home):
    out = _ask(home)
    sizes = wiring._stores(home[0], home[1])
    assert {s["key"]: s["count"] for s in out["stores"]["alfred"]} == sizes["alfred"]
    assert {s["key"]: s["count"] for s in out["stores"]["fox"]} == sizes["fox"]
    assert sizes["alfred"]["facts"] == 4 and sizes["fox"]["lessons"] == 3
    assert [s["label"] for s in out["stores"]["alfred"]] == ["Who you are", "Facts", "Events", "Skills"]
    assert [s["label"] for s in out["stores"]["fox"]] == ["Lessons", "Recipes", "Decisions", "Journal"]
    assert out["stores"]["aside"]["count"] == 1


def test_events_count_with_the_first_and_last(home):
    assert _ask(home)["events"] == {"count": 2, "first": "2026-12-01", "last": "2026-12-10"}


# ---------------------------------------------------------------------------
# The entries
# ---------------------------------------------------------------------------

def test_facts_list_open_facts_newest_first_with_uses_and_last_used(home):
    entries = _ask(home)["entries"]
    assert entries["total"] == 4
    rows = entries["rows"]
    assert all(set(r) == ROW_KEYS for r in rows)
    assert [r["title"] for r in rows] == ["kettle", "widget", "gadget", "lamp"]
    blue = rows[1]
    assert blue["id"] == f"facts:{home[2]['blue']}"
    assert blue["text"] == "The made-up widget is blue."
    assert blue["uses"] == 3 and blue["last_used"] == _sql_time(_at(days=1))
    assert "The made-up widget was red." not in [r["text"] for r in rows]


def test_q_filters_title_and_text_without_case(home):
    out = _ask(home, q="WIDGET")
    assert out["q"] == "WIDGET" and out["entries"]["total"] == 1
    assert _ask(home, q="small")["entries"]["rows"][0]["title"] == "gadget"
    assert _ask(home, q="no such made-up word")["entries"] == {"total": 0, "rows": []}


def test_an_unknown_store_reads_as_facts(home):
    out = _ask(home, store="made-up-store")
    assert out["store"] == "facts" and out["entries"]["total"] == 4


def test_every_other_store_lists_its_rows(home):
    events = _ask(home, store="events")["entries"]["rows"]
    assert [r["title"] for r in events] == ["2026-12-10 phone", "2026-12-01 cli"]
    assert events[0]["uses"] is None and events[0]["last_used"] is None
    assert _ask(home, store="skills")["entries"]["rows"][0]["title"] == "made-up-skill"
    who = _ask(home, store="who")["entries"]["rows"]
    assert who == [{"id": "who:profile", "title": "Who you are", "text": "A made-up owner.\n",
                    "uses": None, "last_used": None, "when": None}]
    lessons = _ask(home, store="lessons")["entries"]["rows"]
    assert [r["title"] for r in lessons] == ["retired", "confirmed", "candidate"]
    recipes = _ask(home, store="recipes")["entries"]["rows"]
    assert [r["title"] for r in recipes] == ["made-up-recipe"]
    decisions = _ask(home, store="decisions")["entries"]["rows"]
    assert [r["id"] for r in decisions] == ["decisions:0002-made-up", "decisions:0001-made-up"]
    assert decisions[1]["title"] == "0001: A made-up choice"
    assert decisions[1]["text"] == "The made-up option." and decisions[0]["text"] == ""
    journal = _ask(home, store="journal")["entries"]["rows"]
    assert journal == [{"id": "journal:2026-12-10-made-up", "title": "A made-up ask.",
                        "text": "A made-up change.", "uses": None, "last_used": None,
                        "when": "2026-12-10"}]


# ---------------------------------------------------------------------------
# The picked entry
# ---------------------------------------------------------------------------

def test_a_fact_entry_carries_its_source_and_history_after_a_correction(home):
    state = home[0] / "state.db"
    conn = connect(home[0])
    new = SqliteFactStore(conn).correct(home[2]["blue"], "The made-up widget is green.")["id"]
    conn.close()
    entry = _ask(home, entry=f"facts:{home[2]['blue']}")["entry"]
    # the corrected fact is closed, so it is not an entry; the first row is shown instead
    assert entry["id"] != f"facts:{home[2]['blue']}"
    entry = _ask(home, entry=f"facts:{new}")["entry"]
    assert set(entry) == ENTRY_KEYS
    assert entry["store"] == "facts" and entry["text"] == "The made-up widget is green."
    assert entry["quote"] == "The made-up widget is green."
    assert entry["said_where"] == "told" and entry["said_by"] == "owner" and entry["said_at"]
    assert entry["sure"] == {"confirmed": True} and entry["can"] == ["edit", "forget"]
    assert entry["jobs"] == []
    assert [h["text"] for h in entry["history"]] == ["The made-up widget is blue."]
    assert entry["history"][0]["to"] is not None
    assert state.is_file()


def test_a_fact_entry_without_a_recorded_speaker_says_none(home):
    out = _ask(home, q="lamp")
    entry = out["entry"]
    assert entry["title"] == "lamp" and entry["said_by"] is None and entry["quote"] is None
    assert entry["sure"] == {"confirmed": False} and entry["history"] == []


def test_a_lesson_entry_and_what_it_can_do_by_status(home):
    rows = {r["title"]: r["id"] for r in _ask(home, store="lessons")["entries"]["rows"]}
    candidate = _ask(home, entry=rows["candidate"])["entry"]
    assert candidate["store"] == "lessons" and candidate["quote"] == "Job 4 made-up evidence."
    assert candidate["said_where"] == "test_result" and candidate["said_by"] is None
    assert candidate["sure"] == {"confidence": 0.6, "status": "candidate"}
    assert candidate["jobs"] == [4] and candidate["can"] == ["confirm", "retire"]
    confirmed = _ask(home, entry=rows["confirmed"])["entry"]
    assert confirmed["said_by"] == "owner" and confirmed["can"] == ["retire"]
    assert _ask(home, entry=rows["retired"])["entry"]["can"] == []


def test_a_recipe_and_a_read_only_entry(home):
    recipe = _ask(home, store="recipes")["entry"]
    assert recipe["quote"] == "Job 7 made up." and recipe["jobs"] == [7]
    assert recipe["sure"] is None and recipe["can"] == []
    who = _ask(home, store="who")["entry"]
    assert who["can"] == [] and who["quote"] is None and who["sure"] is None


def test_an_unknown_entry_falls_back_to_the_first_row(home):
    out = _ask(home, entry="facts:99999")
    assert out["entry"]["id"] == out["entries"]["rows"][0]["id"]
    assert _ask(home, q="no such made-up word")["entry"] is None


def test_an_entry_of_another_store_opens_as_itself(home):
    """Used this week picks a fact while another store is listed: the id's own
    store answers, never the row with that number in the listed one."""
    fact = f"facts:{home[2]['blue']}"
    out = _ask(home, store="events", entry=fact)
    assert out["store"] == "events" and out["entry"]["id"] == fact
    assert out["entry"]["store"] == "facts" and out["entry"]["text"] == "The made-up widget is blue."
    event = _ask(home, store="facts", entry="events:1")["entry"]
    assert event["store"] == "events" and event["text"] == "A made-up morning." and event["can"] == []


# ---------------------------------------------------------------------------
# Set aside and the owner's word
# ---------------------------------------------------------------------------

def test_aside_rows_and_needs(home):
    out = _ask(home, store="aside")
    rows = out["entries"]["rows"]
    assert [r["text"] for r in rows] == ["The made-up gadget is large."]
    entry = out["entry"]
    assert entry["can"] == ["keep", "reject"] and entry["source"] == "contradicts a kept fact"
    assert entry["quote"] == "My gadget is large." and entry["said_where"] == "chat"
    needs = out["needs"]
    assert [n["kind"] for n in needs] == ["fact", "lesson"]
    assert needs[0]["id"] == rows[0]["id"] and needs[0]["replaces"] == "The made-up gadget is small."
    assert needs[0]["reason"] == "contradicts a kept fact"
    assert needs[1]["title"] == "Lesson" and needs[1]["text"] == "A made-up candidate lesson."
    assert needs[1]["reason"] == "Job 4 made-up evidence." and needs[1]["replaces"] is None


# ---------------------------------------------------------------------------
# Kept, sources, used this week, unused
# ---------------------------------------------------------------------------

def test_kept_has_fourteen_days_oldest_first(home):
    kept = _ask(home)["kept"]
    assert len(kept) == 14
    days = [k["day"] for k in kept]
    assert days == sorted(days) and days[-1] == NOW.date().isoformat()
    by_day = {k["day"]: k["facts"] for k in kept}
    assert by_day[NOW.date().isoformat()] == 1                        # the kettle
    assert by_day[_at(days=1).astimezone().date().isoformat()] == 1   # the blue widget
    assert by_day[_at(days=2).astimezone().date().isoformat()] == 1   # the closed red widget
    assert sum(by_day.values()) == 4                                  # the lamp is 40 days old


def test_used_week_leaves_out_a_fact_last_used_eight_days_ago(home):
    used = _ask(home)["used_week"]
    assert [u["title"] for u in used] == ["widget", "kettle"]
    assert used[0] == {"id": f"facts:{home[2]['blue']}", "title": "widget",
                       "text": "The made-up widget is blue.", "uses": 3,
                       "last_used": _sql_time(_at(days=1))}


def test_sources_group_unrecorded_facts(home):
    assert _ask(home)["sources"] == [{"where": "chat", "facts": 2},
                                     {"where": "mail", "facts": 1},
                                     {"where": "not recorded", "facts": 1}]


def test_unused_30d_is_memory_health_own(home):
    # only the lamp, learnt 40 days ago and never used
    assert _ask(home)["unused_30d"] == memory_health.memory_health(home[0], NOW)["unused_30d"] == 1


def test_an_older_facts_table_reads_as_unknown_not_zero(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as conn:
        conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT, content TEXT, "
                     "created_at TEXT, valid_to TEXT)")
        conn.execute("INSERT INTO facts (subject, content, created_at) VALUES (?,?,?)",
                     ("widget", "The made-up widget is blue.", _sql_time(_at(days=40))))
    conn.close()
    out = memorybook.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert out["unused_30d"] is None and out["used_week"] is None
    assert out["entries"]["rows"][0]["uses"] is None and out["entries"]["rows"][0]["last_used"] is None
    assert out["sources"] == [{"where": "not recorded", "facts": 1}]
    assert out["entry"]["sure"] is None and out["entry"]["history"] == []
    assert out["events"] is None and out["needs"] is None and out["stores"]["aside"]["count"] is None
    assert len(out["kept"]) == 14   # created_at is a date to count by


def test_facts_with_no_dates_have_no_kept_chart(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as conn:
        conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT, content TEXT, valid_to TEXT)")
        conn.execute("INSERT INTO facts (subject, content) VALUES ('widget', 'The made-up widget is blue.')")
    conn.close()
    out = memorybook.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert out["kept"] is None and out["entries"]["total"] == 1


# ---------------------------------------------------------------------------
# The latest sorting
# ---------------------------------------------------------------------------

def test_sorting_reads_the_newest_consolidation_today(home):
    def run(when, **more):
        return {"type": "consolidation", "turn_id": "t", "agent": "alfred", "ts": _iso(when), **more}

    proposed = ([{"verdict": "kept", "filter": None}] * 2
                + [{"verdict": "dropped", "filter": "ungrounded"}] * 2
                + [{"verdict": "dropped", "filter": "duplicate"}])
    _trace(home[0], run(_at(days=1), new_facts=9),
           run(_at(hours=3), new_facts=4, exchanges=2),
           run(_at(hours=1), exchanges=5, proposed=proposed, new_facts=2))
    assert _ask(home)["sorting"] == {
        "ts": _iso(_at(hours=1)), "exchanges": 5, "proposed": 5, "kept": 2,
        "dropped": [{"filter": "ungrounded", "n": 2}, {"filter": "duplicate", "n": 1}],
        "waiting_rows": 2}
    (home[0] / "traces" / "made-up-day.jsonl").unlink()
    _trace(home[0], run(_at(hours=1), new_facts=4, exchanges=2), name="made-up-older.jsonl")
    old = _ask(home)["sorting"]
    assert old["proposed"] is None and old["kept"] == 4 and old["dropped"] == []


def test_no_sorting_without_one_today(home):
    assert _ask(home)["sorting"] is None
    _trace(home[0], {"type": "consolidation", "ts": _iso(_at(days=1)), "new_facts": 3})
    assert _ask(home)["sorting"] is None


# ---------------------------------------------------------------------------
# Read-only, and one panel at a time
# ---------------------------------------------------------------------------

def test_reading_leaves_the_databases_as_they_were(home):
    files = [home[0] / "state.db", home[0] / "self" / "self.db"]
    before = [p.read_bytes() for p in files]
    names = sorted(p.name for p in home[0].rglob("*") if not p.name.endswith(("-wal", "-shm")))
    for store in memorybook.STORES:
        _ask(home, store=store, q="made")
    _ask(home, entry="lessons:1")
    assert [p.read_bytes() for p in files] == before
    assert sorted(p.name for p in home[0].rglob("*") if not p.name.endswith(("-wal", "-shm"))) == names


def test_a_failing_panel_is_null_and_the_rest_still_answer(home, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(memorybook, "_sources", broken)
    monkeypatch.setattr(memorybook.wiring, "_stores", broken)
    out = _ask(home)
    assert out["sources"] is None and out["entries"]["total"] == 4
    assert all(s["count"] is None for s in out["stores"]["alfred"])
    assert out["stores"]["aside"]["count"] == 1
