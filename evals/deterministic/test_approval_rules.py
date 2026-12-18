"""DETERMINISTIC EVAL: the owner's policy rules in front of the approval queue (decision 0015).

A rule is (tool glob, argument pattern) -> allow, ask or deny, kept in the
`rules` table of <home>/approvals.db and edited on the Approvals page. The
gate consults them before asking. Deny beats ask beats allow; a ladder rung
that refuses still refuses.
"""

from pathlib import Path

import pytest

from estate.runtime import approvals, ladder

ROOT = Path(__file__).resolve().parents[2]


class Reg:
    def __init__(self):
        self.ran = []

    def execute(self, name, args, notify=None):
        self.ran.append((name, args))
        return f"ran {name}"

    def schemas(self):
        return []


@pytest.fixture
def home(tmp_path):
    return tmp_path


def _gate(home, **kw):
    reg = Reg()
    return reg, approvals.Gate(reg, home, turn_id="t1", **kw)


def test_a_deny_rule_refuses_and_queues_nothing(home):
    approvals.Store(home).add_rule("send_message", "to=*@evil.example", "deny")
    reg, gate = _gate(home)
    out = gate.execute("send_message", {"to": "boss@evil.example", "body": "hi"})
    assert out.startswith("Refused by the owner's rule") and "do not call it again" in out
    assert reg.ran == [] and approvals.Store(home).all() == []
    # another recipient does not match, so it queues as before
    assert "Queued" in gate.execute("send_message", {"to": "sam@example.com", "body": "hi"})


def test_an_allow_rule_runs_the_write_and_records_it(home):
    approvals.Store(home).add_rule("create_event", "title=Gym*", "allow")
    _, gate = _gate(home)
    assert gate.execute("create_event", {"title": "Gym session", "start": "2026-12-09T07:00"}) == "ran create_event"
    rows = approvals.Store(home).all()
    assert [r["status"] for r in rows] == ["allowed"] and rows[0]["result"] == "ran create_event"
    assert "Queued" in gate.execute("create_event", {"title": "Dentist", "start": "2026-12-09T09:00"})


def test_deny_wins_over_allow_and_ask(home):
    store = approvals.Store(home)
    store.add_rule("*", "*", "allow")
    store.add_rule("send_*", "", "ask")
    store.add_rule("send_message", "body=*password*", "deny")
    rule = approvals.rule_for(store.rules(), "send_message", {"to": "a", "body": "my PASSWORD is"})
    assert rule["action"] == "deny"
    assert approvals.rule_for(store.rules(), "send_message", {"to": "a", "body": "hello"})["action"] == "ask"
    assert approvals.rule_for(store.rules(), "create_event", {"title": "x"})["action"] == "allow"


def test_a_list_argument_matches_on_any_item(home):
    approvals.Store(home).add_rule("create_event", "attendees=*@rival.example", "deny")
    rules = approvals.Store(home).rules()
    assert approvals.rule_for(rules, "create_event", {"attendees": ["a@x.com", "b@rival.example"]})
    assert approvals.rule_for(rules, "create_event", {"attendees": ["a@x.com"]}) is None


def test_an_unreadable_rules_file_lets_writes_ask(home, monkeypatch):
    import sqlite3

    def broken(self):
        raise sqlite3.DatabaseError("file is not a database")
    monkeypatch.setattr(approvals.Store, "rules", broken)
    _, gate = _gate(home)
    assert "Queued" in gate.execute("send_message", {"to": "a", "body": "b"})
    assert gate.execute("list_events", {}) == "ran list_events"


def test_an_ask_rule_queues_even_a_read(home):
    approvals.Store(home).add_rule("list_events", "", "ask")
    reg, gate = _gate(home)
    assert "Queued" in gate.execute("list_events", {})
    assert reg.ran == []


def test_a_refusing_rung_beats_an_allow_rule(home, monkeypatch):
    approvals.Store(home).add_rule("create_event", "*", "allow")
    ladder.set_rung(home, "calendar", ladder.READ)
    reg, gate = _gate(home, ladder=True)
    assert gate.execute("create_event", {"title": "x", "start": "2026-12-09T07:00"}).startswith("Refused")
    assert reg.ran == []


def test_a_bad_rule_is_refused_with_a_reason(home):
    store = approvals.Store(home)
    with pytest.raises(approvals.Refused, match="allow, ask or deny"):
        store.add_rule("send_message", "", "maybe")
    with pytest.raises(approvals.Refused, match="field=glob"):
        store.add_rule("send_message", "no equals sign", "deny")
    with pytest.raises(approvals.Refused, match="tool"):
        store.add_rule("", "", "deny")
    rid = store.add_rule("send_message", "to=*", "deny")
    assert store.remove_rule(rid) and store.rules() == []


def test_the_rules_are_listed_and_editable_on_the_approvals_page(home):
    approvals.Store(home).add_rule("send_message", "to=*@evil.example", "deny")
    assert "rules" not in approvals.listing(home), "the phone door's listing does not carry them"
    dash = (ROOT / "estate/ops/dashboard.py").read_text(encoding="utf-8")
    assert '"rules": approvals.Store(settings.home).rules()' in dash
    js = (ROOT / "estate/ops/static/views/approvals.js").read_text(encoding="utf-8")
    assert '"/api/approval-rules": approval_rules_action' in dash
    assert "/api/approval-rules" in js and "function lgRuleAdd" in js and "allowed:" in js
