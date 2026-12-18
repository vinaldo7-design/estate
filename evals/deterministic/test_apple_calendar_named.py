"""DETERMINISTIC EVAL -- create_event writes to one named Calendar.app calendar.

Alfred used to create a "Alfred" calendar with AppleScript when none existed,
and to fall back to the first writable calendar. AppleScript makes a calendar
under "On My Mac", which never syncs, so events never reached a phone. Now
the calendar is named by ESTATE_APPLE_CALENDAR_NAME, Alfred never creates it,
and a missing calendar is said plainly. `osascript` is stubbed throughout.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from estate import integrations
from estate.config import Settings
from estate.db import connect
from estate.integrations import IntegrationState
from estate.tools import calendar

MISSING = "No calendar called '{name}' in Calendar. Create it under iCloud in Calendar.app, then ask again."


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """A Mac whose osascript is a stub that records each script it is given."""
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.delenv("ESTATE_APPLE_CALENDAR_NAME", raising=False)
    monkeypatch.setattr(calendar.sys, "platform", "darwin")
    monkeypatch.setattr(calendar, "ensure_running", lambda app: None)
    monkeypatch.setattr(integrations, "_HEALTH", None)
    box = SimpleNamespace(scripts=[], reply=SimpleNamespace(returncode=0, stdout="Alfred\n", stderr=""))

    def run(cmd, **kwargs):
        box.scripts.append(cmd[2])
        return box.reply

    monkeypatch.setattr(calendar.subprocess, "run", run)
    return box


def _sync(**kwargs) -> str:
    return calendar.sync_to_apple_calendar("Standup", "2026-08-04T09:00", "2026-08-04T09:30", **kwargs)


def test_the_event_is_written_to_the_default_calendar(mac):
    out = _sync()
    assert out == "Also added to Apple Calendar (calendar 'Alfred')."
    assert 'tell calendar "Alfred"' in mac.scripts[0] and "make new event" in mac.scripts[0]
    assert integrations._health()["apple_calendar"].state is IntegrationState.CONNECTED


def test_the_calendar_is_named_by_the_setting(mac, monkeypatch):
    monkeypatch.setenv("ESTATE_APPLE_CALENDAR_NAME", "Home")
    mac.reply = SimpleNamespace(returncode=0, stdout="Home\n", stderr="")
    assert _sync() == "Also added to Apple Calendar (calendar 'Home')."
    assert 'tell calendar "Home"' in mac.scripts[0] and '"Alfred"' not in mac.scripts[0]
    assert Settings().apple_calendar_name == "Home"


def test_the_setting_defaults_to_alfred(mac):
    assert Settings().apple_calendar_name == "Alfred"
    assert calendar.apple_calendar_name() == "Alfred"


def test_a_missing_calendar_is_said_plainly_and_nothing_is_created(mac):
    mac.reply = SimpleNamespace(returncode=0, stdout=calendar._NO_SUCH_CALENDAR + "\n", stderr="")
    out = _sync()
    assert out == MISSING.format(name="Alfred")
    status = integrations._health()["apple_calendar"]
    assert status.state is IntegrationState.ERROR and "No calendar called 'Alfred'" in status.message


def test_the_script_never_creates_a_calendar_or_picks_another(mac):
    _sync()
    calendar.probe_apple_calendar()
    for script in mac.scripts:
        assert "make new calendar" not in script
        assert "first calendar" not in script and "writable" not in script
    # the write is guarded by the existence check, in the script itself
    assert mac.scripts[0].index('exists calendar "Alfred"') < mac.scripts[0].index("make new event")


def test_an_applescript_failure_is_reported_and_recorded(mac):
    mac.reply = SimpleNamespace(returncode=1, stdout="", stderr="Not authorized to send Apple events")
    out = _sync()
    assert "Apple Calendar sync FAILED (Not authorized" in out
    assert "still in the local" in out
    assert integrations._health()["apple_calendar"].state is IntegrationState.ERROR


def test_a_quote_in_the_name_cannot_break_out_of_the_script(mac, monkeypatch):
    monkeypatch.setenv("ESTATE_APPLE_CALENDAR_NAME", 'Alfred" then delete calendar "Home')
    _sync()
    assert 'calendar "Alfred then delete calendar Home"' in mac.scripts[0]


def test_the_probe_names_the_calendar_it_found_and_refuses_a_missing_one(mac):
    assert calendar.probe_apple_calendar() == "Alfred"
    assert integrations._health()["apple_calendar"].message == "Writes to the calendar 'Alfred'."
    mac.reply = SimpleNamespace(returncode=0, stdout=calendar._NO_SUCH_CALENDAR + "\n", stderr="")
    with pytest.raises(RuntimeError, match="No calendar called 'Work' in Calendar"):
        calendar.probe_apple_calendar("Work")


def test_the_connections_entry_carries_the_calendar_name(mac):
    entry = next(i for i in integrations.INTEGRATIONS if i.key == "apple_calendar")
    field = next(f for f in entry.env if f.name == "ESTATE_APPLE_CALENDAR_NAME")
    assert field.default == "Alfred" and "iCloud" in field.help


def test_create_event_keeps_the_local_event_when_the_calendar_is_missing(mac, tmp_path):
    mac.reply = SimpleNamespace(returncode=0, stdout=calendar._NO_SUCH_CALENDAR + "\n", stderr="")
    home = tmp_path / "home"
    home.mkdir()
    conn = connect(home)
    tool = calendar.make_tool(conn, home, apple_calendar=True)
    out = tool.fn(title="Standup", start="2026-08-04T09:00")
    assert "Saved to the local calendar" in out and MISSING.format(name="Alfred") in out
    rows = conn.execute("SELECT title FROM calendar_events").fetchall()
    assert [r["title"] for r in rows] == ["Standup"]
    assert "Standup" in (home / "calendar.ics").read_text(encoding="utf-8")
