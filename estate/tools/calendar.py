"""create_event — the flagship tool. "Did the meeting trigger?" is THE
deterministic eval: it either wrote the right row or it didn't.

Where events land:
  always      state.db (the eval asserts here) + calendar.ics (importable file)
  opt-in      Apple Calendar, in a dedicated "Alfred" calendar, via AppleScript —
              set ESTATE_APPLE_CALENDAR=1. First use makes macOS ask permission
              for your terminal to control Calendar; approve once.
  opt-in      Google Calendar via ESTATE_GOOGLE_CALENDAR=1. Local files remain
              authoritative if credentials, the network, or Google fail.

The tool's return string always says exactly where the event went — the model
relays it, so Alfred never over-claims what happened.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

from estate.tools import paging
from estate.tools.apple import ensure_running
from estate.tools.registry import Tool

APPLE_CALENDAR_NAME = "Alfred"
GOOGLE_DEPTH = 250   # Google events fetched at most, offset included (decision 0015)
# osascript prints this when Calendar.app has no calendar of the wanted name.
_NO_SUCH_CALENDAR = "__no_such_calendar__"


def apple_calendar_name(name: str | None = None) -> str:
    """The Calendar.app calendar Alfred writes to: `name`, else
    ESTATE_APPLE_CALENDAR_NAME, else "Alfred". Quotes and backslashes are
    removed because the name is placed inside an AppleScript string."""
    chosen = (name or os.getenv("ESTATE_APPLE_CALENDAR_NAME", "") or APPLE_CALENDAR_NAME).strip()
    return chosen.replace("\\", "").replace('"', "") or APPLE_CALENDAR_NAME


def missing_calendar_message(name: str) -> str:
    return (f"No calendar called '{name}' in Calendar. Create it under iCloud in "
            "Calendar.app, then ask again.")
APPLE_CALENDAR_PROBE_TIMEOUT = 15
GOOGLE_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
GOOGLE_CALENDAR_TIMEOUT = 30


def _write_ics(home: Path, title: str, start: str, end: str, attendees: str) -> None:
    """Append a minimal VEVENT. ISO timestamps like 2026-07-14T09:00 become
    ICS's compact 20260714T090000 form."""
    ics_path = home / "calendar.ics"

    def dt(s: str) -> str:
        return s.replace("-", "").replace(":", "") + ("00" if len(s) == 16 else "")

    event = (
        "BEGIN:VEVENT\n"
        f"SUMMARY:{title}\n"
        f"DTSTART:{dt(start)}\n"
        f"DTEND:{dt(end)}\n"
        f"DESCRIPTION:attendees: {attendees}\n"
        "END:VEVENT\n"
    )
    if ics_path.exists():
        body = ics_path.read_text(encoding="utf-8").replace("END:VCALENDAR\n", "")
    else:
        body = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//alfred//EN\n"
    ics_path.write_text(body + event + "END:VCALENDAR\n", encoding="utf-8")


def _applescript_date(var: str, iso: str) -> str:
    """Build an AppleScript date from ISO parts — immune to system locale
    (never feed AppleScript a formatted date string; parsing is locale-bound)."""
    d = datetime.fromisoformat(iso)
    # set day to 1 BEFORE month/year: prevents the classic AppleScript overflow
    # (if today is the 31st, setting month to a 30-day month rolls into next month)
    return (
        f"set {var} to current date\nset day of {var} to 1\n"
        f"set year of {var} to {d.year}\nset month of {var} to {d.month}\n"
        f"set day of {var} to {d.day}\nset hours of {var} to {d.hour}\n"
        f"set minutes of {var} to {d.minute}\nset seconds of {var} to 0\n"
    )


def probe_apple_calendar(name: str | None = None) -> str:
    """Verify Calendar.app automation access and that the calendar Alfred
    writes to exists. Returns that calendar's name.

    This is deliberately read-only: Connections can test the integration
    without leaving a synthetic event or calendar behind.
    """
    if sys.platform != "darwin":
        raise RuntimeError("Apple Calendar probe is macOS-only.")
    target = apple_calendar_name(name)
    ensure_running("Calendar")
    script = f'''
tell application "Calendar"
  if exists calendar "{target}" then return name of calendar "{target}"
end tell
return "{_NO_SUCH_CALENDAR}"'''
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=APPLE_CALENDAR_PROBE_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Apple Calendar probe timed out after {APPLE_CALENDAR_PROBE_TIMEOUT}s; "
            "Calendar.app may be slow or waiting for Automation permission."
        ) from None
    except OSError as exc:
        raise RuntimeError(f"Apple Calendar probe could not run osascript ({exc}).") from None
    if result.returncode != 0:
        detail = (result.stderr or "failed").strip()[:200]
        raise RuntimeError(f"Apple Calendar probe failed: {detail}")
    if (result.stdout or "").strip() in ("", _NO_SUCH_CALENDAR):
        raise RuntimeError(missing_calendar_message(target))
    _record_apple_calendar_health(True, f"Writes to the calendar '{target}'.")
    return target


def _record_apple_calendar_health(ok: bool, message: str) -> None:
    """Publish real runtime outcomes without making calendar sync depend on UI."""
    try:
        from estate.integrations import IntegrationState, IntegrationStatus, record_health

        state = IntegrationState.CONNECTED if ok else IntegrationState.ERROR
        record_health("apple_calendar", IntegrationStatus(state, message))
    except Exception:
        # A health-cache write must never change whether the user's event lands.
        pass


def sync_to_apple_calendar(title: str, start: str, end: str, notes: str = "",
                           calendar_name: str | None = None) -> str:
    """Create the event in Calendar.app, in the calendar named by
    ESTATE_APPLE_CALENDAR_NAME (default "Alfred"). Returns a short
    human-readable outcome for the tool output.

    Alfred never creates that calendar and never writes to another one.
    AppleScript makes a new calendar under "On My Mac", which does not sync,
    so an event there never reaches a phone. Create the calendar yourself
    under iCloud; when it is missing, the answer says so."""
    if sys.platform != "darwin":
        return "Apple Calendar sync skipped (not macOS)."
    target = apple_calendar_name(calendar_name)
    safe_title = title.replace("\\", "").replace('"', "'")
    safe_notes = notes.replace("\\", "").replace('"', "'")
    ensure_running("Calendar")
    script = (
        _applescript_date("startDate", start)
        + _applescript_date("endDate", end)
        + f'''
tell application "Calendar"
  if not (exists calendar "{target}") then return "{_NO_SUCH_CALENDAR}"
  tell calendar "{target}"
    make new event with properties {{summary:"{safe_title}", start date:startDate, end date:endDate, description:"{safe_notes}"}}
  end tell
  return name of calendar "{target}"
end tell'''
    )
    try:
        result = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=30, check=False
        )
    except subprocess.TimeoutExpired:
        message = (
            "Apple Calendar sync timed out — this usually means macOS is showing a "
            "permission dialog ('would like to add to your Calendar'). The event is safe "
            "in the local calendar; approve the dialog and ask me to create it again."
        )
        _record_apple_calendar_health(False, message)
        return message
    except OSError as exc:
        message = f"Apple Calendar sync FAILED ({exc}) — the event is still in the local calendar."
        _record_apple_calendar_health(False, message)
        return message
    if result.returncode != 0:
        detail = (result.stderr or "").strip()[:120]
        message = (
            f"Apple Calendar sync FAILED ({detail}) — the event is still in the local "
            "calendar. If this is a permissions error, allow your terminal to control "
            "Calendar in System Settings > Privacy & Security > Automation."
        )
        _record_apple_calendar_health(False, message)
        return message
    used = (result.stdout or "").strip() or target
    if used == _NO_SUCH_CALENDAR:
        message = missing_calendar_message(target)
        _record_apple_calendar_health(False, message)
        return message
    _record_apple_calendar_health(True, f"Last write succeeded (calendar '{used}').")
    return f"Also added to Apple Calendar (calendar '{used}')."


def _google_event_body(
    title: str, start: str, end: str, attendees: str = "", notes: str = ""
) -> dict:
    """Map the stable create_event fields to Google Calendar's event shape."""

    def rfc3339(value: str) -> str:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.isoformat()

    body = {
        "summary": title,
        "start": {"dateTime": rfc3339(start)},
        "end": {"dateTime": rfc3339(end)},
    }
    if notes:
        body["description"] = notes
    emails = [parseaddr(item.strip())[1] for item in attendees.split(",")]
    emails = [email for email in emails if "@" in email]
    if emails:
        body["attendees"] = [{"email": email} for email in emails]
    return body


def probe_google_calendar(home: Path, calendar_id: str = "primary") -> None:
    """Verify cached OAuth access to a calendar without reading event data."""
    try:
        import google_auth_httplib2
        import httplib2
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError
    except ImportError as exc:
        raise RuntimeError(
            "Google Calendar support is not installed; install with "
            "pip install -e '.[gcal]'"
        ) from exc

    token_path = home / "token.json"
    if not token_path.exists():
        raise RuntimeError(
            "Google Calendar is not authorized; complete OAuth with "
            f"{home / 'credentials.json'} and try again"
        )

    reauthorize = (
        "Google Calendar OAuth token is invalid; reauthorize with "
        f"{home / 'credentials.json'}"
    )
    try:
        credentials = Credentials.from_authorized_user_file(
            str(token_path), scopes=[GOOGLE_CALENDAR_SCOPE]
        )
    except Exception:
        raise RuntimeError(reauthorize) from None

    if credentials.expired and credentials.refresh_token:
        try:
            credentials.refresh(Request())
            token_path.write_text(credentials.to_json(), encoding="utf-8")
        except Exception:
            raise RuntimeError(reauthorize) from None
    if not credentials.valid:
        raise RuntimeError(reauthorize)

    try:
        bounded_http = httplib2.Http(timeout=GOOGLE_CALENDAR_TIMEOUT)
        authorized_http = google_auth_httplib2.AuthorizedHttp(
            credentials, http=bounded_http
        )
        service = build(
            "calendar",
            "v3",
            http=authorized_http,
            cache_discovery=False,
            static_discovery=True,
        )
        (
            service.events()
            .list(calendarId=calendar_id, maxResults=1, fields="kind")
            .execute(num_retries=0)
        )
    except HttpError as exc:
        status = getattr(getattr(exc, "resp", None), "status", None)
        reasons: set[str] = set()
        try:
            content = exc.content.decode() if isinstance(exc.content, bytes) else exc.content
            payload = json.loads(content)
            reasons = {
                item.get("reason", "")
                for item in payload.get("error", {}).get("errors", [])
                if isinstance(item, dict)
            }
        except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
            pass
        if status == 401 or (
            status == 403
            and reasons.intersection({"authError", "insufficientPermissions"})
        ):
            raise RuntimeError(reauthorize) from None
        detail = (str(exc).strip() or type(exc).__name__)[:160]
        raise RuntimeError(f"Google Calendar probe failed ({detail})") from None
    except Exception as exc:
        detail = (str(exc).strip() or type(exc).__name__)[:160]
        raise RuntimeError(f"Google Calendar probe failed ({detail})") from None


def sync_to_google_calendar(
    title: str,
    start: str,
    end: str,
    attendees: str = "",
    notes: str = "",
    calendar_id: str = "primary",
    home: Path | None = None,
) -> str:
    """Create one Google Calendar event without changing the local-first contract."""
    try:
        import google.auth
        import google_auth_httplib2
        import httplib2
        from googleapiclient.discovery import build
    except ImportError:
        return (
            "Google Calendar sync FAILED (support is not installed; "
            "install with pip install -e '.[gcal]') — the event is still in the "
            "local calendar."
        )

    try:
        credentials = None
        if home is not None:
            try:
                from google.auth.transport.requests import Request
                from google.oauth2.credentials import Credentials
                from google_auth_oauthlib.flow import InstalledAppFlow
            except ImportError:
                return (
                    "Google Calendar sync FAILED (support is not installed; "
                    "install with pip install -e '.[gcal]') — the event is still in the "
                    "local calendar."
                )

            token_path = home / "token.json"
            creds_path = home / "credentials.json"

            if token_path.exists():
                try:
                    credentials = Credentials.from_authorized_user_file(
                        str(token_path), scopes=[GOOGLE_CALENDAR_SCOPE]
                    )
                except Exception:
                    credentials = None

            if credentials and credentials.expired and credentials.refresh_token:
                try:
                    credentials.refresh(Request())
                    token_path.parent.mkdir(parents=True, exist_ok=True)
                    token_path.write_text(credentials.to_json(), encoding="utf-8")
                except Exception:
                    credentials = None

            if not credentials or not credentials.valid:
                if not creds_path.exists():
                    root_creds = Path("credentials.json")
                    if root_creds.exists():
                        creds_path = root_creds
                    else:
                        return (
                            "Google Calendar sync FAILED (credentials.json not found in "
                            f"{home / 'credentials.json'}; download OAuth 2.0 Client ID "
                            "credentials from Google Cloud Console) — the event is still in the local calendar."
                        )
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(creds_path), scopes=[GOOGLE_CALENDAR_SCOPE]
                )
                credentials = flow.run_local_server(port=0)
                token_path.parent.mkdir(parents=True, exist_ok=True)
                token_path.write_text(credentials.to_json(), encoding="utf-8")
        else:
            credentials, _ = google.auth.default(scopes=[GOOGLE_CALENDAR_SCOPE])

        bounded_http = httplib2.Http(timeout=GOOGLE_CALENDAR_TIMEOUT)
        authorized_http = google_auth_httplib2.AuthorizedHttp(
            credentials, http=bounded_http
        )
        service = build(
            "calendar",
            "v3",
            http=authorized_http,
            cache_discovery=False,
            static_discovery=True,
        )
        (
            service.events()
            .insert(
                calendarId=calendar_id,
                body=_google_event_body(title, start, end, attendees, notes),
                sendUpdates="none",
            )
            .execute(num_retries=0)
        )
    except Exception as exc:
        detail = (str(exc).strip() or type(exc).__name__)[:160]
        return (
            f"Google Calendar sync FAILED ({detail}) — the event is still in the "
            "local calendar."
        )
    return (
        f"Also added to Google Calendar (calendar '{calendar_id}'; "
        "attendee notifications suppressed)."
    )


def make_tool(
    conn: sqlite3.Connection,
    home: Path,
    apple_calendar: bool = False,
    google_calendar: bool = False,
    google_calendar_id: str = "primary",
) -> Tool:
    def create_event(
        title: str = "",
        start: str = "",
        end: str = "",
        attendees: str = "",
        notes: str = "",
    ) -> str:
        # Defensive: models sometimes emit an empty/partial tool call. Return a
        # helpful message the model can recover from, not a raw Python TypeError.
        if not title or not start:
            return ("create_event needs at least a title and a start time "
                    "(ISO 8601, e.g. 2026-07-14T09:00). Please call it again with both.")
        if not end:
            # default: one hour
            from datetime import timedelta
            end = (datetime.fromisoformat(start) + timedelta(hours=1)).isoformat(timespec="minutes")

        # idempotence guard: same title+start = same event. A confused model
        # (or an impatient user) must not be able to triple-book a meeting.
        start = start[:16]  # normalize 2026-07-11T17:00:00 → 2026-07-11T17:00
        end = end[:16]
        existing = conn.execute(
            "SELECT id FROM calendar_events WHERE title = ? AND start = ?", (title, start)
        ).fetchone()
        if existing:
            return f"Event '{title}' at {start} already exists (not duplicated)."

        conn.execute(
            'INSERT INTO calendar_events (title, start, "end", attendees, notes) VALUES (?,?,?,?,?)',
            (title, start, end, attendees, notes),
        )
        conn.commit()
        _write_ics(home, title, start, end, attendees)

        where = f"Saved to the local calendar ({home / 'calendar.ics'})."
        if apple_calendar:
            where += " " + sync_to_apple_calendar(title, start, end, notes)
        if google_calendar:
            where += " " + sync_to_google_calendar(
                title,
                start,
                end,
                attendees,
                notes,
                calendar_id=google_calendar_id,
                home=home,
            )
        if not apple_calendar and not google_calendar:
            where += (
                " Not synced to any calendar app (enable with ESTATE_APPLE_CALENDAR=1 "
                "or ESTATE_GOOGLE_CALENDAR=1, "
                f"or import manually: open {home / 'calendar.ics'})."
            )
        return (
            f"Event created: '{title}' {start} → {end}"
            + (f" with {attendees}" if attendees else "")
            + f". {where}"
        )

    return Tool(
        name="create_event",
        description=(
            "Create a calendar event on the user's local calendar. Use whenever the user "
            "wants to schedule, book, or plan something at a specific time."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short event title"},
                "start": {"type": "string", "description": "Start time, ISO 8601, e.g. 2026-07-14T09:00"},
                "end": {"type": "string", "description": "End time, ISO 8601. Defaults to start + 1h."},
                "attendees": {"type": "string", "description": "Comma-separated names/emails"},
                "notes": {"type": "string", "description": "Optional context for the event"},
            },
            "required": ["title", "start"],
        },
        fn=create_event,
    )


def make_list_tool(conn: sqlite3.Connection, home: Path | None = None) -> Tool:
    """list_events — the read side of the calendar, across EVERY connected source.

    One tool, not one per backend. Two calendar tools with overlapping names is
    how the agent ends up answering "your calendar is clear" from a database of
    demo events while the user is staring at a full Thursday in Calendar.app —
    which is exactly what happened on 2026-07-30. The model should not have to
    guess which calendar means "mine".

    Order matters: Google first, because for anyone signed in that IS their real
    schedule; the local SQLite calendar second, because it only ever holds what
    alfred itself created. Every source is LABELLED in the output, so the agent can
    say where an answer came from instead of implying it saw everything.

    Apple Calendar is deliberately not read here: going through AppleScript to
    reach Google-synced calendars measured ~51 seconds on a real Mac (472 events,
    two `whose` queries). It stays available as its own opt-in tool for genuinely
    local calendars. Google's API answers the same question in ~0.4s.
    """
    def local_events(start: str, end: str, limit: int, offset: int) -> tuple[list[str], int]:
        """(this page's lines, how many match in all)."""
        where, params = "", []
        clauses = []
        if start:
            clauses.append("start >= ?")
            params.append(start[:10])                 # inclusive from the start of that day
        if end:
            clauses.append("start <= ?")
            params.append(end[:10] + "T23:59")        # inclusive through the end of that day
        if clauses:
            where = " WHERE " + " AND ".join(clauses)
        total = conn.execute("SELECT COUNT(*) FROM calendar_events" + where, params).fetchone()[0]
        rows = conn.execute('SELECT title, start, "end", attendees FROM calendar_events' + where
                            + " ORDER BY start LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
        lines = []
        for r in rows:
            who = f" with {r['attendees']}" if r["attendees"] else ""
            lines.append(f"- {r['title']}: {r['start']} → {r['end']}{who}")
        return lines, total

    def list_events(start: str = "", end: str = "", limit: int = 20, offset: int = 0) -> str:
        # Decision 0015: the offset applies to each calendar, and each
        # section shares the character budget and says when it has more.
        offset, limit = paging.window(offset, limit, 20, 100)
        found: list[tuple[str, list[str], int | None, bool]] = []   # head, lines, total, more
        checked: list[str] = []

        if home is not None:
            from estate.tools.google_calendar import is_connected, list_google_events

            if is_connected(home):
                checked.append("Google Calendar")
                g = list_google_events(home, start, end, min(offset + limit, GOOGLE_DEPTH))
                # A "no events" sentence is not a section; only real rows are.
                if g and not g.startswith(("No Google", "Google Calendar unavailable")):
                    lines = g.splitlines()
                    if lines[offset:offset + limit]:
                        found.append(("From Google Calendar:", lines[offset:offset + limit], None,
                                      len(lines) >= offset + limit))

        checked.append("alfred's local calendar")
        local, total = local_events(start, end, limit, offset)
        if local:
            found.append(("From alfred's local calendar (events alfred created):", local, total, False))

        if found:
            # One offset serves both calendars, so the next page starts where
            # the section that stopped soonest stopped: no event is skipped.
            share = paging.BUDGET // len(found)
            room = [paging.fits(lines, share, head) for head, lines, _, _ in found]
            cut = [n < len(lines) or more or (total is not None and offset + n < total)
                   for n, (_, lines, total, more) in zip(room, found, strict=True)]
            nxt = offset + min((n for n, c in zip(room, cut, strict=True) if c), default=0)
            body = "\n\n".join("\n".join([head, *lines[:(nxt - offset) if any(cut) else len(lines)]])
                               for head, lines, _, _ in found)
            if any(cut):
                totals = [t for _, _, t, _ in found]
                left = (f"{sum(max(t - nxt, 0) for t in totals)} more events"
                        if None not in totals else "More events")
                return body + f"\n[{left}: call it again with offset={nxt}.]"
            return body + ("\n[That is the last.]" if offset else "")
        window = f" between {start} and {end}" if (start or end) else ""
        past = f" after the first {offset}" if offset else ""
        # Name every source that was actually consulted. "Your calendar is clear"
        # is only honest if the user knows WHICH calendars that covers.
        return f"No events found{window}{past}. Checked: {', '.join(checked)}."

    return Tool(
        name="list_events",
        description=(
            "Read the user's calendar across every connected source (Google Calendar "
            "when signed in, plus alfred's own local calendar). Use whenever the user asks "
            "what is on their calendar for a day or week. Resolve 'today' or 'yesterday' "
            "from the current time in your system prompt. The result labels each "
            "calendar; repeat that when it matters."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "earliest date to include, ISO (e.g. 2026-07-10)"},
                "end": {"type": "string", "description": "latest date to include, ISO (e.g. 2026-07-10)"},
                "limit": {"type": "integer", "description": "max events per calendar (default 20)"},
                "offset": {"type": "integer", "description": "skip this many events in each calendar"},
            },
            "required": [],
        },
        fn=list_events,
    )
