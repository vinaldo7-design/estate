"""DETERMINISTIC EVAL -- an enforced charter refuses the tools it does not allow.

docs/interchange.md, "Enforcing a charter". These checks pin:

1. The file: `enforce: true` is written only when on, so a charter from
   before enforcement reads back byte for byte, and any other value is not
   a charter this version can read.
2. The switch: turning enforcement on needs `confirm: true`; turning it off
   does not; a rename keeps it.
3. The runtime: on a real turn through the harness, a tool outside an
   enforced charter never runs, the model reads a refusal, the trace holds a
   `charter_block` event, and the audit says `blocked`, not `drifted`.
4. Nothing to enforce means nothing changes: the loop gets the registry
   itself, so the request is the one it always was.
"""

from __future__ import annotations

from pathlib import Path

from estate.ops import interchange as ic
from estate.runtime import charter_guard
from estate.tools.registry import Tool, ToolRegistry
from evals import interchange_turns as turns
from evals.interchange_turns import NOW, route, write_turns

SMALL_KEY = "- | skip | - | small | no_tool_call"


def _act(home, **request) -> dict:
    return ic.charter_action(home, request, {}, now=NOW)


def _charter_home(tmp_path: Path) -> tuple[Path, str]:
    home = tmp_path / "home"
    write_turns(home, route(5, gate="skip", skills=[], tools=["small"]))
    out = _act(home, action="write", signature=SMALL_KEY, confirm=True, window="all", name="Small jobs")
    assert out.get("ok") is True, out
    return home, out["charter"]["slug"]


# ---------------------------------------------------------------------------
# 1. The file
# ---------------------------------------------------------------------------


def test_enforce_is_written_only_when_on(tmp_path):
    home, slug = _charter_home(tmp_path)
    path = home / "charters" / f"{slug}.md"
    before = path.read_text(encoding="utf-8")
    assert "enforce" not in before and "It blocks nothing." in before
    assert _act(home, action="enforce", slug=slug, on=True, confirm=True)["ok"] is True
    on = path.read_text(encoding="utf-8")
    assert "\nenforce: true\n" in on and "refuses any tool outside this list" in on
    assert ic.parse_charter(on)["enforce"] is True
    assert _act(home, action="enforce", slug=slug, on=False)["ok"] is True
    assert path.read_text(encoding="utf-8") == before     # off is the old file, byte for byte


def test_an_enforce_value_other_than_true_is_not_a_charter(tmp_path):
    home, slug = _charter_home(tmp_path)
    text = (home / "charters" / f"{slug}.md").read_text(encoding="utf-8")
    front_end = text.index("\n---\n", 4)
    for value in ("false", '"yes"', "1", "null"):
        odd = text[:front_end] + f"\nenforce: {value}" + text[front_end:]
        assert ic.parse_charter(odd) is None, value


# ---------------------------------------------------------------------------
# 2. The switch
# ---------------------------------------------------------------------------


def test_turning_enforcement_on_needs_confirm_and_off_does_not(tmp_path):
    home, slug = _charter_home(tmp_path)
    assert "confirm" in _act(home, action="enforce", slug=slug, on=True)["error"]
    assert ic.read_charters(home)[0][0].get("enforce") is None
    assert _act(home, action="enforce", slug=slug, on=True, confirm=True)["charter"]["enforce"] is True
    assert "enforce" not in _act(home, action="enforce", slug=slug, on=False)["charter"]
    assert "No charter" in _act(home, action="enforce", slug="nothing-here", on=True, confirm=True)["error"]


def test_a_rename_keeps_enforcement(tmp_path):
    home, slug = _charter_home(tmp_path)
    _act(home, action="enforce", slug=slug, on=True, confirm=True)
    out = _act(home, action="rename", slug=slug, name="Tiny jobs")
    assert out["charter"]["slug"] == "tiny-jobs" and out["charter"]["enforce"] is True
    (charter,), _ = ic.read_charters(home)
    assert charter["enforce"] is True


def test_the_payload_says_which_charters_are_enforced(tmp_path):
    home, slug = _charter_home(tmp_path)
    assert ic.payload(home, window="all", now=NOW)["charters"][0]["enforced"] is False
    _act(home, action="enforce", slug=slug, on=True, confirm=True)
    assert ic.payload(home, window="all", now=NOW)["charters"][0]["enforced"] is True


# ---------------------------------------------------------------------------
# 3. The runtime, on a real turn
# ---------------------------------------------------------------------------


def test_an_enforced_charter_stops_the_tool_it_does_not_allow(tmp_path):
    home, slug = _charter_home(tmp_path)
    _act(home, action="enforce", slug=slug, on=True, confirm=True)
    turn = turns.drifting_turn(home)
    # send_message never ran: nothing reached the outbox
    assert not list((home / "outbox").glob("*.txt"))
    refused = [ev for kind, ev in turn.events if kind == "tool" and ev.get("tool") == "send_message"]
    assert refused and refused[0]["output"].startswith("Refused: the charter small-jobs")
    assert "Allowed tools: small" in refused[0]["output"]
    blocks = [ev for kind, ev in turn.events if kind == "charter_block"]
    assert blocks == [{"tool": "send_message", "charters": [slug], "allowed": ["small"]}]
    data = ic.payload(home, window="all", now=NOW)
    real = next(t for t in data["turns"] if t["tools"] == ["small", "send_message"])
    assert real["blocked"] == ["send_message"]
    assert real["audit"] == {"class": "blocked", "charter": slug, "tool": "send_message",
                             "station": "send_message", "after": "small"}
    assert data["audit"] == {"on": 5, "blocked": 1}
    assert next(s for s in data["stations"] if s["id"] == "send_message")["blocked"] == 1
    (charter,) = data["charters"]
    assert (charter["on"], charter["drifted"], charter["blocked"]) == (5, 0, 1)
    assert data["accounting"]["no_station"].get("charter_block") == 1


def test_an_audit_only_charter_still_lets_the_tool_run(tmp_path):
    home, _ = _charter_home(tmp_path)
    turns.drifting_turn(home)
    assert len(list((home / "outbox").glob("*.txt"))) == 1
    data = ic.payload(home, window="all", now=NOW)
    assert data["audit"] == {"on": 5, "drifted": 1}


def test_a_turn_with_another_head_is_not_held_by_the_charter(tmp_path):
    home, slug = _charter_home(tmp_path)
    _act(home, action="enforce", slug=slug, on=True, confirm=True)
    registry = ToolRegistry()
    assert charter_guard.guard(registry, home, charter_guard.head_of("retrieve", [])) is registry
    assert charter_guard.guard(registry, home, charter_guard.head_of("skip", ["weekly-brief"])) is registry
    assert isinstance(charter_guard.guard(registry, home, charter_guard.head_of("skip", [])),
                      charter_guard.GuardedTools)


# ---------------------------------------------------------------------------
# 4. Nothing to enforce, nothing changes
# ---------------------------------------------------------------------------


def test_with_no_enforced_charter_the_loop_gets_the_registry_itself(tmp_path):
    home, _ = _charter_home(tmp_path)
    registry = ToolRegistry()
    head = charter_guard.head_of("skip", [])
    assert charter_guard.guard(registry, home, head) is registry              # audit-only charter
    assert charter_guard.guard(registry, tmp_path / "empty", head) is registry  # no charters at all


def test_a_guarded_registry_shows_every_tool_and_runs_the_allowed_ones(tmp_path):
    ran = []
    registry = ToolRegistry()
    for name in ("small", "send_message"):
        registry.register(Tool(name=name, description=name, input_schema={"type": "object", "properties": {}},
                               fn=lambda _n=name, **_: ran.append(_n) or "ok"))
    events = []
    guarded = charter_guard.GuardedTools(registry, ["c"], ["small"], lambda k, e: events.append((k, e)))
    assert guarded.schemas() == registry.schemas()          # the model's view is unchanged
    assert guarded.execute("small", {}) == "ok"
    assert guarded.execute("send_message", {}).startswith("Refused:")
    assert ran == ["small"] and [k for k, _ in events] == ["charter_block"]


def test_an_unreadable_charters_folder_never_stops_a_turn(tmp_path, monkeypatch):
    registry = ToolRegistry()

    def boom(*_a, **_k):
        raise OSError("disk gone")
    monkeypatch.setattr(ic, "read_charters", boom)
    assert charter_guard.guard(registry, tmp_path, charter_guard.head_of("skip", [])) is registry
