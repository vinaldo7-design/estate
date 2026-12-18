"""DETERMINISTIC EVAL: the gateway's front door (decision 0017).

Every channel reaches Alfred.respond, so the door's checks are pinned once
here, with a scripted model that would fail the test if it were called."""

from __future__ import annotations

import threading
from types import SimpleNamespace

from estate.gateway import door
from evals.helpers import ScriptedClient, make_alfred

# evals/conftest.py resets the door before and after every test.


# ---- 1. input limits ----------------------------------------------------------

def test_a_message_over_the_size_cap_is_answered_with_a_sentence(tmp_path):
    said = door.admit(tmp_path, "phone", "x" * (door.MAX_CHARS + 1))
    assert said.startswith("That message is 8,001 characters") and "shorter parts" in said
    assert door.admit(tmp_path, "phone", "x" * door.MAX_CHARS) == ""


def test_a_channel_over_its_rate_is_told_to_wait_and_others_are_not(tmp_path):
    for i in range(door.PER_MINUTE):
        assert door.admit(tmp_path, "discord", "hi", now=1000 + i) == ""
    said = door.admit(tmp_path, "discord", "hi", now=1030)
    assert "more than 20 messages in a minute from discord" in said and "Wait a minute" in said
    assert door.admit(tmp_path, "dashboard", "hi", now=1030) == ""   # its own window
    assert door.admit(tmp_path, "discord", "hi", now=1061) == ""     # the minute rolled on


def test_an_oversized_message_does_not_spend_the_rate(tmp_path):
    for _ in range(door.PER_MINUTE * 2):
        door.admit(tmp_path, "cli", "x" * (door.MAX_CHARS + 1), now=5)
    assert door.admit(tmp_path, "cli", "hi", now=5) == ""


def test_the_harness_own_turns_are_not_limited(tmp_path):
    long = "x" * (door.MAX_CHARS * 2)
    assert door.admit(tmp_path, "workshop", long) == ""
    assert door.admit(tmp_path, "scheduler", long) == ""
    assert door.admit(tmp_path, "dashboard", long, internal=True) == ""


def test_respond_refuses_before_any_model_call(tmp_path):
    alfred = make_alfred(tmp_path, ScriptedClient([]))   # an empty script: any call fails
    result = alfred.respond("x" * (door.MAX_CHARS + 1), source="phone")
    assert result.reply.startswith("That message is") and result.tool_calls == []


# ---- 2. one answer per message, one turn at a time per session -------------------

def test_a_repeated_key_or_text_is_a_repeat_and_a_new_one_is_not():
    once = door.Once()
    assert once.claim("s", "book lunch", key="k1", now=0)[0] is True
    assert once.claim("s", "something else", key="k1", now=500)[0] is False   # same key
    assert once.claim("s", "hello", now=0)[0] is True
    assert once.claim("s", "hello", now=9)[0] is False                         # same words, 9 s
    assert once.claim("s", "hello", now=11)[0] is True                         # 11 s: new
    assert once.claim("other", "hello", now=11)[0] is True                     # another session


class _Agent:
    """Stands in for the dashboard's agent; counts turns, may hold one open."""

    settings = SimpleNamespace(model="m", small_model="s", provider="p")
    session = SimpleNamespace(session_id="thread-1")

    def __init__(self, hold: threading.Event | None = None):
        self.calls, self.hold, self.running = [], hold, threading.Event()

    def respond(self, message, observer, source, stream):
        self.calls.append(message)
        self.running.set()
        if self.hold is not None:
            self.hold.wait(5)
        return SimpleNamespace(reply=f"answer to {message}", tool_calls=[], iterations=1)


def _dashboard(monkeypatch, agent):
    from estate.ops import browser_agent, dashboard

    monkeypatch.setattr(dashboard, "get_agent", lambda: agent)
    monkeypatch.setattr(browser_agent, "current", lambda: agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda a: None)
    monkeypatch.setattr(dashboard, "_switched", lambda a: False)
    return dashboard


def test_the_same_message_sent_twice_runs_one_turn(monkeypatch):
    agent = _Agent()
    dashboard = _dashboard(monkeypatch, agent)
    got = []
    for _ in range(2):
        dashboard.chat_stream("book lunch", lambda k, ev: got.append(ev) if k == "done" else None,
                              key="tap-1")
    assert agent.calls == ["book lunch"]
    assert got[0]["reply"] == got[1]["reply"] == "answer to book lunch"
    assert got[1]["duplicate"] is True and "duplicate" not in got[0]


# 2026-12-08: Safari stopped passing a turn's stream on partway through the
# reply, and the card waited until a reload. The chat now asks again with the
# same key and resume=True, which waits for that turn's answer and runs nothing.

def test_a_resume_gets_the_running_turns_answer_and_runs_nothing(monkeypatch):
    hold = threading.Event()
    agent = _Agent(hold)
    dashboard = _dashboard(monkeypatch, agent)
    first = threading.Thread(target=dashboard.chat_stream,
                             args=("book lunch", lambda k, ev: None), kwargs={"key": "tap-2"})
    first.start()
    assert agent.running.wait(5)
    got = []
    again = threading.Thread(target=dashboard.chat_stream,
                             args=("book lunch", lambda k, ev: got.append((k, ev))),
                             kwargs={"key": "tap-2", "resume": True})
    again.start()
    hold.set()
    first.join(5)
    again.join(5)
    assert agent.calls == ["book lunch"]                  # the resume ran no turn
    assert [k for k, _ in got] == ["done"]
    assert got[0][1]["reply"] == "answer to book lunch" and got[0][1]["resumed"] is True


def test_a_resume_finds_its_key_when_the_turn_opened_another_session(monkeypatch):
    # a test dashboard's first turn claimed its key under "dashboard" and
    # then ran in the session it opened; the resume asked every second in vain
    agent = _Agent()
    dashboard = _dashboard(monkeypatch, agent)
    first, entry = door.ONCE.claim("dashboard", "book lunch", "tap-3")
    door.ONCE.finish(entry, {"reply": "Booked."})
    got = []
    dashboard.chat_stream("book lunch", lambda k, ev: got.append(ev), key="tap-3", resume=True)
    assert first and agent.calls == [] and got == [{"reply": "Booked.", "resumed": True}]


def test_a_resume_for_an_unknown_key_says_so_and_runs_nothing(monkeypatch):
    agent = _Agent()
    dashboard = _dashboard(monkeypatch, agent)
    got = []
    dashboard.chat_stream("book lunch", lambda k, ev: got.append(ev), key="never-sent", resume=True)
    assert agent.calls == []
    assert got == [{"error": dashboard.RESUME_LOST, "resumed": True}]


def test_a_second_message_waits_in_line_and_is_told_its_place(monkeypatch):
    hold = threading.Event()
    agent = _Agent(hold)
    dashboard = _dashboard(monkeypatch, agent)
    first = threading.Thread(target=dashboard.chat_stream, args=("one", lambda k, ev: None))
    first.start()
    assert agent.running.wait(5)
    seen = []
    second = threading.Thread(target=dashboard.chat_stream,
                              args=("two", lambda k, ev: seen.append((k, ev))))
    second.start()
    for _ in range(500):                       # until the second has reported its place
        if seen:
            break
        threading.Event().wait(0.01)
    assert seen[0][0] == "queued" and seen[0][1]["position"] == 1
    assert agent.calls == ["one"]              # not run in parallel
    hold.set()
    first.join(5)
    second.join(5)
    assert agent.calls == ["one", "two"] and seen[-1][0] == "done"


# ---- 3. the channel and its trust ------------------------------------------------

GATE = '{"retrieve": false, "query": "", "reason": "chat"}'


def _one_turn(home, source):
    from evals.helpers import response, text_block

    alfred = make_alfred(home, ScriptedClient([response([text_block(GATE)]),
                                               response([text_block("Very good.")])]))
    return alfred.respond("tea, please", source=source)


def test_each_channel_has_one_trust():
    assert door.channel("dashboard") == {"channel": "dashboard", "trust": "owner-mac"}
    assert door.channel("cli")["trust"] == door.channel("voice")["trust"] == "owner-mac"
    assert door.channel("phone")["trust"] == "owner-phone"
    assert door.channel("discord")["trust"] == door.channel("whatsapp")["trust"] == "external"
    assert door.channel("")["trust"] == "external"   # unknown is never trusted


def test_a_turn_records_its_channel_on_the_receipt_and_the_trace(tmp_path):
    result = _one_turn(tmp_path, "phone")
    assert result.receipt["channel"] == {"name": "phone", "trust": "owner-phone", "person": ""}
    trace = "".join(p.read_text() for p in (tmp_path / "traces").glob("*.jsonl"))
    assert '"channel"' in trace and '"owner-phone"' in trace


def test_an_external_channel_reads_external_on_the_receipt(tmp_path):
    assert _one_turn(tmp_path, "whatsapp").receipt["channel"]["trust"] == "external"


# ---- 4. one event schema --------------------------------------------------------

def _drafting_alfred(home):
    from evals.helpers import response, text_block, tool_block

    return make_alfred(home, ScriptedClient([
        response([text_block(GATE)]),
        response([tool_block("send_message", {"to": "Sam", "body": "Lunch at one?"})],
                 stop_reason="tool_use"),
        response([text_block("Drafted for your approval.")])]), approvals=True)


def _names(channel_run) -> list[str]:
    """The shared names a channel sent, in order, item.delta left out (only
    the streaming channels have it)."""
    sent = []
    channel_run(lambda kind, ev: sent.append(door.envelope(kind, ev)))
    names = [e["event"] for e in sent if "event" in e]
    assert set(names) <= set(door.EVENTS.values())
    return [n for n in names if n != "item.delta"]


def test_the_dashboard_the_phone_and_the_terminal_send_the_same_event_names(tmp_path, monkeypatch):
    from estate.gateway import cli
    from estate.ops import phone

    terminal = _names(lambda emit: cli.run_turn(_drafting_alfred(tmp_path / "cli"),
                                                "ask Sam to lunch", emit))
    mac = _drafting_alfred(tmp_path / "mac")
    dashboard = _dashboard(monkeypatch, mac)
    on_mac = _names(lambda emit: dashboard.chat_stream("ask Sam to lunch, please", emit))
    pocket = _drafting_alfred(tmp_path / "phone")
    _dashboard(monkeypatch, pocket)
    on_phone = _names(lambda emit: phone.chat({"message": "ask Sam to lunch today"}, emit))

    want = ["turn.start", "tool.start", "approval.request", "turn.end"]
    assert terminal == on_mac == on_phone == want


def test_a_pair_message_is_never_a_dashboard_command(monkeypatch):
    agent = _Agent()
    dashboard = _dashboard(monkeypatch, agent)
    dashboard.chat_stream("/pair 123456", lambda k, ev: None)
    assert agent.calls == ["/pair 123456"]   # a turn, which Alfred.respond answers


# ---- 5. the identity map ---------------------------------------------------------

def test_a_code_pairs_one_handle_once_and_expires(tmp_path):
    from estate.db import connect

    conn = connect(tmp_path)
    code = door.new_code(conn, now=0)
    assert len(code) == 6 and code.isdigit()
    assert door.person(conn, "discord", "42") == ""
    assert door.redeem(conn, code, "discord", "42", now=10) == "owner"
    assert door.person(conn, "discord", "42") == "owner"
    assert door.redeem(conn, code, "discord", "99", now=11) is None      # spent
    late = door.new_code(conn, now=0)
    assert door.redeem(conn, late, "phone", "pixel", now=door.PAIR_SECONDS + 1) is None
    assert door.redeem(conn, door.new_code(conn, now=0), "phone", "", now=1) is None  # no handle
    assert door.person(conn, "dashboard") == door.person(conn, "cli") == "owner"


def test_the_owner_on_the_phone_and_on_the_mac_is_one_person(tmp_path):
    from evals.helpers import response, text_block

    alfred = make_alfred(tmp_path, ScriptedClient([
        response([text_block(GATE)]), response([text_block("Very good.")]),
        response([text_block(GATE)]), response([text_block("Very good.")])]))
    code = door.new_code(alfred.conn)
    paired = alfred.respond(f"/pair {code}", source="phone", handle="pixel")
    assert paired.reply == door.PAIRED                       # no model call was spent on it
    on_phone = alfred.respond("tea, please", source="phone", handle="pixel")
    on_mac = alfred.respond("and biscuits", source="dashboard")
    assert on_phone.receipt["channel"]["person"] == on_mac.receipt["channel"]["person"] == "owner"
    metas = [r[0] for r in alfred.conn.execute(
        "SELECT meta FROM chat_log WHERE role = 'assistant' ORDER BY id")]
    assert len(metas) == 2 and all('"person": "owner"' in m for m in metas)   # /pair is not logged


def test_a_wrong_code_says_how_to_get_a_new_one(tmp_path):
    alfred = make_alfred(tmp_path, ScriptedClient([]))
    said = alfred.respond("/pair 000000", source="discord", handle="42").reply
    assert said == door.NOT_PAIRED and "estate pair" in said


# ---- review fixes ----------------------------------------------------------------

def test_a_failed_or_refused_first_copy_does_not_hold_its_key(monkeypatch):
    agent = _Agent()
    dashboard = _dashboard(monkeypatch, agent)
    replies = iter([RuntimeError("model down"), door.TOO_FAST.format(cap=20, source="dashboard"),
                    "Booked."])

    def respond(message, observer, source, stream):
        agent.calls.append(message)
        nxt = next(replies)
        if isinstance(nxt, Exception):
            raise nxt
        return SimpleNamespace(reply=nxt, tool_calls=[], iterations=1)

    agent.respond = respond
    got = []
    for _ in range(3):
        try:
            dashboard.chat_stream("book lunch", lambda k, ev: got.append(ev) if k == "done" else None,
                                  key="tap-9")
        except RuntimeError:
            pass
    assert agent.calls == ["book lunch"] * 3          # each retry ran: no stale answer
    assert got[-1]["reply"] == "Booked." and "duplicate" not in got[-1]


def test_the_harness_own_sources_are_unlimited_and_the_owners():
    assert door.INTERNAL == {"workshop", "scheduler", "brief"}  # the arenas are gone
    for source in ("workshop", "scheduler", "brief"):
        for _ in range(door.PER_MINUTE + 5):
            assert door.admit("/h", source, "seed line", now=1) == ""
        assert door.channel(source)["trust"] == "owner-mac"


def test_wrong_codes_drop_every_live_code(tmp_path):
    from estate.db import connect

    conn = connect(tmp_path)
    code = door.new_code(conn, now=0)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(door.MAX_MISSES):
        assert door.redeem(conn, wrong, "discord", "stranger", now=1) is None
    assert door.redeem(conn, code, "discord", "owner-account", now=2) is None   # dropped


def test_a_pairing_code_is_not_printed_to_the_terminal():
    import asyncio

    from estate.gateway.runner import run_gateway_turn

    class Runner:
        source = "discord"

        async def respond(self, text, handle=""):
            return SimpleNamespace(reply=door.PAIRED)

        def record_error(self, exc, *, action):
            return ""

        def clear_error(self):
            pass

    logs = []

    async def send(text):
        pass

    asyncio.run(run_gateway_turn(Runner(), "/pair 482913", send, logger=logs.append, handle="42"))
    assert not any("482913" in line for line in logs)


def test_the_plan_route_hook_says_a_tool_is_starting():
    import asyncio

    from estate.runtime import secrets_guard

    events = []
    registry = SimpleNamespace(get=lambda name: object())
    guard = secrets_guard.SecretsGuard(registry, lambda k, ev: events.append((k, ev)))
    hook = secrets_guard.pre_tool_use(guard)
    asyncio.run(hook({"tool_name": "list_events", "tool_input": {}}, "tu_1", None))
    assert events == [("tool_start", {"tool": "list_events"})]


def test_every_named_event_is_in_the_one_table():
    assert set(door.EVENTS.values()) >= {"turn.start", "item.delta", "tool.start",
                                         "approval.request", "turn.end"}
    assert door.envelope("gate", {"decision": "skip"}) == {"kind": "gate", "decision": "skip"}
    assert door.envelope("done", {"reply": "ok"})["event"] == "turn.end"
