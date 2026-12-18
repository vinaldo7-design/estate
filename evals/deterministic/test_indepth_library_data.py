"""The Library's data (decision 0156): Donna's seven sections, read only and counted flat."""

import inspect
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estate.ops import indepth_library
from estate.runtime.oracle import (
    editor,
    feedback,
    night,
    page,
    patterns,
    profile,
    reader,
    store,
    wildcards,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")
SEARCH, READ_PAGE = profile.WEB
NOTE_ONE = "1 briefed; estate ran, ai ran, career off, sport ran, markets off, news empty, world off; 0 requests"
NOTE_TWO = "3 briefed; estate ran, ai ran, career ran, sport ran, markets ran, news empty, world off; 1 requests"


def _at(day: int, clock: str = "00:00:00", month: int = 12) -> str:
    return f"2026-{month:02d}-{day:02d}T{clock}+00:00"


def _listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def _bytes(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _jsonl(path: Path, rows: list[dict], extra: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + extra, encoding="utf-8")


def _insert(conn, table: str, **values) -> int:
    cur = conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})",
                       tuple(values.values()))
    return cur.lastrowid


def _store(home: Path, topic: bool = True, thumbs: bool = True) -> sqlite3.Connection:
    """An oracle.db with her real schema, made with plain sqlite3."""
    folder = home / store.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / store.DB)
    conn.executescript(store.SCHEMA)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(findings)")}
    if topic and "topic" not in columns:
        conn.execute("ALTER TABLE findings ADD COLUMN topic TEXT NOT NULL DEFAULT ''")
    if thumbs:
        conn.executescript(feedback.SCHEMA)
    return conn


def _finding(conn, run_id, desk: str, claim: str, site: str, at: str, topic: str = "", with_topic: bool = True,
             **more) -> int:
    values = {"run_id": run_id, "desk": desk, "claim": claim, "source_url": f"https://{site}/page",
              "source_type": "primary", "quote": more.pop("quote", "a plain quote"), "key": f"{site}/page",
              "created_at": at, **more}
    if with_topic:
        values["topic"] = topic
    return _insert(conn, "findings", **values)


def _briefed(conn, run_id: int, day: str, desk: str, headline: str, finding_id: int, at: str,
             private: int = 0, prediction: str = "") -> None:
    item = _insert(conn, "brief_items", day=day, run_id=run_id, desk=desk, headline=headline,
                   why_it_matters="it matters", rests_on="paper", private=private, finding_id=finding_id,
                   created_at=at)
    _insert(conn, "ledger", key=f"key-{finding_id}", desk=desk, headline=headline, item_id=item,
            prediction=prediction, check_by="2027-03-01" if prediction else None, first_briefed=at, last_seen=at)


def _runs(conn) -> None:
    _insert(conn, "runs", kind="night", desk="2026-12-09", status="done", tokens=4000, note=NOTE_ONE,
            started_at=_at(9, "01:00:00"), ended_at=_at(9, "01:20:00"))
    _insert(conn, "runs", kind="night", desk="2026-12-10", status="done", tokens=9000, note=NOTE_TWO,
            started_at=_at(10, "01:00:00"), ended_at=_at(10, "01:30:00"))
    _insert(conn, "runs", kind="request", desk="request-1", status="done", tokens=700,
            started_at=_at(10, "01:01:00"), ended_at=_at(10, "01:05:00"))
    _insert(conn, "runs", kind="refusal", status="refused", note="a search held an email address",
            started_at=_at(10, "01:10:00"), ended_at=_at(10, "01:10:00"))
    _insert(conn, "runs", kind="refusal", status="refused", note="a page read held a phone number",
            started_at=_at(10, "12:00:00"), ended_at=_at(10, "12:00:00"))


def _findings(conn, topic: bool) -> None:
    def add(*args, **more):
        return _finding(conn, *args, with_topic=topic, **more)
    # weeks before: the topics that recur, one of them later carried by a private item
    add(None, "ai", "An older agents claim", "a.org", _at(26, "02:00:00", 11), "agents")
    add(None, "ai", "Another agents claim", "b.org", _at(3, "02:00:00"), "agents")
    add(None, "markets", "An older markets claim", "c.org", _at(26, "02:00:00", 11), "SECRETTOPIC-markets")
    add(None, "markets", "Another markets claim", "d.org", _at(3, "02:00:00"), "SECRETTOPIC-markets")
    add(None, "career", "SECRETCLAIM old career", "e.org", _at(26, "02:00:00", 11), "SECRETTOPIC-career")
    add(None, "career", "SECRETCLAIM older career", "f.org", _at(3, "02:00:00"), "SECRETTOPIC-career")
    first = add(1, "ai", "The first night's claim", "g.org", _at(9, "01:19:00"), place="brief", score=0.7)
    _briefed(conn, 1, "2026-12-09", "ai", "The first night's headline", first, _at(9, "01:19:00"))
    made = _at(10, "01:29:00")
    alpha = add(2, "ai", "Public claim alpha", "example.org", made, "agents", place="brief", score=0.9,
                quote="public quote alpha", published="2026-12-09")
    _briefed(conn, 2, "2026-12-10", "ai", "Alpha headline", alpha, made, prediction="Alpha ships by March")
    career = add(2, "career", "SECRETCLAIM career", "secret.example", made, "SECRETTOPIC-career",
                 place="brief", score=0.95, quote="SECRETQUOTE career")
    _briefed(conn, 2, "2026-12-10", "career", "A private headline", career, made, private=1)
    markets = add(2, "markets", "SECRETCLAIM markets", "hidden.example", made, "SECRETTOPIC-markets",
                  place="brief", score=0.8, quote="SECRETQUOTE markets")
    _briefed(conn, 2, "2026-12-10", "markets", "Markets private headline", markets, made, private=1,
             prediction="SECRETPREDICTION markets")
    add(2, "estate", "A shelf claim", "h.org", made, place="shelf", score=0.3)
    add(2, "sport", "A repeated claim", "i.org", made, place="dropped", score=0.2,
        reason="already in the ledger, unchanged")
    add(3, "request", "A request's finding", "j.org", _at(10, "01:04:00"), place="shelf", score=0.5)


def _trace(home: Path) -> None:
    """Two readers at once on one tracer: their turns interleave and the turn id is the last starter's."""
    def line(clock, kind, agent="oracle", day=10, **more):
        return {"type": kind, "ts": _at(day, clock), "agent": agent, **more}
    rows = [
        line("00:59:59", "tool", tool=READ_PAGE, ok=True, duration_ms=5),            # before the window
        line("01:02:00", "turn_start", turn_id="A", user_message="SECRETPROMPT one"),
        line("01:02:01", "turn_start", turn_id="B", user_message="SECRETPROMPT two"),
        line("01:02:02", "llm", turn_id="B", model="m-big", usage={"in": 1000, "out": 100, "cached": 400},
             cost_usd=0.01),
        line("01:02:03", "tool", turn_id="B", tool=SEARCH, ok=True, duration_ms=100,
             args={"query": "SECRETQUERY"}),
        line("01:02:04", "tool", turn_id="B", tool=READ_PAGE, ok=True, duration_ms=200, output="SECRETPAGE"),
        line("01:02:05", "turn_end", turn_id="B", reply="SECRETREPLY"),
        line("01:02:06", "tool", turn_id="B", tool=READ_PAGE, ok=False, duration_ms=400, error="SECRETERROR"),
        line("01:02:07", "llm", turn_id="B", model="m-small", usage={"in": 2000, "out": 200, "cached": 600},
             cost_usd=0.02),
        line("01:02:08", "tool", turn_id="B", tool=SEARCH, ok=True, duration_ms=300),
        line("01:02:09", "turn_end", turn_id="B"),
        line("01:03:00", "tool", agent="alfred", tool=READ_PAGE, ok=True, duration_ms=5),   # not hers
        line("01:03:01", "llm", agent="fox", model="m-big", usage={"in": 9999, "out": 999}, cost_usd=9.0),
        {"type": "tool", "ts": _at(10, "01:03:02"), "tool": SEARCH, "ok": True},           # untagged
        line("01:30:00", "llm", model="m-big", usage={"in": 500, "out": 50, "cached": 0}, cost_usd=0.005),
        line("01:31:00", "llm", model="m-big", usage={"in": 7777, "out": 77}, cost_usd=7.0),  # after it
        line("01:31:01", "tool", tool=SEARCH, ok=True, duration_ms=5),
    ]
    _jsonl(home / "traces" / "2026-12-10.jsonl", rows, extra="oracle but not json\n")


def _filled(home: Path, topic: bool = True, thumbs: bool = True) -> Path:
    with closing(_store(home, topic, thumbs)) as conn:
        _runs(conn)
        _findings(conn, topic)
        _insert(conn, "proposals", idea="an idea", created_at=_at(10, "01:29:30"))
        _insert(conn, "requests", asker="vinay", question="What changed for agents?", status="filed",
                tokens=700, result_ref="reports/1.md", created_at=_at(9, "20:00:00"),
                updated_at=_at(10, "01:05:00"))
        _insert(conn, "requests", asker="alfred", question="A cancelled question", status="cancelled",
                created_at=_at(9, "21:00:00"), updated_at=_at(9, "21:30:00"))
        _insert(conn, "requests", asker="fox", question="A wild card", why=wildcards.WHY, status="needs_answer",
                created_at=_at(9, "19:00:00"), updated_at=_at(9, "19:00:00"))
        if thumbs:
            for desk, verdict in (("ai", "up"), ("ai", "up"), ("markets", "down")):
                _insert(conn, "feedback", item_id=1, day="2026-12-10", desk=desk, headline="a headline",
                        verdict=verdict, created_at=_at(10, "09:00:00"))
        conn.commit()
    brief = home / store.FOLDER / "briefs" / "2026-12-10.md"
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text("# The brief\n\nAlpha headline\n\nTokens: 9,000 of 30,000\n", encoding="utf-8")
    _trace(home)
    return home


def _read(home: Path, pick: str = "") -> dict:
    return indepth_library.sections(home, NOW, pick)


def _tiles(payload: dict) -> dict:
    return {t["key"]: t for t in payload["sections"]["vitals"]["tiles"]}


@pytest.mark.parametrize("made", ["missing", "bare", "no runs"])
def test_an_empty_home_is_all_none_and_nothing_is_created(tmp_path, made):
    home = tmp_path / "home"
    if made == "bare":
        home.mkdir()
    if made == "no runs":
        _store(home).close()
    before = _listing(tmp_path)
    payload = indepth_library.sections(home)
    assert payload["sections"] == dict.fromkeys(KEYS)
    assert payload["picker"] == {"unit": "night run", "options": [], "picked": None}
    assert payload["gaps"] == [indepth_library.NO_STORE, *indepth_library.ALWAYS_GAPS]
    assert _listing(tmp_path) == before
    assert home.exists() is (made != "missing")


def test_a_filled_read_writes_nothing_and_fills_every_section(tmp_path):
    home = _filled(tmp_path / "home")
    listing, held = _listing(tmp_path), _bytes(tmp_path)
    payload = _read(home)
    assert _listing(tmp_path) == listing
    assert _bytes(tmp_path) == held
    json.dumps(payload)
    out = payload["sections"]
    assert tuple(out) == KEYS
    assert all(out[key] is not None for key in KEYS)
    assert indepth_library.NO_STORE not in payload["gaps"]
    assert payload["gaps"][-len(indepth_library.ALWAYS_GAPS):] == list(indepth_library.ALWAYS_GAPS)
    assert any("cannot say which reader made which call" in line for line in payload["gaps"])
    assert payload["picker"] == {"unit": "night run", "picked": "2", "options": [
        {"id": "2", "label": "2026-12-10, done"}, {"id": "1", "label": "2026-12-09, done"}]}

    tiles = _tiles(payload)
    assert list(tiles) == ["finished", "run_minutes", "tokens", "pages", "searches", "refusals", "reader_turns",
                           "findings", "repeats", "kept", "requests_filed", "cache_hit", "dollars", "sourcing"]
    assert all(set(t) == {"key", "label", "value", "unit", "baseline"} for t in tiles.values())
    assert tiles["finished"]["value"] == _at(10, "01:30:00") and tiles["finished"]["unit"] == "clock"
    assert (tiles["run_minutes"]["value"], tiles["run_minutes"]["baseline"]) == (30.0, 20.0)
    assert (tiles["tokens"]["value"], tiles["tokens"]["baseline"]) == (9000, 4000)
    assert [tiles[k]["value"] for k in ("findings", "repeats", "kept", "refusals", "requests_filed")] == [5, 1, 3, 1, 1]
    assert tiles["sourcing"]["value"] is None

    did = out["did"]
    assert set(did) == {"run", "stages", "desks", "log"}
    assert did["run"] == {"id": "2", "day": "2026-12-10", "status": "done", "started": _at(10, "01:00:00"),
                          "ended": _at(10, "01:30:00"), "minutes": 30.0, "tokens": 9000, "budget": 30000,
                          "budget_pct": 30.0, "window": [f"{t:%H:%M}" for t in night.WINDOW], "briefed": 3,
                          "note": NOTE_TWO}
    assert did["stages"] is None
    assert [d["desk"] for d in did["desks"]] == list(page.DESKS)
    by_desk = {d["desk"]: d for d in did["desks"]}
    assert by_desk["ai"] == {"desk": "ai", "title": "AI research", "state": "ran", "found": 1, "kept": 1}
    assert (by_desk["news"]["state"], by_desk["world"]["state"]) == ("empty", "off")
    assert all(set(row) == {"at", "stage", "what"} for row in did["log"])
    assert did["log"][0] == {"at": _at(10, "01:30:00"), "stage": None, "what": "a model call"}

    works = out["works"]
    assert set(works) == {"run", "plan", "readers", "refusals", "finding", "scoring", "filed", "requests",
                          "wildcards"}
    assert works["run"] == {"id": "2", "day": "2026-12-10", "status": "done"}
    assert works["plan"] == {"ledger_rows": 1, "topics": 3, "requests_due": 1, "tasks": [
        {"task": "The Estate", "desk": "estate"}, {"task": "AI research", "desk": "ai"},
        {"task": "Career", "desk": "career"}, {"task": "Markets", "desk": "markets"},
        {"task": "AI news", "desk": "news"}]}
    assert works["finding"] == {"desk": "ai", "title": "AI research", "claim": "Public claim alpha",
                                "source_url": "https://example.org/page", "source_type": "primary",
                                "quote": "public quote alpha", "published": "2026-12-09"}
    assert works["scoring"]["counts"] == {"brief": 3, "shelf": 1, "dropped": 1}
    assert works["scoring"]["parts"] is None
    assert [r["n"] for r in works["scoring"]["rows"]] == [1, 2, 3, 4, 5]
    assert all(set(r) == {"n", "desk", "title", "claim", "source_type", "score", "fate", "item", "private",
                          "reason"} for r in works["scoring"]["rows"])
    assert works["scoring"]["rows"][-1]["reason"] == "already in the ledger, unchanged"
    assert works["filed"] == {"alfred": 1, "fox": 1, "private": 2, "ledger": 3, "shelf": 1,
                              "brief_file": "oracle/briefs/2026-12-10.md"}
    assert works["requests"] == [
        {"id": 3, "asker": "Fox", "kind": "tonight", "question": "A wild card", "status": "needs answer",
         "tokens": 0, "at": _at(9, "19:00:00")},
        {"id": 1, "asker": "You", "kind": "tonight", "question": "What changed for agents?", "status": "filed",
         "tokens": 700, "at": _at(10, "01:05:00")}]
    assert works["wildcards"] == {"sent": 1, "cap": wildcards.PER_DAY}

    over = out["over_time"]
    assert set(over) == {"nights", "stages", "tools", "models", "cache_hit", "dollars", "share_of_daily"}
    assert [n["id"] for n in over["nights"]] == ["1", "2"]
    assert over["nights"][1] == {"id": "2", "day": "2026-12-10", "status": "done", "minutes": 30.0,
                                 "tokens": 9000, "budget_pct": 30.0, "findings": 5, "kept": 3,
                                 "ended": _at(10, "01:30:00")}
    assert over["nights"][0]["budget_pct"] is None
    assert over["stages"] is None and over["share_of_daily"] == night.SHARE_OF_DAILY

    learned = out["learned"]
    assert set(learned) == {"stores", "patterns", "thumbs", "sourcing", "predictions"}
    assert learned["stores"][0] == {"key": "ledger", "label": "Ledger rows", "before": 1, "after": 4}
    assert [s["key"] for s in learned["stores"]] == ["ledger", "shelf", "brief"]
    assert learned["patterns"] == [{"topic": "agents", "weeks": 3, "this_week": 1, "label": patterns.note(
        {"weeks": 3, "sites": 3, "mentions": 3})}]
    assert learned["thumbs"]["since"] == feedback.since(NOW)
    thumbs = {d["desk"]: (d["up"], d["down"]) for d in learned["thumbs"]["desks"]}
    assert (thumbs["ai"], thumbs["markets"], thumbs["sport"]) == ((2, 0), (0, 1), (0, 0))
    assert learned["sourcing"] is None
    assert learned["predictions"] == [{"prediction": "Alpha ships by March", "made": _at(10, "01:29:00"),
                                       "check_by": "2027-03-01", "outcome": None}]

    came = {r["key"]: r["count"] for r in out["handoffs"]["in"]}
    sent = {r["key"]: r["count"] for r in out["handoffs"]["out"]}
    assert came == {"vinay": 1, "alfred": 1, "fox": 1, "gordon": 0, "thumbs": 3}
    assert sent == {"brief": 2, "private": 2, "proposals": 1, "answers": 1}
    assert all(set(r) == {"key", "label", "to", "count"} for r in out["handoffs"]["out"])
    assert all(set(r) == {"key", "label", "value", "source"} for r in out["rules"]["rules"])


def test_the_pick_opens_another_run_and_an_unknown_one_the_latest(tmp_path):
    home = _filled(tmp_path / "home")
    first = _read(home, "1")
    assert first["picker"]["picked"] == "1"
    assert first["sections"]["did"]["run"]["day"] == "2026-12-09"
    assert first["sections"]["did"]["run"]["budget"] is None
    assert any("budget is not recorded" in line for line in first["gaps"])
    assert first["sections"]["works"]["filed"]["alfred"] == 1
    assert first["sections"]["works"]["refusals"] == []
    assert _tiles(first) == _tiles(_read(home))            # the vitals stay the latest night's
    for unknown in ("zzz", "99", "3"):                     # 3 is a request's run, not a night's
        assert _read(home, unknown)["picker"]["picked"] == "2"


def test_the_picker_holds_at_most_thirty_night_runs_newest_first(tmp_path):
    home = tmp_path / "home"
    with closing(_store(home)) as conn:
        for n in range(1, 36):
            _insert(conn, "runs", kind="night", desk=f"2026-10-{n:02d}", status="done",
                    started_at=_at(n % 28 + 1, "01:00:00", 10), ended_at=_at(n % 28 + 1, "01:10:00", 10))
        conn.commit()
    payload = _read(home)
    ids = [o["id"] for o in payload["picker"]["options"]]
    assert ids == [str(n) for n in range(35, 5, -1)]
    assert payload["picker"]["picked"] == "35"
    assert len(payload["sections"]["over_time"]["nights"]) == 14


def test_a_private_item_shows_no_source_quote_claim_or_topic(tmp_path):
    payload = _read(_filled(tmp_path / "home"))
    dump = json.dumps(payload)
    for word in ("SECRET", "secret.example", "hidden.example"):
        assert word not in dump
    rows = {r["desk"]: r for r in payload["sections"]["works"]["scoring"]["rows"]}
    assert rows["career"]["private"] is True and rows["career"]["claim"] == "A private headline"
    assert rows["career"]["source_type"] is None
    # private = 1 on a desk that is not a private desk counts as private too (decision 0156)
    assert "markets" not in editor_private_desks()
    assert rows["markets"]["private"] is True and rows["markets"]["claim"] == "Markets private headline"
    assert rows["markets"]["source_type"] is None
    assert rows["ai"]["private"] is False and rows["ai"]["claim"] == "Public claim alpha"
    assert [p["topic"] for p in payload["sections"]["learned"]["patterns"]] == ["agents"]
    assert payload["sections"]["works"]["finding"]["desk"] == "ai"


def editor_private_desks() -> tuple:
    return tuple(inspect.signature(editor.items).parameters["private_desks"].default)


def test_a_private_finding_is_never_the_one_followed(tmp_path):
    home = tmp_path / "home"
    with closing(_store(home)) as conn:
        _insert(conn, "runs", kind="night", desk="2026-12-10", status="done", note="1 briefed; markets ran; 0 requests",
                started_at=_at(10, "01:00:00"), ended_at=_at(10, "01:30:00"))
        only = _finding(conn, 1, "markets", "SECRETCLAIM", "hidden.example", _at(10, "01:20:00"), place="brief")
        _briefed(conn, 1, "2026-12-10", "markets", "A headline", only, _at(10, "01:20:00"), private=1)
        conn.commit()
    payload = _read(home)
    assert payload["sections"]["works"]["finding"] is None
    assert "SECRET" not in json.dumps(payload) and "hidden.example" not in json.dumps(payload)


def test_a_refusal_never_carries_its_query(tmp_path):
    payload = _read(_filled(tmp_path / "home"))
    assert payload["sections"]["works"]["refusals"] == [
        {"at": _at(10, "01:10:00"), "task": None, "reason": "a search held an email address"}]
    assert "SECRETQUERY" not in json.dumps(payload)
    whats = {row["what"] for row in payload["sections"]["did"]["log"]}
    assert whats == {"a turn began", "a turn ended", "a model call", f"tool call: {SEARCH}",
                     f"tool call: {READ_PAGE}", f"tool call: {READ_PAGE}, failed"}


def test_budgets_are_her_codes_constants(tmp_path, monkeypatch):
    home = _filled(tmp_path / "home")

    def rule(payload, key):
        return next(r["value"] for r in payload["sections"]["rules"]["rules"] if r["key"] == key)
    payload = _read(home)
    assert payload["sections"]["works"]["readers"]["budget"] == {"desk": reader.MAX_WEB_CALLS, "request": None}
    assert rule(payload, "reader_calls") == reader.MAX_WEB_CALLS
    assert rule(payload, "brief_cap") == editor.CAP
    assert rule(payload, "night_budget") == night.budget()
    monkeypatch.setattr(reader, "MAX_WEB_CALLS", 99)
    monkeypatch.setattr(editor, "CAP", 77)
    monkeypatch.setenv(night.ENV, "123456")
    moved = _read(home)
    assert moved["sections"]["works"]["readers"]["budget"]["desk"] == 99
    assert (rule(moved, "reader_calls"), rule(moved, "brief_cap")) == (99, 77)
    assert rule(moved, "night_budget") == night.budget() == 123456


def test_a_missing_feedback_table_or_topic_column_is_none_plus_a_gap(tmp_path):
    payload = _read(_filled(tmp_path / "home", topic=False, thumbs=False))
    learned = payload["sections"]["learned"]
    assert learned["thumbs"] is None and learned["patterns"] is None
    assert payload["sections"]["works"]["plan"]["topics"] is None
    assert any("no feedback table" in line for line in payload["gaps"])
    assert any("no topic" in line for line in payload["gaps"])
    assert learned["predictions"] is not None and learned["stores"][0]["after"] == 4
    full = _read(_filled(tmp_path / "full"))
    assert not any("no feedback table" in line or "no topic" in line for line in full["gaps"])


def test_only_her_trace_lines_inside_the_window_are_counted(tmp_path):
    payload = _read(_filled(tmp_path / "home"))
    tiles = _tiles(payload)
    assert [tiles[k]["value"] for k in ("pages", "searches", "reader_turns")] == [2, 2, 2]
    assert tiles["cache_hit"]["value"] == 28.6               # 1,000 cached of 3,500 in
    assert tiles["dollars"]["value"] == pytest.approx(0.035)
    assert tiles["pages"]["baseline"] == 0                   # the night before made no call
    over = payload["sections"]["over_time"]
    assert over["tools"] == [
        {"tool": READ_PAGE, "calls": 2, "failed": 1, "p50": over["tools"][0]["p50"], "p95": over["tools"][0]["p95"]},
        {"tool": SEARCH, "calls": 2, "failed": 0, "p50": over["tools"][1]["p50"], "p95": over["tools"][1]["p95"]}]
    assert 200 <= over["tools"][0]["p50"] <= over["tools"][0]["p95"] <= 400
    assert {m["model"]: m["tokens"] for m in over["models"]} == {"m-small": 1600, "m-big": 1250}
    assert over["cache_hit"] == 28.6 and over["dollars"] == pytest.approx(0.035)
    assert len(payload["sections"]["did"]["log"]) == 11


def test_interleaved_readers_keep_the_totals_exact_and_nothing_is_failed(tmp_path):
    readers = _read(_filled(tmp_path / "home"))["sections"]["works"]["readers"]
    assert readers["total"] == {"tasks": 6, "searches": 2, "pages": 2, "found": 5, "tokens": 9000,
                                "minutes": 30.0}
    assert [r["task"] for r in readers["rows"]] == ["request 1", "The Estate", "AI research", "Career", "Markets",
                                                    "AI news"]
    assert all(set(r) == {"task", "desk", "started", "minutes", "searches", "pages", "found", "tokens",
                          "refused"} for r in readers["rows"])
    assert all(r["searches"] is None and r["pages"] is None and r["refused"] is None for r in readers["rows"])
    assert readers["rows"][0] == {"task": "request 1", "desk": "request", "started": _at(10, "01:01:00"),
                                  "minutes": 4.0, "searches": None, "pages": None, "found": 1, "tokens": 700,
                                  "refused": None}
    assert [r["found"] for r in readers["rows"][1:]] == [1, 1, 1, 1, 0]
    assert all(r["started"] is None and r["tokens"] is None for r in readers["rows"][1:])
    assert "failed" not in json.dumps(readers)


def test_an_unfinished_run_has_no_window_so_its_trace_figures_are_none(tmp_path):
    home = _filled(tmp_path / "home")
    with closing(sqlite3.connect(home / store.FOLDER / store.DB)) as conn:
        _insert(conn, "runs", kind="night", desk="2026-12-11", started_at=_at(11, "01:00:00"))
        conn.commit()
    payload = _read(home)
    assert payload["picker"]["picked"] == "6"
    tiles = _tiles(payload)
    assert all(tiles[k]["value"] is None for k in ("finished", "run_minutes", "pages", "searches", "refusals",
                                                   "reader_turns", "cache_hit", "dollars"))
    assert tiles["pages"]["baseline"] == 1.0                 # the two nights before: 2 and 0
    did, works = payload["sections"]["did"], payload["sections"]["works"]
    assert did["log"] is None and did["run"]["ended"] is None and did["run"]["status"] == "running"
    assert works["refusals"] is None and works["plan"]["tasks"] is None
    assert works["readers"]["total"]["pages"] is None
    assert any("has not ended" in line for line in payload["gaps"])
    assert any("does not list them" in line for line in payload["gaps"])


def test_no_trace_file_means_none_and_a_gap_never_a_nought(tmp_path):
    home = _filled(tmp_path / "home")
    (home / "traces" / "2026-12-10.jsonl").unlink()
    payload = _read(home)
    tiles = _tiles(payload)
    assert all(tiles[k]["value"] is None for k in ("pages", "searches", "reader_turns", "cache_hit", "dollars"))
    assert tiles["tokens"]["value"] == 9000 and tiles["refusals"]["value"] == 1
    assert payload["sections"]["did"]["log"] is None and payload["sections"]["over_time"]["tools"] is None
    assert any("No trace file" in line for line in payload["gaps"])


def test_the_module_opens_everything_read_only_and_never_pairs_turns():
    source = Path(indepth_library.__file__).read_text(encoding="utf-8")
    assert "mode=ro" in inspect.getsource(indepth_library.read_only)
    banned = ("sqlite3.connect(", "store.connect", "store.rows", "mkdir", "write_text", "write_bytes",
              "group" + "_turns", "turn" + "_id", "observability", '"w"', '"a"')
    assert [word for word in banned if word in source] == []
    assert source.splitlines()[0].startswith('"""The Library in depth')
    assert "night researcher" not in source and ("Roof" + "top") not in source


def test_no_em_dashes_or_emojis():
    banned = f"[{chr(0x2014)}{chr(0x1F300)}-{chr(0x1FAFF)}{chr(0x2600)}-{chr(0x27BF)}]"
    for path in (Path(indepth_library.__file__), Path(__file__)):
        assert not re.search(banned, path.read_text(encoding="utf-8")), path.name
