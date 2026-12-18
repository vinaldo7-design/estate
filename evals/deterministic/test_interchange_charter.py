"""DETERMINISTIC EVAL -- a charter is one file, written on purpose, and audited.

A charter is a line saved as `<home>/charters/<slug>.md`: a name, the route
and the tools it may use (docs/interchange.md). These checks pin:

1. The file: its schema, the round trip, and that it holds turn ids and no
   message text.
2. The one write. Reading the map and proposing a charter write nothing.
   Writing and deleting act only with `confirm: true`, and every path is a
   checked slug directly under `charters/`.
3. The audit: every turn is on its charter, drifted (with the tool, its
   station and the stop before it) or unchartered. Nothing is blocked.
4. The legs: a line or charter that touches private data, untrusted content
   and an outbound channel together is flagged, and an unknown tool's legs
   are unknown, never "none".
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.ops import dashboard
from estate.ops import interchange as ic
from evals import interchange_turns as turns
from evals.helpers import serve
from evals.interchange_turns import NOW, route, write_turns

SECRET = "zebra-secret-message about the launch"
BRIEF = {"gate": "skip", "skills": ["weekly-brief"], "tools": ["search_web"], "message": SECRET}
BRIEF_KEY = "- | skip | weekly-brief | search_web | no_tool_call"
BRIEF_SLUG = "weekly-brief-with-search-web"
CHARTER = {
    "charter": 1, "name": "Weekly brief", "slug": "weekly-brief",
    "created": "2026-11-12T12:00:00+00:00", "signature": BRIEF_KEY,
    "head": {"triage": None, "gate": "skip", "skills": ["weekly-brief"]},
    "allowed_tools": ["search_web"], "legs": ["untrusted_content", "outbound_channel"],
    "exit": "no_tool_call", "source_turns": ["t_a", "t_b", "t_c", "t_d", "t_e"], "window": "all",
}


def _act(home, flags=None, **request) -> dict:
    return ic.charter_action(home, request, flags or {}, now=NOW)


def _payload(home, flags=None, window="all") -> dict:
    return ic.payload(home, window=window, flags=flags or {}, now=NOW)


def _tree(home: Path) -> dict:
    """Every file under the home with its size and the time it last changed.
    SQLite's own -wal and -shm files are left out, as test_ledger_routes.py
    leaves them out: an open connection may tidy them at any moment."""
    return {str(p.relative_to(home)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(Path(home).rglob("*"))
            if p.is_file() and "-wal" not in p.name and "-shm" not in p.name}


@pytest.fixture
def home(tmp_path) -> Path:
    """Five turns of one route: the weekly brief, with one web search."""
    path = tmp_path / "home"
    write_turns(path, route(5, **BRIEF))
    return path


def _write(home, key=BRIEF_KEY, **request) -> dict:
    out = _act(home, action="write", signature=key, confirm=True, **request)
    assert out.get("ok") is True, out
    return out


# ---------------------------------------------------------------------------
# 1. The file
# ---------------------------------------------------------------------------


def test_a_charter_survives_the_round_trip():
    text = ic.render_charter(CHARTER)
    assert ic.parse_charter(text) == CHARTER
    assert ic.render_charter(ic.parse_charter(text)) == text
    assert tuple(CHARTER) == ic.CHARTER_FIELDS and ic.CHARTER_SCHEMA == 1


def test_the_front_matter_is_one_json_value_per_line():
    odd = {**CHARTER, "name": 'Café: the "weekly"\nbrief — notes', "allowed_tools": [],
           "legs": [], "head": {"triage": "quick", "gate": None, "skills": []}}
    text = ic.render_charter(odd)
    front = text.split("\n---\n")[0].splitlines()[1:]
    assert [line.split(": ", 1)[0] for line in front] == list(ic.CHARTER_FIELDS)
    assert all(json.loads(line.split(": ", 1)[1]) == odd[line.split(": ", 1)[0]] for line in front)
    assert ic.parse_charter(text) == odd
    # the body says the same in sentences, and says the charter blocks nothing
    assert "It may use: no tool." in text and "It blocks nothing." in text


@pytest.mark.parametrize("text", [
    "",
    "# just a note\n",
    "---\nname: \"x\"\n",                                             # the front matter never closes
    ic.render_charter(CHARTER).replace('charter: 1', 'charter: 2'),     # a schema this version cannot read
    ic.render_charter(CHARTER).replace('"weekly-brief"\ncreated', '"Weekly Brief"\ncreated'),
    ic.render_charter(CHARTER).replace('"untrusted_content"', '"anything"'),
    ic.render_charter(CHARTER).replace('allowed_tools: ["search_web"]', "allowed_tools: [search_web]"),
    ic.render_charter(CHARTER).replace('head: {', 'head: [{').replace('"]}\nallowed', '"]}]\nallowed'),
    ic.render_charter(CHARTER).replace("exit: ", "exit "),
], ids=["empty", "no-front-matter", "unclosed", "schema-2", "bad-slug", "unknown-leg", "not-json",
        "head-not-a-dict", "no-colon"])
def test_a_file_that_is_not_a_charter_is_refused(text):
    assert ic.parse_charter(text) is None
    assert ic.parse_charter(None) is None


def test_an_unreadable_file_is_reported_and_ignored(tmp_path):
    home = tmp_path / "home"
    folder = home / "charters"
    folder.mkdir(parents=True)
    (folder / "weekly-brief.md").write_text(ic.render_charter(CHARTER), encoding="utf-8")
    (folder / "bad.md").write_text("not a charter at all\n", encoding="utf-8")
    # a real charter under the wrong file name is not trusted either
    (folder / "mismatch.md").write_text(ic.render_charter(CHARTER), encoding="utf-8")
    (folder / "notes.txt").write_text("ignored: not a .md file", encoding="utf-8")
    charters, unread = ic.read_charters(home)
    assert [c["slug"] for c in charters] == ["weekly-brief"] and unread == ["bad.md", "mismatch.md"]
    data = _payload(home)
    assert data["charter_files_unread"] == ["bad.md", "mismatch.md"]
    assert [c["slug"] for c in data["charters"]] == ["weekly-brief"]


def test_a_charter_holds_turn_ids_and_no_message_text(home):
    out = _write(home)
    text = (home / out["written"]).read_text(encoding="utf-8")
    ids = [t["turn_id"] for t in _payload(home)["turns"]]
    assert len(ids) == 5 and all(turn_id in text for turn_id in ids)
    assert SECRET not in text and "zebra" not in text
    assert ic.parse_charter(text) == out["charter"]
    assert out["charter"]["source_turns"] == sorted(ids)       # oldest first


# ---------------------------------------------------------------------------
# 2. The one write
# ---------------------------------------------------------------------------


def test_a_proposal_is_drawn_from_the_trace_and_writes_nothing(home):
    before = _tree(home)
    out = _act(home, action="propose", signature=BRIEF_KEY, window="all")
    draft = out["draft"]
    assert draft == {
        "charter": 1, "name": "weekly-brief with search_web", "slug": BRIEF_SLUG,
        "created": NOW.isoformat(timespec="seconds"), "signature": BRIEF_KEY,
        "head": {"triage": None, "gate": "skip", "skills": ["weekly-brief"]},
        "allowed_tools": ["search_web"], "legs": ["untrusted_content", "outbound_channel"],
        "exit": "no_tool_call", "source_turns": draft["source_turns"], "window": "all"}
    assert len(draft["source_turns"]) == 5 and out["exists"] is False
    assert out["three_legs"] is False and out["legs_unknown"] == []
    named = _act(home, action="propose", signature=BRIEF_KEY, name="  Friday   brief ")["draft"]
    assert (named["name"], named["slug"]) == ("Friday brief", "friday-brief")
    # a request cannot hand in tools or turns of its own
    forged = _act(home, action="propose", signature=BRIEF_KEY, allowed_tools=["delegate_task"],
                  source_turns=["t_forged"])["draft"]
    assert forged["allowed_tools"] == ["search_web"] and "t_forged" not in forged["source_turns"]
    assert _tree(home) == before and not (home / "charters").exists()


def test_a_charter_needs_a_route_with_five_turns(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(4, **BRIEF))
    assert ic.CHARTER_MIN_TURNS == 5
    for action in ("propose", "write"):
        out = _act(home, action=action, signature=BRIEF_KEY, confirm=True)
        assert "5 turns" in out["error"] and "has 4" in out["error"]
    (line,) = _payload(home)["lines"]
    assert line["turns"] == 4 and line["charter_ready"] is False
    assert _act(home, action="propose", signature="- | no | such | route | x")["error"].startswith("No route")
    assert not (home / "charters").exists()
    write_turns(home, route(1, **BRIEF))
    (line,) = _payload(home)["lines"]
    assert line["charter_ready"] is True and "draft" in _act(home, action="propose", signature=BRIEF_KEY)


def test_the_window_decides_which_turns_count(tmp_path):
    from datetime import timedelta

    home = tmp_path / "home"
    write_turns(home, route(3, **BRIEF), start=NOW - timedelta(days=20))
    write_turns(home, route(2, **BRIEF))
    assert "draft" in _act(home, action="propose", signature=BRIEF_KEY, window="30d")
    assert "has 2" in _act(home, action="propose", signature=BRIEF_KEY, window="7d")["error"]
    assert _act(home, action="propose", signature=BRIEF_KEY, window="bogus")["draft"]["window"] == "all"


def test_writing_needs_confirm_and_makes_exactly_one_file(home):
    before = _tree(home)
    for confirm in (None, False, "yes", 1):
        out = _act(home, action="write", signature=BRIEF_KEY, confirm=confirm)
        assert out == {"error": "Writing a charter needs confirm: true."}
    assert _tree(home) == before
    out = _write(home)
    assert out["written"] == f"charters/{BRIEF_SLUG}.md"
    assert set(_tree(home)) - set(before) == {f"charters/{BRIEF_SLUG}.md"}
    assert {k: v for k, v in _tree(home).items() if k in before} == before
    assert out["charter"]["created"] == NOW.isoformat(timespec="seconds")


def test_a_second_write_does_not_replace_the_first(home):
    _write(home)
    path = home / "charters" / f"{BRIEF_SLUG}.md"
    first = path.read_text(encoding="utf-8")
    assert _act(home, action="propose", signature=BRIEF_KEY)["exists"] is True
    again = _act(home, action="write", signature=BRIEF_KEY, confirm=True)
    assert "already exists" in again["error"] and path.read_text(encoding="utf-8") == first
    _write(home, name="Second brief")                      # another name is another file
    assert sorted(p.name for p in (home / "charters").iterdir()) == ["second-brief.md", f"{BRIEF_SLUG}.md"]


def test_a_charter_can_be_renamed(home):
    _write(home)
    out = _act(home, action="rename", slug=BRIEF_SLUG, name="Friday brief")
    assert out["ok"] is True and out["written"] == "charters/friday-brief.md"
    assert [p.name for p in (home / "charters").iterdir()] == ["friday-brief.md"]
    charter = ic.parse_charter((home / "charters" / "friday-brief.md").read_text(encoding="utf-8"))
    assert (charter["name"], charter["slug"]) == ("Friday brief", "friday-brief")
    assert {k: v for k, v in charter.items() if k not in ("name", "slug")} == {
        k: v for k, v in out["charter"].items() if k not in ("name", "slug")}
    assert charter["allowed_tools"] == ["search_web"] and len(charter["source_turns"]) == 5
    # a new spelling of the same slug rewrites the one file
    same = _act(home, action="rename", slug="friday-brief", name="FRIDAY brief!")
    assert same["written"] == "charters/friday-brief.md" and same["charter"]["name"] == "FRIDAY brief!"
    assert [p.name for p in (home / "charters").iterdir()] == ["friday-brief.md"]


def test_a_rename_never_lands_on_another_charter(home):
    _write(home)
    _write(home, name="Second brief")
    out = _act(home, action="rename", slug="second-brief", name="weekly-brief with search_web")
    assert "already exists" in out["error"]
    assert sorted(p.name for p in (home / "charters").iterdir()) == ["second-brief.md", f"{BRIEF_SLUG}.md"]
    assert "needs at least one letter" in _act(home, action="rename", slug="second-brief", name=" /// ")["error"]
    assert "needs at least one letter" in _act(home, action="rename", slug="second-brief")["error"]


def test_deleting_needs_confirm(home):
    _write(home)
    path = home / "charters" / f"{BRIEF_SLUG}.md"
    assert _act(home, action="delete", slug=BRIEF_SLUG) == {"error": "Deleting a charter needs confirm: true."}
    assert _act(home, action="delete", slug=BRIEF_SLUG, confirm="true")["error"].startswith("Deleting")
    assert path.is_file()
    assert _act(home, action="delete", slug=BRIEF_SLUG, confirm=True) == {
        "ok": True, "deleted": f"charters/{BRIEF_SLUG}.md"}
    assert not path.exists()
    assert _act(home, action="delete", slug=BRIEF_SLUG, confirm=True) == {"error": "No charter has that slug."}
    # the traces are untouched: the turns are simply unchartered again
    assert _payload(home)["audit"] == {"unchartered": 5}


@pytest.mark.parametrize("slug", ["../secret", "..", "charters/../../secret", "/etc/passwd", "Weekly-Brief",
                                  "weekly brief", "", "weekly-brief.md", "-brief", None, 7, ["weekly-brief"]],
                         ids=str)
def test_a_slug_that_is_not_a_slug_reaches_no_file(home, slug):
    _write(home, name="Weekly brief")
    secret = home / "secret.md"
    secret.write_text(ic.render_charter({**CHARTER, "slug": "secret"}), encoding="utf-8")
    before = _tree(home)
    for request in ({"action": "delete", "confirm": True}, {"action": "rename", "name": "Taken"}):
        assert _act(home, slug=slug, **request) == {"error": "No charter has that slug."}
    assert _tree(home) == before and secret.is_file()
    assert ic._charter_path(home, slug) is None


def test_a_name_becomes_a_safe_slug(home):
    assert ic.slugify("Weekly Brief!") == "weekly-brief"
    assert ic.slugify("../../etc/passwd") == "etc-passwd"
    assert ic.slugify("  --Ünïcode & Co.--  ") == "n-code-co"
    assert ic.slugify("x" * 200) == "x" * 60 and ic.slugify("a" * 59 + " b") == "a" * 59
    assert ic.slugify("!!!") == "" and ic.slugify("") == ""
    for name in ("Weekly Brief!", "../../etc/passwd", "a" * 59 + " b", "0", "recall with create_event"):
        assert ic._SLUG.fullmatch(ic.slugify(name)), name
    # a name with nothing to make a slug from is refused before any file is touched
    for action in ("propose", "write"):
        out = _act(home, action=action, signature=BRIEF_KEY, name="!!!", confirm=True)
        assert out == {"error": "A charter's name needs at least one letter or digit."}
    # a path-like name is only ever a file name inside charters/
    out = _write(home, name="../../etc/passwd")
    assert out["written"] == "charters/etc-passwd.md"
    assert (home / "charters" / "etc-passwd.md").is_file() and not (home.parent / "etc").exists()


def test_an_unknown_action_does_nothing(home):
    _write(home)
    before = _tree(home)
    assert "action must be" in _act(home, action="burn", slug=BRIEF_SLUG, confirm=True)["error"]
    assert _act(home, action=None)["error"] == "No charter has that slug."
    assert "error" in ic.charter_action(home, "not a dict")
    assert _tree(home) == before


def test_reading_the_map_and_proposing_change_no_file(home):
    _write(home)
    real = turns.limit_trim_turn(home)   # a real turn too: a database, manifests, blobs
    before = _tree(home)
    assert any(name.startswith("traces/manifests/") for name in before) and "state.db" in before
    for window in ic.WINDOWS:
        _payload(home, window=window)
    _act(home, action="propose", signature=BRIEF_KEY)
    ic.read_charters(home)
    for request in ({"action": "write", "signature": BRIEF_KEY}, {"action": "delete", "slug": BRIEF_SLUG},
                    {"action": "rename", "slug": "no-such-charter", "name": "x"}):
        assert "error" in _act(home, **request)
    assert _tree(home) == before and real.result.reply == "final answer"


def test_default_names_are_built_from_the_route():
    name = ic.default_name
    assert name({"triage": "quick"}) == "quick reply"
    assert name({"gate": "retrieve", "skills": [], "tools": []}) == "recall"
    assert name({"gate": "skip", "skills": [], "tools": []}) == "plain answer"
    assert name({"gate": "retrieve", "tools": ["create_event"]}) == "recall with create_event"
    assert name({"skills": ["a", "b"], "tools": ["mcp:treg", "save_note"]}) == "a and b with mcp:treg, save_note"


# ---------------------------------------------------------------------------
# 3. The audit
# ---------------------------------------------------------------------------


def test_every_turn_is_on_its_charter_drifted_or_unchartered(home):
    _write(home)
    (drifted,) = write_turns(home, [{"gate": "skip", "skills": ["weekly-brief"], "tools": ["search_web", "send_message"]}])
    recall, quick = write_turns(home, [{"gate": "retrieve", "skills": ["weekly-brief"], "tools": ["search_web"]},
                                       {"triage": "quick"}])
    data = _payload(home)
    audit = {t["turn_id"]: t["audit"] for t in data["turns"]}
    assert data["audit"] == {"on": 5, "drifted": 1, "unchartered": 2}
    assert sum(data["audit"].values()) == data["accounting"]["turns"] == len(audit)
    assert audit[drifted] == {"class": "drifted", "charter": BRIEF_SLUG, "tool": "send_message",
                              "station": "send_message", "after": "search_web"}
    assert audit[recall] == audit[quick] == {"class": "unchartered", "charter": None}
    assert sum(1 for a in audit.values() if a == {"class": "on", "charter": BRIEF_SLUG}) == 5
    # the map marks the station where the turn left its charter
    stations = {s["id"]: s for s in data["stations"]}
    assert stations["send_message"]["drift"] == 1 and stations["search_web"]["drift"] == 0
    (charter,) = data["charters"]
    assert (charter["on"], charter["drifted"]) == (5, 1)
    # the drifting turn is its own route, so the line itself has not changed
    (line,) = data["lines"]
    assert line["turns"] == 5 and line["tools"] == ["search_web"]


def test_a_scripted_turn_that_uses_one_tool_too_many_has_drifted(tmp_path):
    """A real turn through the harness: the charter allows `small`, and the
    turn goes on to draft a message."""
    home = tmp_path / "home"
    write_turns(home, route(5, gate="skip", skills=[], tools=["small"]))
    slug = _write(home, key="- | skip | - | small | no_tool_call", name="Small jobs")["charter"]["slug"]
    turn = turns.drifting_turn(home)
    assert turn.result.reply == "Sent to the outbox." and len(list((home / "outbox").glob("*.txt"))) == 1
    data = _payload(home)
    real = next(t for t in data["turns"] if t["tools"] == ["small", "send_message"])
    assert real["signature"]["key"] == "- | skip | - | small>send_message | no_tool_call"
    assert real["audit"] == {"class": "drifted", "charter": slug, "tool": "send_message",
                             "station": "send_message", "after": "small"}
    assert data["audit"] == {"on": 5, "drifted": 1}
    # audit only: the tool ran, the reply was sent, and no charter stood in the way


def test_drift_names_the_tool_even_when_its_station_is_on_the_line(tmp_path):
    """The allowed list holds exact tool names. Another tool of the same MCP
    server is the same station and still a tool the charter never saw."""
    home = tmp_path / "home"
    treg = {"gate": "retrieve", "tools": [{"tool": "treg_call", "source": "treg"}]}
    write_turns(home, route(5, **treg))
    key = "- | retrieve | - | mcp:treg | no_tool_call"
    slug = _write(home, key=key, name="Research")["charter"]["slug"]
    (other,) = write_turns(home, [{"gate": "retrieve", "tools": [{"tool": "treg_catalog_search", "source": "treg"}]}])
    data = _payload(home)
    (line,) = data["lines"]
    assert line["turns"] == 6 and line["key"] == key          # the same line
    assert next(t["audit"] for t in data["turns"] if t["turn_id"] == other) == {
        "class": "drifted", "charter": slug, "tool": "treg_catalog_search", "station": "mcp:treg",
        "after": "model"}
    assert next(s for s in data["stations"] if s["id"] == "mcp:treg")["drift"] == 1


def test_a_turn_is_checked_against_the_charter_that_covers_most_of_its_tools(tmp_path):
    home = tmp_path / "home"
    head = {"gate": "skip", "skills": ["weekly-brief"]}
    write_turns(home, route(5, **head, tools=["search_web"])
                + route(5, **head, tools=["search_web", "send_message"]))
    _write(home, key=BRIEF_KEY, name="Brief")
    _write(home, key="- | skip | weekly-brief | search_web>send_message | no_tool_call", name="Brief and send")
    only_send, with_note, bare = write_turns(home, [{**head, "tools": ["send_message"]},
                                                    {**head, "tools": ["search_web", "save_note"]},
                                                    {**head}])
    data = _payload(home)
    audit = {t["turn_id"]: t["audit"] for t in data["turns"]}
    by_tools = {tuple(t["tools"]): t["audit"] for t in data["turns"] if t["turn_id"] not in (only_send, with_note, bare)}
    # both charters allow a lone search; the tie goes to the first slug
    assert by_tools[("search_web",)] == {"class": "on", "charter": "brief"}
    assert by_tools[("search_web", "send_message")] == {"class": "on", "charter": "brief-and-send"}
    assert audit[only_send] == {"class": "on", "charter": "brief-and-send"}
    assert audit[bare] == {"class": "on", "charter": "brief"}
    assert audit[with_note] == {"class": "drifted", "charter": "brief", "tool": "save_note",
                                "station": "save_note", "after": "search_web"}
    assert data["audit"] == {"on": 12, "drifted": 1}
    assert {c["slug"]: (c["on"], c["drifted"]) for c in data["charters"]} == {
        "brief": (6, 1), "brief-and-send": (6, 0)}


def test_the_head_is_what_a_trace_knows_before_a_tool_runs():
    parts = {"triage": "full", "gate": "skip", "skills": ["a"], "tools": ["x"], "exit": "no_tool_call"}
    assert ic.turn_head(parts) == {"triage": None, "gate": "skip", "skills": ["a"]}
    assert ic.turn_head({"triage": "quick"}) == {"triage": "quick", "gate": None, "skills": []}
    turn = {"signature": parts, "tools": ["x"], "tool_at": {"x": "x"}, "order": ["gateway", "model", "x"]}
    assert ic.audit_turn(turn, []) == {"class": "unchartered", "charter": None}
    other_head = {**CHARTER, "head": {"triage": None, "gate": "retrieve", "skills": ["a"]}}
    assert ic.audit_turn(turn, [other_head])["class"] == "unchartered"
    mine = {**CHARTER, "slug": "mine", "head": ic.turn_head(parts), "allowed_tools": []}
    assert ic.audit_turn(turn, [other_head, mine]) == {"class": "drifted", "charter": "mine", "tool": "x",
                                                       "station": "x", "after": "model"}


# ---------------------------------------------------------------------------
# 4. The legs
# ---------------------------------------------------------------------------


def test_a_line_that_touches_all_three_legs_is_flagged(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(5, gate="retrieve", tools=["search_web"])       # memory in, the web in and out
                + route(5, gate="skip", tools=["search_web"]))              # no private data
    data = _payload(home)
    lines = {line["signature"]["gate"]: line for line in data["lines"]}
    assert lines["retrieve"]["legs"] == list(ic.LEGS) and lines["retrieve"]["three_legs"] is True
    assert lines["skip"]["legs"] == ["untrusted_content", "outbound_channel"]
    assert lines["skip"]["three_legs"] is False
    assert [leg["id"] for leg in data["legs"]] == ["private_data", "untrusted_content", "outbound_channel"]


def test_a_charter_that_touches_all_three_legs_is_flagged(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(5, gate="retrieve", tools=["search_web"]))
    key = "- | retrieve | - | search_web | no_tool_call"
    proposal = _act(home, action="propose", signature=key)
    assert proposal["three_legs"] is True and proposal["draft"]["legs"] == list(ic.LEGS)
    _write(home, key=key)
    (charter,) = _payload(home)["charters"]
    assert charter["three_legs"] is True and charter["legs_now"] == list(ic.LEGS)
    assert charter["legs"] == list(ic.LEGS) and charter["legs_unknown"] == []


def test_the_research_route_is_three_legged_on_its_own_tools(tmp_path):
    home = tmp_path / "home"
    tools = [{"tool": "shared_memory_memory_search", "source": "shared_memory", "read_first": True},
             {"tool": "treg_call", "source": "treg"}]
    write_turns(home, route(3, gate="skip", tools=tools))
    (line,) = _payload(home)["lines"]
    assert line["tool_stops"] == ["mcp:shared_memory", "mcp:treg"] and line["three_legs"] is True


def test_an_unknown_tool_has_unknown_legs_never_none(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(5, gate="skip", tools=["weather_lookup", "save_note"]))
    (line,) = _payload(home)["lines"]
    assert line["legs"] == [] and line["legs_unknown"] == ["weather_lookup"] and line["three_legs"] is False
    key = "- | skip | - | weather_lookup>save_note | no_tool_call"
    assert _act(home, action="propose", signature=key)["legs_unknown"] == ["weather_lookup"]
    _write(home, key=key)
    (charter,) = _payload(home)["charters"]
    assert charter["legs_unknown"] == ["weather_lookup"] and charter["allowed_tools"] == ["weather_lookup", "save_note"]


def test_a_conditional_leg_follows_its_switch(tmp_path):
    home = tmp_path / "home"
    write_turns(home, route(3, gate="skip", tools=["save_note"],
                            before_end=[{"type": "consolidation", "new_facts": 1, "kept": []}]))
    (local,) = _payload(home, flags={})["lines"]
    (connected,) = _payload(home, flags={"shared_memory": True})["lines"]
    assert "consolidation" in local["stops"]
    assert local["legs"] == [] and connected["legs"] == ["outbound_channel"]
    legs = ic.tool_legs
    assert legs("create_event", {}) == [] and legs("create_event", {"ESTATE_GOOGLE_CALENDAR": True}) == ["outbound_channel"]
    assert legs("list_events", {}) == ["private_data"]
    assert legs("list_events", {"google_connected": True}) == ["private_data", "untrusted_content"]
    assert legs("manage_memory", {"hosted_store": True}) == ["private_data", "outbound_channel"]
    assert legs("save_note", {}) == [] and legs("save_note", {"shared_memory": True}) == ["outbound_channel"]
    assert legs("send_message", {"shared_memory": True}) == []      # a file in the outbox, nothing sent


def test_the_legs_table_knows_what_it_does_not_know():
    legs = ic.tool_legs
    assert legs("weather_lookup", {}) is None and legs("notion_search", {}) is None and legs("", {}) is None
    assert legs("search_web", {}) == ["untrusted_content", "outbound_channel"]
    assert legs("delegate_task", {}) is None      # removed in decision 0072
    assert legs("treg_call", {}) == legs("treg_catalog_search", {}) == ["untrusted_content", "outbound_channel"]
    assert legs("shared_memory_memory_search", {}) == ["private_data", "untrusted_content"]
    assert legs("shared_memory_memory_remember", {}) == ["outbound_channel"]
    assert all(legs(stub, {}) == [] for stub in ic.STUBS)
    known = {leg for rows in ic.TOOL_LEGS.values() for leg, _ in rows}
    assert known == set(ic.LEGS) == set(ic.LEG_LABEL)
    # a retrieve puts stored memory in the prompt without any tool
    assert ic.charter_legs([], {"gate": "retrieve"}, {}) == (["private_data"], [])
    assert ic.charter_legs(["weather_lookup"], {"gate": "skip"}, {}) == ([], ["weather_lookup"])


# ---------------------------------------------------------------------------
# 5. The two routes, over real HTTP
# ---------------------------------------------------------------------------


@pytest.fixture
def site(home, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(home))
    for name in ("ESTATE_GRAPH_WORKFLOWS", "ESTATE_EXPERIMENTAL", "ESTATE_SLOT_GATE", "ESTATE_APPLE_TOOLS",
                 "ESTATE_GH_TOOL"):
        monkeypatch.delenv(name, raising=False)
    httpd = serve(dashboard.Handler)
    yield SimpleNamespace(base=f"http://127.0.0.1:{httpd.server_address[1]}", home=home)
    httpd.shutdown()
    httpd.server_close()


def _get(site, target: str) -> dict:
    with urllib.request.urlopen(site.base + target, timeout=10) as reply:
        return json.loads(reply.read())


def _post(site, target: str, payload: dict) -> dict:
    request = urllib.request.Request(site.base + target, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def test_the_map_is_served_and_serving_it_writes_nothing(site):
    before = _tree(site.home)
    data = _get(site, "/api/interchange?window=all")
    assert data["window"] == "all" and data["accounting"]["turns"] == 5
    (line,) = data["lines"]
    assert line["key"] == BRIEF_KEY and line["charter_ready"] is True
    assert set(data["layout"]) == {"landscape", "portrait", "landscape_min_width"}
    assert _get(site, "/api/interchange")["window"] == "7d"
    assert _get(site, "/api/interchange?window=nonsense")["window"] == "7d"
    assert _post(site, "/api/charter", {"action": "propose", "signature": BRIEF_KEY})["draft"]["slug"] == BRIEF_SLUG
    assert _tree(site.home) == before
    # the flags come from the running settings: triage is off here, and says how to turn it on
    triage = next(s for s in data["stations"] if s["id"] == "triage")
    assert (triage["state"], triage["flag"]) == ("off", "ESTATE_GRAPH_WORKFLOWS=1")


def test_a_charter_is_written_renamed_and_deleted_over_http(site):
    body = {"signature": BRIEF_KEY, "window": "all"}
    assert "confirm" in _post(site, "/api/charter", {"action": "write", **body})["error"]
    assert not (site.home / "charters").exists()
    out = _post(site, "/api/charter", {"action": "write", "confirm": True, **body})
    assert out["ok"] is True and (site.home / out["written"]).is_file()
    data = _get(site, "/api/interchange?window=all")
    assert [c["slug"] for c in data["charters"]] == [BRIEF_SLUG] and data["audit"] == {"on": 5}
    renamed = _post(site, "/api/charter", {"action": "rename", "slug": BRIEF_SLUG, "name": "Friday brief"})
    assert renamed["written"] == "charters/friday-brief.md"
    assert "confirm" in _post(site, "/api/charter", {"action": "delete", "slug": "friday-brief"})["error"]
    assert _post(site, "/api/charter", {"action": "delete", "slug": "friday-brief", "confirm": True})["ok"] is True
    assert list((site.home / "charters").iterdir()) == []
    assert _post(site, "/api/charter", {"action": "burn", "slug": "x"}) == {"error": "No charter has that slug."}


def test_the_dashboard_functions_read_the_running_home(tmp_path, monkeypatch):
    missing = tmp_path / "never-created"
    monkeypatch.setenv("ESTATE_HOME", str(missing))
    monkeypatch.setenv("ESTATE_GRAPH_WORKFLOWS", "1")
    data = dashboard.interchange_data("all")
    assert data["accounting"]["turns"] == 0 and data["lines"] == []
    assert not missing.exists(), "the map's route must not create the home"
    triage = next(s for s in data["stations"] if s["id"] == "triage")
    assert (triage["state"], triage["flag"]) == ("unused", None)
    assert dashboard.charter_action({"action": "propose", "signature": BRIEF_KEY})["error"].startswith("No route")
    assert dashboard.charter_action({"action": "delete", "slug": "x", "confirm": True}) == {
        "error": "No charter has that slug."}
    assert not missing.exists()
