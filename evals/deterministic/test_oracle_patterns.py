"""Reading the tea leaves: recurrence and the Sunday digest (decision 0107, Oracle step 7).

One mention is noise; a topic from two or more sources three weeks running
is a pattern. Counted by code from the editor's topic labels.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from estate.runtime.oracle import editor, patterns, store

TODAY = date(2026, 12, 13)   # a Sunday


def _finding(home, topic, when: date, site="a.example"):
    with store.connect(home) as conn:
        conn.execute("INSERT INTO findings (desk, claim, source_url, source_type, key, place, topic, created_at) "
                     "VALUES ('ai', 'c', ?, 'primary', ?, 'shelf', ?, ?)",
                     (f"https://{site}/x", f"{site}/x/{when}", topic,
                      datetime.combine(when, datetime.min.time()).isoformat()))


def test_topic_labels_are_normalised():
    assert editor.topic_key("  Agent-Memory, Benchmarks! ") == "agent memory benchmarks"
    assert editor.topic_key(None) == "" and len(editor.topic_key("x" * 99)) == 40


def test_one_mention_is_noise(tmp_path):
    _finding(tmp_path, "agent memory", TODAY)
    rec = patterns.recurrence(tmp_path, "agent memory", TODAY)
    assert rec == {"weeks": 1, "sites": 1, "mentions": 1} and patterns.note(rec) == ""


def test_three_weeks_running_from_two_sources_is_a_pattern(tmp_path):
    for weeks_ago, site in ((0, "a.example"), (1, "b.example"), (2, "a.example")):
        _finding(tmp_path, "agent memory", TODAY - timedelta(weeks=weeks_ago), site)
    rec = patterns.recurrence(tmp_path, "agent memory", TODAY)
    assert rec["weeks"] == 3 and rec["sites"] == 2
    assert patterns.note(rec).startswith("Week 3 running") and "A pattern now." in patterns.note(rec)
    assert [t for t, _ in patterns.patterns(tmp_path, TODAY)] == ["agent memory"]


def test_a_gap_breaks_the_run_and_one_source_is_not_a_pattern(tmp_path):
    for weeks_ago in (0, 2, 3):
        _finding(tmp_path, "voice latency", TODAY - timedelta(weeks=weeks_ago), "b.example")
    rec = patterns.recurrence(tmp_path, "voice latency", TODAY)
    assert rec["weeks"] == 1 and "Not yet a pattern" in patterns.note(rec)
    for weeks_ago in (0, 1, 2):
        _finding(tmp_path, "one site", TODAY - timedelta(weeks=weeks_ago), "c.example")
    assert "one site" not in [t for t, _ in patterns.patterns(tmp_path, TODAY)]


def test_the_sunday_digest_lists_the_week_and_its_patterns(tmp_path):
    with store.connect(tmp_path) as conn:
        conn.execute("INSERT INTO brief_items (day, desk, headline, why_it_matters, rests_on, created_at) "
                     "VALUES ('2026-12-10', 'ai', 'A paper', 'w', 'paper', ?)", (store.now(),))
        conn.execute("INSERT INTO brief_items (day, desk, headline, why_it_matters, rests_on, created_at) "
                     "VALUES ('2026-12-01', 'ai', 'Last week', 'w', 'paper', ?)", (store.now(),))
    path = patterns.digest(tmp_path, TODAY)
    text = path.read_text()
    assert path.name == "2026-W50.md"
    assert "A paper" in text and "Last week" not in text and "None this week" in text


def test_the_night_run_notes_recurrence_and_writes_the_digest_on_sunday(tmp_path):
    from evals.deterministic.test_oracle_night import SUN, Fake
    from evals.deterministic.test_oracle_night import _run as night_run

    night_run(tmp_path, SUN, runner=Fake(per_desk=2))
    assert (store.folder(tmp_path) / "digests" / "2026-W50.md").is_file()
