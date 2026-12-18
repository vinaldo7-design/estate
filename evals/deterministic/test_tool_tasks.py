"""DETERMINISTIC EVAL: five tasks for each of five tools, as whole turns (decision 0015).

After Anthropic's "Writing effective tools for agents": a tool is graded by
tasks, not by a unit test of its function. Each case is one turn through the
full harness with a scripted model that asks for one or more calls. The
check is the outcome: the right tool ran, with the arguments asked for, and
left the right end state (a calendar row, a fact, an outbox file, or the
right events or results in what the model read).

The tools are create_event, list_events, save_note, send_message and
search_web: the flagship task's four and the web search it pairs with.
"""

import json
from types import SimpleNamespace

import pytest

from estate.tools import search
from evals.helpers import calendar_rows, facts, make_alfred, response, text_block, tool_block

GATE = '{"retrieve": false, "query": "", "reason": "chat"}'


class Client:
    """The model: side calls (no tools offered) get the retrieval gate's
    answer, and the turn's own calls get the script, then a closing line."""

    def __init__(self, calls):
        self.script = [response([tool_block(t, a, f"c{i}")], "tool_use") for i, (t, a) in enumerate(calls)]
        self.script.append(response([text_block("Done.")]))
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        if not kw.get("tools"):
            return response([text_block(GATE)])
        return self.script.pop(0)


def outbox(home):
    return sorted((home / "outbox").glob("*.txt"))


def _seed_calendar(agent):
    for title, start in (("Standup", "2026-12-09T09:00"), ("Dentist", "2026-12-10T15:00"),
                         ("Flight to London", "2026-12-15T22:00")):
        agent.tools.execute("create_event", {"title": title, "start": start})


SEARCHED: list[dict] = []


def _fake_route(query, max_results=5, home=None, kind="general", backend=None, time_range=None):
    SEARCHED.append({"query": query, "max_results": max_results, "kind": kind, "time_range": time_range})
    if query == "nothing":
        return None, [], [{"backend": "tavily", "status": "error", "reason": "HTTPError: 500"},
                          {"backend": "searxng", "status": "error", "reason": "timeout"}]
    return "tavily", [(f"Title {i}", f"About {query}, item {i}", f"https://example.com/{i}")
                      for i in range(max_results)], []


# (case id, calls, check(home, outputs)). Each check reads the end state.
CASES = [
    # ---- create_event
    ("event_default_hour", [("create_event", {"title": "Lunch with Priya", "start": "2026-12-09T13:00"})],
     lambda h, o: [(r["title"], r["start"], r["end"]) for r in calendar_rows(h)]
     == [("Lunch with Priya", "2026-12-09T13:00", "2026-12-09T14:00")]),
    ("event_attendees_and_end", [("create_event", {"title": "Review", "start": "2026-12-10T10:00",
                                                    "end": "2026-12-10T10:30", "attendees": "sam@example.com"})],
     lambda h, o: [(r["end"], r["attendees"]) for r in calendar_rows(h)] == [("2026-12-10T10:30", "sam@example.com")]),
    ("event_not_duplicated", [("create_event", {"title": "Gym", "start": "2026-12-11T07:00"}),
                              ("create_event", {"title": "Gym", "start": "2026-12-11T07:00"})],
     lambda h, o: len(calendar_rows(h)) == 1 and "not duplicated" in o[1]),
    ("event_seconds_trimmed", [("create_event", {"title": "Call", "start": "2026-12-12T09:30:00"})],
     lambda h, o: calendar_rows(h)[0]["start"] == "2026-12-12T09:30" and (h / "calendar.ics").exists()),
    ("event_needs_title", [("create_event", {"start": "2026-12-12T09:30"})],
     lambda h, o: calendar_rows(h) == [] and "call it again" in o[0]),
    # ---- list_events (three seeded events)
    ("events_one_day", [("list_events", {"start": "2026-12-09", "end": "2026-12-09"})],
     lambda h, o: "Standup" in o[0] and "Dentist" not in o[0]),
    ("events_all", [("list_events", {})],
     lambda h, o: all(t in o[0] for t in ("Standup", "Dentist", "Flight to London"))),
    ("events_none_in_window", [("list_events", {"start": "2027-01-01", "end": "2027-01-02"})],
     lambda h, o: o[0].startswith("No events found") and "Checked:" in o[0]),
    ("events_range", [("list_events", {"start": "2026-12-10", "end": "2026-12-31"})],
     lambda h, o: "Dentist" in o[0] and "Flight to London" in o[0] and "Standup" not in o[0]),
    ("events_paged", [("list_events", {"limit": 1}), ("list_events", {"limit": 1, "offset": 1})],
     lambda h, o: "Standup" in o[0] and "offset=1" in o[0] and "Dentist" in o[1] and "Standup" not in o[1]),
    # ---- save_note
    ("note_saved", [("save_note", {"subject": "Priya", "content": "Priya prefers morning meetings."})],
     lambda h, o: [(f["subject"], f["content"]) for f in facts(h)] == [("priya", "Priya prefers morning meetings.")]),
    ("note_two", [("save_note", {"subject": "sam", "content": "Sam is vegetarian."}),
                  ("save_note", {"subject": "sam", "content": "Sam lives in Leeds."})],
     lambda h, o: [f["content"] for f in facts(h)] == ["Sam is vegetarian.", "Sam lives in Leeds."]),
    ("note_unicode", [("save_note", {"subject": "café", "content": "Le café préféré: Kopi-O, 咖啡"})],
     lambda h, o: facts(h)[0]["content"] == "Le café préféré: Kopi-O, 咖啡"),
    ("note_says_where", [("save_note", {"subject": "home", "content": "Home is London."})],
     lambda h, o: o[0].startswith("Saved here") and "not connected" in o[0]),
    ("note_source_is_user", [("save_note", {"subject": "alfred", "content": "Use British English."})],
     lambda h, o: facts(h)[0]["source"] == "user" and not facts(h)[0]["origin"]),
    # ---- send_message
    ("message_to_name", [("send_message", {"to": "Sam", "body": "Running ten minutes late."})],
     lambda h, o: [p.read_text(encoding="utf-8") for p in outbox(h)] == ["To: Sam\n\nRunning ten minutes late.\n"]),
    ("message_to_address", [("send_message", {"to": "sam@example.com", "body": "Hi"})],
     lambda h, o: outbox(h)[0].name.endswith("sam-example-com.txt")),
    ("message_multiline", [("send_message", {"to": "Priya", "body": "Line one.\nLine two."})],
     lambda h, o: "Line one.\nLine two." in outbox(h)[0].read_text(encoding="utf-8")),
    ("message_says_not_sent", [("send_message", {"to": "Sam", "body": "x"})],
     lambda h, o: "Nothing was sent" in o[0]),
    ("message_two_recipients", [("send_message", {"to": "Sam", "body": "a"}),
                                ("send_message", {"to": "Priya", "body": "b"})],
     lambda h, o: sorted(p.read_text(encoding="utf-8").splitlines()[0] for p in outbox(h)) == ["To: Priya", "To: Sam"]),
    # ---- search_web (a fake route records what it was asked)
    ("search_general", [("search_web", {"query": "World Cup fixtures", "kind": "general"})],
     lambda h, o: SEARCHED[-1]["kind"] == "general" and "https://example.com/0" in o[0]),
    ("search_news_week", [("search_web", {"query": "Singapore rain", "kind": "news", "time_range": "week"})],
     lambda h, o: (SEARCHED[-1]["kind"], SEARCHED[-1]["time_range"]) == ("news", "week")),
    ("search_three", [("search_web", {"query": "x", "kind": "general", "max_results": 3})],
     lambda h, o: o[0].count("https://example.com/") == 3),
    ("search_offset", [("search_web", {"query": "x", "kind": "general", "offset": 5})],
     lambda h, o: SEARCHED[-1]["max_results"] == 10 and o[0].splitlines()[2].startswith("6. ")),  # after the spotlight line
    ("search_all_failed", [("search_web", {"query": "nothing", "kind": "general"})],
     lambda h, o: "Answer from what you know" in o[0]),
]
SEEDS = {"list_events": _seed_calendar}


@pytest.mark.parametrize("case_id,calls,check", CASES, ids=[c[0] for c in CASES])
def test_tool_task(tmp_path, monkeypatch, case_id, calls, check):
    monkeypatch.setattr(search, "route", _fake_route)
    home = tmp_path / "home"
    agent = make_alfred(home, client=Client(calls))
    seed = SEEDS.get(calls[0][0])
    if seed:
        seed(agent)
    result = agent.respond("Please do this for me.")
    agent.close()
    ran = [(c["tool"], c["args"]) for c in result.tool_calls]
    assert ran == [(t, a) for t, a in calls], f"{case_id}: the tools or arguments differ: {ran}"
    outputs = [str(c["output"]) for c in result.tool_calls]
    assert check(home, outputs), f"{case_id}: wrong end state; the tool said {json.dumps(outputs)[:600]}"


def test_five_tasks_for_each_of_five_tools():
    counts: dict[str, int] = {}
    for _, calls, _ in CASES:
        counts[calls[0][0]] = counts.get(calls[0][0], 0) + 1
    assert counts == {t: 5 for t in ("create_event", "list_events", "save_note", "send_message", "search_web")}
