"""The Settings page's data (decision 0093): estate/ops/switchboard.payload.

Every panel of GET /api/switchboard is proved on a made-up home: the list of
changes note_change writes, the sizes of what is on disk, the models table
from made-up model ids and the code's own constants, who pays, the permission
ladder, Fox's voice, the services through a swapped probe, the phones by
name, and that an empty home answers with null panels and is left as it was
found. Nothing here reads the real home, a model or the network.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate import services
from estate.ops import phone, pricing, switchboard
from estate.runtime import approvals, fox_voice, ladder, model_router, pool, tree

# The top-level keys of the answer's shape in decision 0093.
KEYS = {"now", "changes", "records", "models", "paid", "may", "voices", "quiet", "services",
        "phone", "master"}
# A fixed local noon, so today does not move under the test.
NOW = datetime(2026, 12, 11, 12, 0).astimezone()
INFO = {"provider": "made-up-provider", "model": "made-up-model", "small_model": "made-up-small"}
UP, DOWN = "http://127.0.0.1:1/made-up-up", "http://127.0.0.1:1/made-up-down"


@pytest.fixture(autouse=True)
def house(monkeypatch):
    """Made-up settings, services and a probe that makes no network call.
    Returns the list of addresses the probe was asked about."""
    asked: list[str] = []

    def probe(url, timeout=None):
        asked.append(url)
        return url == UP

    listed = {"lamp": services.Service("lamp", UP, "", ""),
              "kettle": services.Service("kettle", DOWN, "", ""),
              "widget": services.Service("widget", "", "", "")}
    monkeypatch.setattr(switchboard.settings_api, "settings_info", lambda: dict(INFO))
    monkeypatch.setattr(switchboard.services, "load", lambda: listed)
    monkeypatch.setattr(switchboard.services, "is_up", probe)
    monkeypatch.setattr(switchboard.config, "load_settings",
                        lambda: SimpleNamespace(ladder=True, approvals=True))
    for name in (model_router.MODE_ENV, model_router.MANUAL_ENV, model_router.CALL_ENV):
        monkeypatch.delenv(name, raising=False)
    return asked


def _ask(home: Path, **kwargs) -> dict:
    return switchboard.payload(home, now=NOW, **{"env": {}, **kwargs})


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


def _names(home: Path) -> list[str]:
    return sorted(str(p.relative_to(home)) for p in home.rglob("*")
                  if not p.name.endswith(("-wal", "-shm")))


# ---------------------------------------------------------------------------
# An empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_gives_null_panels_and_writes_nothing(tmp_path):
    out = _ask(tmp_path)
    assert set(out) == KEYS
    assert out["now"] == NOW.isoformat(timespec="seconds")
    for panel in ("changes", "records", "may", "voices", "phone"):
        assert out[panel] is None, panel
    assert out["quiet"] is None
    assert out["master"] == {"alfred": {"running": False}, "fox": {"running": False}}
    assert out["paid"]["tokens_today"] is None and out["paid"]["supervisor"] is None
    assert list(tmp_path.iterdir()) == []
    assert json.loads(json.dumps(out, default=str)) == out


def test_master_says_who_is_running(tmp_path):
    out = _ask(tmp_path, fox_busy=True)
    assert out["master"] == {"alfred": {"running": False}, "fox": {"running": True}}
    out = _ask(tmp_path, alfred_busy=True)
    assert out["master"] == {"alfred": {"running": True}, "fox": {"running": False}}


# ---------------------------------------------------------------------------
# Recent changes
# ---------------------------------------------------------------------------

def test_note_change_then_the_payload_shows_it_newest_first_and_keeps_five(tmp_path):
    home = tmp_path / "not-made-yet"
    for n in range(1, 8):
        switchboard.note_change(home, f"Made-up change {n}")
    changes = _ask(home)["changes"]
    assert [c["what"] for c in changes] == [f"Made-up change {n}" for n in (7, 6, 5, 4, 3)]
    assert all(set(c) == {"ts", "what", "by"} and c["by"] == "you" for c in changes)
    assert datetime.fromisoformat(changes[0]["ts"]).tzinfo is not None
    assert len((home / switchboard.CHANGES_FILE).read_text(encoding="utf-8").splitlines()) == 7


def test_a_change_is_one_line_cut_to_two_hundred_characters(tmp_path):
    switchboard.note_change(tmp_path, "A made-up\nchange " + "x" * 400, by="made-up owner")
    (change,) = _ask(tmp_path)["changes"]
    assert "\n" not in change["what"] and len(change["what"]) == 200
    assert change["what"].startswith("A made-up change x") and change["by"] == "made-up owner"


def test_a_bad_line_is_skipped(tmp_path):
    switchboard.note_change(tmp_path, "Made-up change before")
    with (tmp_path / switchboard.CHANGES_FILE).open("a", encoding="utf-8") as f:
        f.write("not json\n[1, 2]\n" + json.dumps({"ts": "2026-12-11T10:00:00+00:00"}) + "\n")
    switchboard.note_change(tmp_path, "Made-up change after")
    assert [c["what"] for c in _ask(tmp_path)["changes"]] == ["Made-up change after",
                                                              "Made-up change before"]


def test_a_file_with_no_valid_line_gives_no_changes(tmp_path):
    (tmp_path / switchboard.CHANGES_FILE).write_text("not json\n\n", encoding="utf-8")
    assert _ask(tmp_path)["changes"] is None


def test_note_change_never_raises(tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("made up", encoding="utf-8")
    switchboard.note_change(blocked / "home", "Made-up change")   # the home cannot be made
    assert blocked.read_text(encoding="utf-8") == "made up"


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

def test_records_sum_real_file_sizes(tmp_path, monkeypatch):
    home = _home(tmp_path)
    (home / "state.db").write_bytes(b"m" * 100)
    (home / "state.db-wal").write_bytes(b"w" * 20)
    (home / "self" / "deep").mkdir(parents=True)
    (home / "self" / "self.db").write_bytes(b"s" * 30)
    (home / "self" / "deep" / "made-up.json").write_bytes(b"j" * 5)
    (home / "traces").mkdir()
    (home / "traces" / "made-up-day.jsonl").write_bytes(b"t" * 7)
    backups = tmp_path / ".made-up-backups"
    backups.mkdir()
    (backups / "alfred-made-up.tar.gz").write_bytes(b"b" * 11)
    monkeypatch.setattr(switchboard, "_backup_folder", lambda: backups)
    records = _ask(home)["records"]
    assert records["rows"] == [
        {"key": "memory", "label": "Memory about you", "bytes": 120},
        {"key": "library", "label": "Fox's reference room", "bytes": 35},
        {"key": "logbook", "label": "Logbook", "bytes": 7},
        {"key": "backups", "label": "Backups", "bytes": 11}]   # no training record on this home
    assert records["total_bytes"] == 173
    (home / "corpus").mkdir()
    (home / "corpus" / "2026-12.jsonl").write_bytes(b"c" * 3)
    records = _ask(home)["records"]
    assert {"key": "record", "label": "Training record", "bytes": 3} in records["rows"]
    assert records["total_bytes"] == 176


def test_backups_far_from_the_home_are_not_counted(tmp_path, monkeypatch):
    home = _home(tmp_path)
    (home / "state.db").write_bytes(b"m" * 4)
    far = tmp_path / "elsewhere" / ".made-up-backups"
    far.mkdir(parents=True)
    (far / "alfred-made-up.tar.gz").write_bytes(b"b" * 11)
    monkeypatch.setattr(switchboard, "_backup_folder", lambda: far)
    assert _ask(home)["records"] == {"total_bytes": 4, "rows": [
        {"key": "memory", "label": "Memory about you", "bytes": 4}]}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def _rows(out: dict, agent: str) -> dict[str, str]:
    return {r["work"]: r["model"] for r in out["models"]["rows"] if r["agent"] == agent}


def test_models_rows_carry_the_set_models_and_the_tree_sizes(tmp_path):
    out = _ask(tmp_path)
    models = out["models"]
    assert all(set(r) == {"agent", "work", "model", "why"} and r["why"] and r["model"]
               for r in models["rows"])
    assert _rows(out, "alfred") == {"Conversation": "made-up-model", "Small jobs": "made-up-small"}
    fox = _rows(out, "fox")
    assert {fox["Tiny slice"], fox["Small slice"], fox["Large slice"]} == set(tree.SIZES.values())
    assert fox["Tiny slice"] == tree.SIZES["tiny"] and fox["Large slice"] == tree.SIZES["large"]
    assert fox["Slice review"] == tree.REVIEW_MODEL
    assert "Hard or design build" not in fox      # no build starts on Fable (2026-12-11)
    assert switchboard.jobs.pick_model("design the made-up widget") == switchboard.jobs.OPUS
    assert fox["Short mechanical build"] == switchboard.jobs.pick_model("fix a made-up typo")
    assert fox["Any other build"] == switchboard.jobs.pick_model("add a made-up widget")
    assert models["retry"] == list(tree.LADDER) and models["routing"] == "shadow"


def test_the_routing_rows_appear_only_when_routing_is_on_a_claude_route(tmp_path, monkeypatch):
    claude = {**INFO, "provider": model_router.CLAUDE_PROVIDERS[0]}
    sizes = {"Quick messages": model_router.TABLE["quick"],
             "Everyday messages": model_router.TABLE["standard"],
             "Deep work": model_router.TABLE["deep"]}
    monkeypatch.setenv(model_router.MODE_ENV, "on")
    assert not set(sizes) & set(_rows(_ask(tmp_path), "alfred"))   # not a Claude route
    monkeypatch.setattr(switchboard.settings_api, "settings_info", lambda: claude)
    out = _ask(tmp_path)
    alfred = _rows(out, "alfred")
    assert out["models"]["routing"] == "on"
    assert {work: alfred[work] for work in sizes} == sizes
    assert alfred["Voice calls"] == model_router.call_model()
    monkeypatch.setenv(model_router.CALL_ENV, "made-up-call-model")
    assert _rows(_ask(tmp_path), "alfred")["Voice calls"] == "made-up-call-model"
    monkeypatch.setenv(model_router.MODE_ENV, "shadow")
    alfred = _rows(_ask(tmp_path), "alfred")
    assert not set(sizes) & set(alfred) and alfred["Voice calls"] == "made-up-call-model"
    monkeypatch.setenv(model_router.MODE_ENV, "off")
    out = _ask(tmp_path)
    assert out["models"]["routing"] == "off"
    assert set(_rows(out, "alfred")) == {"Conversation", "Small jobs"}
    monkeypatch.setenv(model_router.MODE_ENV, "on")
    monkeypatch.setenv(model_router.MANUAL_ENV, "1")   # a model pinned by hand answers instead
    assert set(_rows(_ask(tmp_path), "alfred")) == {"Conversation", "Small jobs"}


def test_models_still_list_fox_when_the_settings_cannot_be_read(tmp_path, monkeypatch):
    def broken():
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(switchboard.settings_api, "settings_info", broken)
    out = _ask(tmp_path)
    assert _rows(out, "alfred") == {} and _rows(out, "fox")["Slice review"] == tree.REVIEW_MODEL
    assert out["paid"] is None   # the route is unknown without the provider


# ---------------------------------------------------------------------------
# Paid by
# ---------------------------------------------------------------------------

def test_paid_reads_the_limit_from_env_and_the_builders_from_the_pool(tmp_path, monkeypatch):
    paid = _ask(tmp_path, env={pricing.DAILY_ENV: "2_000_000"})["paid"]
    assert set(paid) == {"route", "plan_available", "limit", "tokens_today", "builders",
                         "supervisor"}
    assert paid["limit"] == 2_000_000 and paid["builders"] == pool.WORKERS
    assert paid["route"] == "api" and isinstance(paid["plan_available"], bool)
    assert _ask(tmp_path)["paid"]["limit"] is None
    monkeypatch.setattr(switchboard.settings_api, "settings_info",
                        lambda: {**INFO, "provider": switchboard.plan_route.PROVIDER})
    assert _ask(tmp_path)["paid"]["route"] == "plan"


def test_tokens_today_are_the_days_input_and_output(tmp_path):
    home = _home(tmp_path)
    (home / "corpus").mkdir()
    rows = [{"episode_id": "made-up-1", "ts": NOW.isoformat(), "tokens": {"in": 100, "out": 20}},
            {"episode_id": "made-up-2", "ts": NOW.isoformat(), "tokens": {"in": 7, "out": 3}},
            {"episode_id": "made-up-3", "ts": (NOW - timedelta(days=2)).isoformat(),
             "tokens": {"in": 999, "out": 999}}]
    (home / "corpus" / "2026-12.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    before = _names(home)
    assert _ask(home)["paid"]["tokens_today"] == 130
    assert _names(home) == before


def test_the_supervisor_row_is_its_newest_log_line(tmp_path):
    home = _home(tmp_path)
    log = home / switchboard.SUPERVISOR_LOG
    log.parent.mkdir()
    log.write_text(json.dumps({"ts": "2026-12-11T09:00:00+00:00", "event": "restarting",
                               "reason": "made up"}) + "\n"
                   + json.dumps({"ts": "2026-12-11T09:01:00+00:00", "event": "live",
                                 "commit": "made-up"}) + "\nnot json\n", encoding="utf-8")
    assert _ask(home)["paid"]["supervisor"] == {"ts": "2026-12-11T09:01:00+00:00", "event": "live"}


# ---------------------------------------------------------------------------
# What they may do
# ---------------------------------------------------------------------------

def _ladder_home(tmp_path: Path) -> Path:
    """A home with a ladder: notes on draft, 20 clean calendar approvals over
    15 and a half days, and a note approved and then declined."""
    home = _home(tmp_path)
    (home / ladder.FILE).write_text(json.dumps({"rungs": {"notes": "draft"}}), encoding="utf-8")
    approvals.Store(home)   # the real schema
    start = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    rows = [("create_event", json.dumps({"title": f"made-up {n}"}),
             (start + timedelta(hours=n * 19.6)).isoformat(timespec="seconds"), "approved")
            for n in range(20)]
    rows += [("save_note", json.dumps({"text": "made up"}), start.isoformat(), "approved"),
             ("save_note", json.dumps({"text": "made up"}),
              (start + timedelta(days=1)).isoformat(), "declined"),
             ("create_event", json.dumps({"title": "made-up waiting"}), start.isoformat(),
              "pending")]
    with sqlite3.connect(home / approvals.FILE) as conn:
        conn.executemany("INSERT INTO requests (tool, args, created_at, decided_at, status) "
                         "VALUES (?, ?, ?, ?, ?)", [(t, a, when, when, s) for t, a, when, s in rows])
    conn.close()
    return home


def test_may_passes_the_ladders_classes_on_a_home_that_has_a_ladder(tmp_path):
    home = _ladder_home(tmp_path)
    before = (home / approvals.FILE).read_bytes()
    names = _names(home)
    may = _ask(home)["may"]
    assert (home / approvals.FILE).read_bytes() == before and _names(home) == names
    assert set(may) == {"enabled", "rungs", "after", "over_days", "classes"}
    assert may["enabled"] is True and may["rungs"] == list(ladder.RUNGS)
    assert may["after"] == ladder.PROMOTE_AFTER and may["over_days"] == ladder.PROMOTE_DAYS
    own = ladder.panel(home, True)["classes"]   # the ladder's own answer, read after ours
    assert may["classes"] == [{**c, "days": int(c["days"])} for c in own]
    by = {c["klass"]: c for c in may["classes"]}
    assert set(by) == set(ladder.CLASSES)
    assert by["calendar"] == {"klass": "calendar", "label": "Calendar", "covers": "create_event",
                              "capped": "", "rung": "ask", "count": 20, "days": 15,
                              "proposed": True}
    assert by["notes"]["rung"] == "draft" and by["notes"]["count"] == 0
    assert all(type(c["days"]) is int and type(c["count"]) is int for c in may["classes"])


def test_may_says_whether_the_ladder_is_in_force(tmp_path, monkeypatch):
    home = _ladder_home(tmp_path)
    monkeypatch.setattr(switchboard.config, "load_settings",
                        lambda: SimpleNamespace(ladder=True, approvals=False))
    assert _ask(home)["may"]["enabled"] is False


def test_may_with_only_a_ladder_file_counts_nothing_and_makes_no_queue(tmp_path):
    home = _home(tmp_path)
    (home / ladder.FILE).write_text(json.dumps({"rungs": {"calendar": "read"}}), encoding="utf-8")
    may = _ask(home)["may"]
    by = {c["klass"]: c for c in may["classes"]}
    assert by["calendar"]["rung"] == "read" and by["calendar"]["count"] == 0
    assert _names(home) == [ladder.FILE]


# ---------------------------------------------------------------------------
# Voices
# ---------------------------------------------------------------------------

def test_voices_show_foxs_voice_once_his_folder_exists(tmp_path):
    home = _home(tmp_path)
    folder = fox_voice.folder(home)
    folder.mkdir(parents=True)
    assert _ask(home)["voices"] == {"alfred": None, "fox": {"ready": False, "chosen": None}}
    (folder / fox_voice.MARKER).write_text("made up\n", encoding="utf-8")
    (folder / "ref.wav").write_bytes(b"made up")
    (folder / "chosen.json").write_text(json.dumps({"pick": "A", "variant": "half",
                                                    "at": "2026-12-10T10:00:00+00:00"}),
                                        encoding="utf-8")
    names = _names(home)
    assert _ask(home)["voices"] == {"alfred": None, "fox": {"ready": True, "chosen": "half"}}
    assert _names(home) == names


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------

def test_services_use_the_swapped_probe(tmp_path, house):
    out = _ask(tmp_path)["services"]
    assert out["rows"] == [{"key": "lamp", "label": "Lamp", "on": True},
                           {"key": "kettle", "label": "Kettle", "on": False},
                           {"key": "widget", "label": "Widget", "on": None},
                           {"key": "scheduler", "label": "Scheduler", "on": False}]
    assert out["running"] == 1
    assert house == [UP, DOWN]   # a service with no address is not asked


def test_services_add_the_scheduler_from_env_and_the_phone_link(tmp_path):
    key = phone.add(tmp_path, "made-up-phone")
    out = _ask(tmp_path, env={"ESTATE_SCHEDULER": "on"})["services"]
    assert out["rows"][-2:] == [{"key": "scheduler", "label": "Scheduler", "on": True},
                                {"key": "phone", "label": "Phone link", "on": True}]
    assert out["running"] == 3 and key not in json.dumps(out)


# ---------------------------------------------------------------------------
# Phone
# ---------------------------------------------------------------------------

def test_phone_lists_a_made_up_key_by_name_and_never_its_digest(tmp_path):
    key = phone.add(tmp_path, "made-up-phone")
    phone.add(tmp_path, "made-up-old-phone")
    phone.revoke(tmp_path, "made-up-old-phone")
    stored = json.loads((tmp_path / phone.PHONES).read_text(encoding="utf-8"))["phones"]
    out = _ask(tmp_path)
    assert out["phone"]["linked"] is True
    assert [k["name"] for k in out["phone"]["keys"]] == ["made-up-phone"]
    assert out["phone"]["keys"][0] == {"name": "made-up-phone", "added": stored[0]["added"]}
    text = json.dumps(out, default=str)
    assert key not in text and all(p["hash"] not in text for p in stored)
    phone.revoke(tmp_path, "made-up-phone")
    assert _ask(tmp_path)["phone"] == {"linked": False, "keys": []}


# ---------------------------------------------------------------------------
# One panel at a time
# ---------------------------------------------------------------------------

def test_a_failing_panel_is_null_and_the_rest_still_answer(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    switchboard.note_change(tmp_path, "Made-up change")
    phone.add(tmp_path, "made-up-phone")
    monkeypatch.setattr(switchboard.services, "load", broken)
    monkeypatch.setattr(switchboard.phone, "listing", broken)
    out = _ask(tmp_path)
    assert set(out) == KEYS
    assert out["services"] is None and out["phone"] is None
    assert out["changes"][0]["what"] == "Made-up change"
    assert out["models"]["rows"] and out["paid"]["builders"] == pool.WORKERS
    assert json.loads(json.dumps(out, default=str)) == out


def test_the_whole_payload_survives_json(tmp_path):
    home = _ladder_home(tmp_path)
    switchboard.note_change(home, "Made-up change")
    phone.add(home, "made-up-phone")
    fox_voice.folder(home).mkdir(parents=True)
    (home / "traces").mkdir()
    (home / "traces" / "made-up-day.jsonl").write_text("{}\n", encoding="utf-8")
    out = _ask(home, env={pricing.DAILY_ENV: "1000"}, fox_busy=True)
    assert set(out) == KEYS
    assert all(out[panel] is not None for panel in KEYS - {"quiet"})
    assert json.loads(json.dumps(out, default=str)) == out
