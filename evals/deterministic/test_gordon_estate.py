"""Gordon's Estate inspection (decision 0118): lint, dead code, sprawl, Fox's
builds and Alfred's tool failures, decided by code with no model.

Every repo is a fixture in a temporary folder and every command is a fake;
nothing runs ruff or git against the real checkout.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from estate.runtime import approvals, jobs, scheduler
from estate.runtime.gordon import estate, profile, store

NOW = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)


def _repo(tmp_path, extra: dict[str, str] | None = None):
    repo = tmp_path / "repo"
    files = {"estate/used.py": "def helper():\n    return 1\n",
             "estate/caller.py": "from estate.used import helper\n\nprint(helper())\n",
             "evals/test_x.py": "def test_x():\n    assert True\n"}
    files.update(extra or {})
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    return repo


def _cmd(lint=(0, "[]"), numstat=(0, ""), diff=(0, ""), names=(0, "")):
    calls = []

    def run(cmd):
        calls.append(cmd)
        if "check" in cmd:
            return lint
        if "--unified=0" in cmd:
            return diff
        return names if "--name-status" in cmd else numstat
    run.calls = calls
    return run


def _run(tmp_path, repo, cmd=None, now=NOW):
    return estate.run(tmp_path / "home", now, repo=repo, cmd=cmd or _cmd())


def _row(found, item):
    return next(r for r in found["rows"] if r[1] == item)


def test_the_commands_are_fixed_and_only_read():
    lint = profile.estate_command("lint")
    assert lint[-7:] == ["check", "--no-cache", "--output-format", "json", "estate", "evals", "scripts"]
    assert "--fix" not in lint and "--no-cache" in lint
    assert profile.estate_command("numstat", "abc1234")[:2] == ["git", "show"]
    with pytest.raises(ValueError):
        profile.estate_command("numstat", "main; rm -rf /")
    with pytest.raises(ValueError):
        profile.estate_command("push")
    for kind in ("diff", "names"):
        assert profile.estate_command(kind, "abc1234")[:2] == ["git", "show"]
        with pytest.raises(ValueError):
            profile.estate_command(kind, "HEAD --output=/tmp/x")
    assert "--unified=0" in profile.estate_command("diff", "abc1234")
    assert "--name-status" in profile.estate_command("names", "abc1234")


def test_lint_errors_are_a_fail_with_file_and_line(tmp_path):
    repo = _repo(tmp_path)
    errors = [{"filename": f"{repo}/estate/caller.py", "location": {"row": 3}, "code": "F401"}]
    found = _run(tmp_path, repo, _cmd(lint=(1, json.dumps(errors))))
    verdict, evidence = _row(found, "lint")[2:4]
    assert verdict == "fail" and evidence == ["estate/caller.py:3 F401"]


def test_lint_that_cannot_run_is_cannot_tell_never_a_pass(tmp_path):
    found = _run(tmp_path, _repo(tmp_path), _cmd(lint=(-1, "FileNotFoundError: uvx")))
    assert _row(found, "lint")[2] == "cannot_tell"


def test_a_name_used_nowhere_is_dead_and_one_used_once_is_not(tmp_path):
    repo = _repo(tmp_path, {"estate/orphan.py": "def never_called():\n    return 2\n\n\nclass Unused:\n    pass\n"})
    dead = estate.dead_names(repo)
    assert dead == ["estate/orphan.py:1 never_called", "estate/orphan.py:5 Unused"]
    assert not any("helper" in d for d in dead)


def test_dead_code_and_sprawl_are_judged_against_the_last_inspection(tmp_path):
    repo = _repo(tmp_path, {"estate/orphan.py": "def old_dead():\n    return 2\n"})
    first = _run(tmp_path, repo)
    assert _row(first, "dead code")[2] == "cannot_tell"            # the baseline
    second = _run(tmp_path, repo, now=NOW + timedelta(days=1))
    assert _row(second, "dead code")[2] == "pass"                  # old debt does not show red daily
    (repo / "estate" / "orphan2.py").write_text("def new_dead():\n    return 3\n")
    third = _run(tmp_path, repo, now=NOW + timedelta(days=2))
    verdict, evidence = _row(third, "dead code")[2:4]
    assert verdict == "fail" and evidence == ["estate/orphan2.py:1 new_dead"]


def test_a_new_long_function_and_a_new_big_file_are_fails(tmp_path):
    repo = _repo(tmp_path)
    _run(tmp_path, repo)
    body = "\n".join(f"    x{i} = {i}" for i in range(estate.FUNC_MAX + 5))
    (repo / "estate" / "caller.py").write_text(f"def sprawling():\n{body}\n    return x0\n\nsprawling()\n"
                                               + "\n" * estate.FILE_MAX)
    found = _run(tmp_path, repo, now=NOW + timedelta(days=1))
    assert _row(found, "long functions")[2] == "fail"
    assert _row(found, "big files")[2] == "fail"


def test_a_function_that_only_moved_or_grew_is_the_same_offender():
    before = ["estate/a.py:10 run (90 lines)"]
    assert estate.against(["estate/a.py:40 run (120 lines)"], before, "long functions")[0] == "pass"


def _job(home, merge_commit="abc1234", files=("estate/x.py",), updated=NOW - timedelta(hours=2)):
    home.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(home / "state.db")
    jobs.ensure(conn)
    jid = jobs.create(conn, "Build it")
    conn.execute("UPDATE jobs SET pr = 61, merge_commit = ?, status = ?, updated_at = ? WHERE id = ?",
                 (merge_commit, jobs.LIVE, updated.isoformat(), jid))
    conn.commit()
    jobs.record_slice(conn, jid, {"name": "one", "files": list(files)})
    conn.close()
    return jid


def test_a_fox_build_that_strays_or_skips_tests_is_a_fail(tmp_path):
    home = tmp_path / "home"
    _job(home)
    stat = "40\t2\testate/x.py\n12\t0\testate/ops/dashboard.py\n"
    found = _run(tmp_path, _repo(tmp_path), _cmd(numstat=(0, stat)))
    subject, _item, verdict, evidence, _ = next(r for r in found["rows"] if r[1] == "fox build")
    assert subject == "job 1 (PR 61)" and verdict == "fail"
    assert "outside its slices: estate/ops/dashboard.py" in evidence
    assert any("no change under evals/" in e for e in evidence)


def test_a_fox_build_inside_its_slices_with_a_test_passes(tmp_path):
    home = tmp_path / "home"
    _job(home, files=("estate/x.py", "evals/deterministic/test_x.py"))
    stat = "40\t2\testate/x.py\n20\t0\tevals/deterministic/test_x.py\n3\t0\tdocs/PORT_LOG.md\n"
    found = _run(tmp_path, _repo(tmp_path), _cmd(numstat=(0, stat)))
    assert next(r for r in found["rows"] if r[1] == "fox build")[2] == "pass"


def test_an_old_build_is_not_inspected_again_and_no_commit_is_cannot_tell(tmp_path):
    home = tmp_path / "home"
    _job(home, updated=NOW - timedelta(days=3))
    _job(home, merge_commit="")
    found = _run(tmp_path, _repo(tmp_path))
    builds = [r for r in found["rows"] if r[1] == "fox build"]
    assert [(r[0], r[2]) for r in builds] == [("job 2 (PR 61)", "cannot_tell")]


def _trace(home, events):
    (home / "traces").mkdir(parents=True, exist_ok=True)
    (home / "traces" / "2026-12-11.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")


def test_alfred_fails_when_too_many_tool_calls_fail_or_requests_go_stale(tmp_path):
    home = tmp_path / "home"
    at = (NOW - timedelta(hours=1)).isoformat()
    events = [{"type": "turn_start", "turn_id": "t1", "ts": at, "agent": "alfred"}]
    events += [{"type": "tool", "turn_id": "t1", "tool": "web_search", "ts": at, "ok": i > 2, "output": "x"}
               for i in range(10)]
    _trace(home, events)
    approvals.Store(home)
    conn = sqlite3.connect(home / "approvals.db")
    conn.execute("INSERT INTO requests (tool, args, turn_id, summary, created_at, status) "
                 "VALUES ('send_message', '{}', 't0', 's', ?, 'pending')", ((NOW - timedelta(days=5)).isoformat(),))
    conn.commit()
    conn.close()
    verdict, evidence = _row(_run(tmp_path, _repo(tmp_path)), "tight ship")[2:4]
    assert verdict == "fail"
    assert evidence[0] == "3 of 10 tool calls failed (30%)"
    assert evidence[1].startswith("in-tray request 1 (send_message) waiting since")


def test_alfred_passes_a_clean_day(tmp_path):
    home = tmp_path / "home"
    at = (NOW - timedelta(hours=1)).isoformat()
    _trace(home, [{"type": "turn_start", "turn_id": "t1", "ts": at},
                  {"type": "tool", "turn_id": "t1", "tool": "web_search", "ts": at, "ok": True, "output": "x"}])
    assert _row(_run(tmp_path, _repo(tmp_path)), "tight ship")[2] == "pass"


def test_verdicts_and_a_report_go_to_his_store_only(tmp_path):
    repo = _repo(tmp_path)
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    found = _run(tmp_path, repo)
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before
    assert found["report"].parent == store.folder(tmp_path / "home") / "reports"
    rows = store.verdicts(tmp_path / "home", check="estate")
    assert {r["item"] for r in rows} >= {"lint", "dead code", "big files", "long functions", "tight ship"}
    assert all(r["deterministic"] for r in rows)


def test_the_scheduler_runs_it_daily():
    assert scheduler.BUILTINS["gordon_estate"][0] == 24 * 60


# ---- the watchdog and spend ------------------------------------------------------------

def test_a_late_or_failed_scheduled_check_is_a_fail(tmp_path):
    from estate.runtime.scheduler import NUDGES_FILE, Nudges

    home = tmp_path / "home"
    home.mkdir()
    s = Nudges(home)
    s.set_run("gordon_claims", NOW - timedelta(days=3))          # due daily: late
    s.set_run("oracle_night", NOW - timedelta(minutes=10))       # on time
    s.add("tokens_over", "failed:2026-12-11", "The tokens_over check failed.", NOW - timedelta(hours=2))
    verdict, evidence = estate.watchdog(home, NOW)[:2]
    assert verdict == "fail"
    assert any(e.startswith("gordon_claims last ran") for e in evidence)
    assert any(e.startswith("tokens_over failed") for e in evidence)
    assert not any("oracle_night" in e for e in evidence)
    assert (home / NUDGES_FILE).is_file()


def test_no_scheduler_record_is_cannot_tell(tmp_path):
    assert estate.watchdog(tmp_path, NOW)[0] == "cannot_tell"


def test_a_failed_night_run_of_donnas_is_a_fail(tmp_path):
    from estate.runtime.oracle import store as ostore
    from estate.runtime.scheduler import Nudges

    Nudges(tmp_path).set_run("oracle_night", NOW)
    with ostore.connect(tmp_path) as conn:
        conn.execute("INSERT INTO runs (kind, desk, status, note, started_at) VALUES "
                     "('night', '2026-12-11', 'failed', 'TimeoutError', ?)", ((NOW - timedelta(hours=1)).isoformat(),))
    verdict, evidence = estate.watchdog(tmp_path, NOW)[:2]
    assert verdict == "fail" and "Donna's night run" in evidence[0]


def _usage(home, rows):
    home.mkdir(parents=True, exist_ok=True)
    (home / "usage.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_an_agent_that_spends_far_over_its_usual_day_is_a_fail(tmp_path):
    rows = [{"ts": (NOW - timedelta(days=d)).isoformat(), "agent": "fox", "in": 500_000, "out": 0, "cached": 0}
            for d in range(2, 9)]
    rows += [{"ts": (NOW - timedelta(hours=2)).isoformat(), "agent": "fox", "in": 4_000_000, "out": 10}]
    rows += [{"ts": (NOW - timedelta(hours=2)).isoformat(), "agent": "alfred", "in": 900_000, "out": 0}]
    _usage(tmp_path, rows)
    verdict, evidence = estate.spend(tmp_path, NOW)[:2]
    assert verdict == "fail" and len(evidence) == 1 and evidence[0].startswith("fox: 4,000,010 tokens today")


def test_a_usual_day_passes_and_no_ledger_is_cannot_tell(tmp_path):
    assert estate.spend(tmp_path, NOW)[0] == "cannot_tell"
    rows = [{"ts": (NOW - timedelta(days=d)).isoformat(), "agent": "alfred", "in": 800_000, "out": 0, "cached": 0}
            for d in range(8)]
    _usage(tmp_path, rows)
    assert estate.spend(tmp_path, NOW)[0] == "pass"


def test_old_rows_with_no_cached_count_are_no_baseline(tmp_path):
    """Decision 0233: a week of rows from before "cached" was recorded made
    today's cache-free count look like a spike against nothing comparable."""
    rows = [{"ts": (NOW - timedelta(days=d)).isoformat(), "agent": "fox", "in": 10, "out": 0} for d in range(2, 9)]
    rows += [{"ts": (NOW - timedelta(days=d)).isoformat(), "agent": "fox", "in": 10, "out": 0, "cached": 0}
             for d in (2, 3)]
    rows += [{"ts": (NOW - timedelta(hours=2)).isoformat(), "agent": "fox", "in": 4_000_000, "out": 0, "cached": 0}]
    _usage(tmp_path, rows)
    verdict, _evidence, reason = estate.spend(tmp_path, NOW)
    assert verdict == "cannot_tell" and "Only 2 comparable days" in reason
    assert estate.comparable_week(tmp_path, NOW) == ({"fox": 20}, 2)


# ---- secrets, new packages, the change log and private items (decision 0133) -------------

# Fake keys, built from pieces so that no whole key sits on one line of this file.
ANT_KEY = "sk-ant-" + "api03-" + "Zq9" * 12
GH_TOKEN = "ghp_" + "a1B2c3D4e5" * 4


def _diff(path, *added, start=10, heading=""):
    body = "\n".join(f"+{line}" for line in added)
    return (f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -{start - 1},0 +{start},{len(added)} @@ {heading}\n{body}\n")


def _build_row(tmp_path, item, **outputs):
    _job(tmp_path / "home")
    found = _run(tmp_path, _repo(tmp_path), _cmd(**outputs))
    return next(r for r in found["rows"] if r[1] == item), found["report"].read_text()


def test_a_planted_secret_is_caught_and_its_value_is_never_written_down(tmp_path):
    diff = _diff("estate/x.py", "import os", f'CLIENT = connect("{ANT_KEY}")', "", f'API_TOKEN = "{GH_TOKEN}"',
                 'DB_PASSWORD = "correcthorsebattery9staple"')
    (subject, _item, verdict, evidence, _why), report = _build_row(tmp_path, "secrets and packages", diff=(0, diff))
    assert subject == "job 1 (PR 61)" and verdict == "fail"
    assert evidence == ["estate/x.py:11 Anthropic key", "estate/x.py:13 GitHub token",
                        "estate/x.py:14 long literal given to a secret's name"]
    stored = json.dumps(store.verdicts(tmp_path / "home", check="estate"))
    for secret in (ANT_KEY, GH_TOKEN, "correcthorsebattery9staple"):
        assert secret not in report and secret not in stored


def test_each_kind_of_secret_is_named_and_plain_code_is_not_one():
    kinds = {"sk-" + "x9" * 20: "API key", "AKIA" + "ABCD1234" * 2: "AWS access key",
             "-----BEGIN RSA PRIVATE KEY-----": "private key", ANT_KEY: "Anthropic key"}
    for text, kind in kinds.items():
        assert estate.secret_kind(f"value = '{text}'") == kind
    for plain in ('SNAPSHOT_KEY = "reports/estate-snapshot.json"', 'token = os.environ["ESTATE_TOKEN"]',
                  'cache_key = "a_long_name_with_no_digits"', "max_tokens = 4096", "risk-free = 1"):
        assert estate.secret_kind(plain) == ""


def test_a_fixture_key_under_evals_is_not_flagged_and_the_reason_says_so(tmp_path):
    diff = _diff("evals/deterministic/test_keys.py", f'FAKE = "{ANT_KEY}"') + _diff("estate/x.py", "x = 1")
    (_s, _i, verdict, evidence, why), _report = _build_row(tmp_path, "secrets and packages", diff=(0, diff))
    assert verdict == "pass" and evidence == []
    assert "1 files under evals/ were not searched for secrets" in why


def test_a_lockfile_change_or_a_new_requirement_is_a_fail(tmp_path):
    diff = (_diff("pyproject.toml", '    "leftpad",', start=30, heading="dependencies = [")
            + _diff("pyproject.toml", '    "requests>=2.31",', '    "E501",', start=90, heading="voice = [")
            + _diff("uv.lock", 'name = "leftpad"'))
    (_s, _i, verdict, evidence, _why), _report = _build_row(tmp_path, "secrets and packages", diff=(0, diff))
    assert verdict == "fail"
    assert evidence == ["uv.lock changed: a package was added, removed or moved to another version",
                        "pyproject.toml:30 requirement added: leftpad",
                        "pyproject.toml:90 requirement added: requests"]


def test_a_removed_file_is_not_read_as_added_lines():
    diff = ("diff --git a/estate/old.py b/estate/old.py\ndeleted file mode 100644\n--- a/estate/old.py\n"
            "+++ /dev/null\n@@ -1,2 +0,0 @@\n-x = 1\n-y = 2\n") + _diff("estate/x.py", "+++ b/evals/trick", "z = 3")
    assert estate.added_lines(diff) == [("estate/x.py", 10, "+++ b/evals/trick", ""), ("estate/x.py", 11, "z = 3", "")]


def test_a_removal_or_rename_with_no_port_log_line_is_a_fail(tmp_path):
    names = "D\testate/old.py\nR092\tscripts/a.py\tscripts/b.py\nM\testate/x.py\nD\tdocs/notes.md\n"
    (subject, _i, verdict, evidence, why), _report = _build_row(tmp_path, "change log", names=(0, names))
    assert subject == "job 1 (PR 61)" and verdict == "fail"
    assert evidence == ["removed: estate/old.py", "renamed: scripts/a.py to scripts/b.py"]
    assert "docs/PORT_LOG.md" in why


def test_a_removal_with_a_port_log_line_passes_and_so_does_no_removal(tmp_path):
    names = "D\testate/old.py\nM\tdocs/PORT_LOG.md\n"
    assert _build_row(tmp_path / "a", "change log", names=(0, names))[0][2] == "pass"
    assert _build_row(tmp_path / "b", "change log", names=(0, "M\testate/x.py\n"))[0][2] == "pass"


def test_the_build_checks_follow_the_fox_build_row_with_nothing_to_check(tmp_path):
    home = tmp_path / "home"
    _job(home, updated=NOW - timedelta(days=3))
    _job(home, merge_commit="")
    found = _run(tmp_path, _repo(tmp_path), _cmd(diff=(1, "fatal"), names=(1, "fatal")))
    for item in ("secrets and packages", "change log"):
        assert [(r[0], r[2]) for r in found["rows"] if r[1] == item] == [("job 2 (PR 61)", "cannot_tell")]
    _job(home)
    found = _run(tmp_path, _repo(tmp_path), _cmd(diff=(1, "fatal"), names=(1, "fatal")))
    assert [r[2] for r in found["rows"] if r[0] == "job 3 (PR 61)" and r[1] != "fox build"] == ["cannot_tell"] * 2


HEADLINE = "Mr Nair's  landlord plans to sell the Tanjong Pagar flat"


def _private_item(home, headline=HEADLINE, private=1, at=NOW - timedelta(days=2)):
    from estate.runtime.oracle import store as ostore

    with ostore.connect(home) as conn:
        return conn.execute("INSERT INTO brief_items (day, desk, headline, why_it_matters, rests_on, private, "
                            "created_at) VALUES ('2026-12-09', 'estate', ?, 'w', 'news report', ?, ?)",
                            (headline, private, at.isoformat())).lastrowid


def _reply(home, source, text, at=NOW - timedelta(hours=3)):
    from estate import db
    from estate.memory import log_chat_row

    home.mkdir(parents=True, exist_ok=True)
    conn = db.connect(home)
    row = log_chat_row(conn, "what is new?", text, source=source)
    conn.execute("UPDATE chat_log SET created_at = ? WHERE id >= ?", (at.strftime("%Y-%m-%d %H:%M:%S"), row - 1))
    conn.commit()
    conn.close()
    return row


SAID = "Morning. mr nair's landlord plans\nto sell the tanjong pagar flat, Donna says."


def test_a_private_headline_on_a_shared_channel_is_a_fail_that_quotes_nothing(tmp_path):
    home = tmp_path / "home"
    item = _private_item(home)
    row = _reply(home, "discord", SAID)
    found = _run(tmp_path, _repo(tmp_path))
    subject, _i, verdict, evidence, why = _row(found, "private items")
    assert subject == "alfred" and verdict == "fail"
    assert evidence == [f"chat_log row {row} on discord carries private brief item {item}"]
    written = (found["report"].read_text() + json.dumps(store.verdicts(home, check="estate"))).lower()
    assert "landlord" not in written and "tanjong" not in written and "morning" not in why.lower()


def test_the_same_headline_on_the_phone_or_the_mac_passes(tmp_path):
    _private_item(tmp_path)
    for source in ("phone", "dashboard", "cli", "voice", "oracle", "gordon"):   # the last two: his own talks with them
        _reply(tmp_path, source, SAID)
    assert estate.private_items(tmp_path, NOW)[0] == "pass"


def test_an_old_reply_an_old_item_a_public_item_and_a_short_headline_are_left_alone(tmp_path):
    _private_item(tmp_path, at=NOW - timedelta(days=9))
    _private_item(tmp_path, "A public headline about the weather", private=0)
    _private_item(tmp_path, "Short headline")
    _reply(tmp_path, "discord", SAID + " A public headline about the weather. Short headline.")
    _private_item(tmp_path, "A second private headline, long enough")
    _reply(tmp_path, "whatsapp", "A second private headline, long enough", at=NOW - timedelta(days=2))
    verdict, evidence, why = estate.private_items(tmp_path, NOW)
    assert verdict == "pass" and evidence == []
    assert why.startswith("1 replies on shared channels")


def test_a_missing_chat_log_or_a_missing_oracle_database_is_cannot_tell(tmp_path):
    assert estate.private_items(tmp_path / "empty", NOW)[0] == "cannot_tell"
    only_chat, only_items = tmp_path / "chat", tmp_path / "items"
    _reply(only_chat, "discord", SAID)
    _private_item(only_items)
    assert estate.private_items(only_chat, NOW)[:2] == ("cannot_tell", [])
    assert estate.private_items(only_items, NOW)[:2] == ("cannot_tell", [])
    assert not (only_chat / "oracle").exists() and not (only_items / "state.db").exists()


def test_the_three_new_rows_are_recorded_as_estate_verdicts(tmp_path):
    _job(tmp_path / "home")
    _run(tmp_path, _repo(tmp_path))
    rows = store.verdicts(tmp_path / "home", check="estate")
    assert {r["item"] for r in rows} >= {"secrets and packages", "change log", "private items"}
    assert all(r["deterministic"] for r in rows)


# ---- context creep (decision 0138) ---------------------------------------------------------

def _calls(agent, size, count, *, days=0, hours=2, kind="loop"):
    at = (NOW - timedelta(days=days, hours=hours)).isoformat()
    return [{"ts": at, "agent": agent, "kind": kind, "in": size, "out": 5} for _ in range(count)]


def test_calls_that_grew_far_heavier_than_last_week_are_a_fail(tmp_path):
    _usage(tmp_path, _calls("alfred", 30_000, 40, days=3) + _calls("alfred", 70_000, 25)
           + _calls("fox", 50_000, 40, days=3) + _calls("fox", 55_000, 25))
    verdict, evidence, reason = estate.context(tmp_path, NOW)
    assert verdict == "fail" and len(evidence) == 1
    assert evidence[0] == "alfred: 70,000 tokens into a call today (25 calls), 30,000 last week"
    assert "1 agents carry over 1.5 times" in reason


def test_level_context_passes_and_small_calls_never_fail(tmp_path):
    _usage(tmp_path, _calls("alfred", 30_000, 40, days=3) + _calls("alfred", 33_000, 25)
           + _calls("oracle", 2_000, 40, days=3) + _calls("oracle", 9_000, 25))          # 4.5 times, but tiny
    verdict, evidence = estate.context(tmp_path, NOW)[:2]
    assert verdict == "pass" and len(evidence) == 2


def test_context_is_the_median_of_loop_calls_only(tmp_path):
    # twenty-five small gate calls and one huge loop call must not move a median of loop calls
    _usage(tmp_path, _calls("alfred", 30_000, 40, days=3) + _calls("alfred", 31_000, 25)
           + _calls("alfred", 900_000, 3) + _calls("alfred", 600, 200, kind="gate"))
    verdict, evidence = estate.context(tmp_path, NOW)[:2]
    assert verdict == "pass" and "31,000 tokens into a call today (28 calls)" in evidence[0]


def test_context_with_no_ledger_or_too_few_calls_cannot_be_told(tmp_path):
    assert estate.context(tmp_path, NOW)[0] == "cannot_tell"
    _usage(tmp_path, _calls("fox", 90_000, 30))                                           # no week to compare
    verdict, _, reason = estate.context(tmp_path, NOW)
    assert verdict == "cannot_tell" and "20 calls" in reason


def test_the_inspection_records_a_context_row(tmp_path):
    _usage(tmp_path, _calls("alfred", 30_000, 40, days=3) + _calls("alfred", 70_000, 25))
    out = estate.run(tmp_path, NOW, repo=tmp_path, cmd=lambda kind, ref="": (0, ""))
    row = next(r for r in out["rows"] if r[1] == "context")
    assert row[0] == "estate" and row[2] == "fail"
