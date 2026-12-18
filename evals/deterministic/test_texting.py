"""Texting for the house (decision 0230): Alfred, Fox and Donna text; Gordon never.

Offline and 0/1. The fixtures are the five mistakes the owner saw repeated:
speaking as him, introducing himself twice, misreading whose line is whose,
adding a goodnight he did not ask for, and sending without his Approve.
"""
from __future__ import annotations

import asyncio
import inspect
from datetime import UTC
from types import SimpleNamespace

import pytest

from estate.runtime import agents, approvals, fox, peers, texting
from estate.runtime.oracle import turns as oracle_turns
from estate.tools import imessage
from estate.tools import messages as outbox
from estate.tools.registry import Tool, ToolRegistry
from evals import texting_fixture
from evals.deterministic.test_fox import _app, fox_sdk  # noqa: F401  (a fixture)
from evals.deterministic.test_imessage import MUM, messages  # noqa: F401  (a fixture)


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    monkeypatch.setattr(imessage, "TZ", UTC)


# ---- 0. the Sana thread reads the right way round ----------------------------

def test_the_sana_thread_reads_oldest_first_with_whose_line_is_whose(tmp_path, monkeypatch):
    monkeypatch.setattr(imessage, "DB", texting_fixture.build(tmp_path / "chat.db"))
    monkeypatch.setattr(imessage, "CONTACTS", tmp_path / "no-contacts")
    out = imessage.read_imessages(texting_fixture.CHAT_ID)
    who = texting_fixture.SANA
    lines = [f"them ({who}): Are we still on for dinner on Saturday?",
             "you: Yes, 7.30 at the usual place.",
             f"them ({who}): Lovely. Priya is coming too"]
    at = [out.index(line) for line in lines]
    assert at == sorted(at), out
    assert imessage.READ_KEY in out


def test_a_plain_reply_to_sana_passes_and_is_sent_as_written():
    body = "Hello Sana, it's Alfred. The table is now booked for four."
    assert not imessage.draft_problem(body) and imessage.introduced(body, "alfred")
    assert imessage.signed(body) == body


# ---- 1. speaking as the owner is caught ------------------------------------------

@pytest.mark.parametrize("body", [
    "Miss you lots",
    "Night x",
    "Dad's probably right",
    "Love you, see you soon",
    "Goodnight Rosa, sleep well",
    "Sounds good xx",
    "Sounds good XX",
    "See you then xoxo",
])
def test_a_draft_that_speaks_as_the_owner_is_caught(body):
    assert imessage.draft_problem(body)


@pytest.mark.parametrize("body", [
    "Your dad's parcel arrived this morning.",
    "Mr Nair is running ten minutes late and will call at six.",
    "He asked me to confirm Thursday at 7pm.",
])
def test_a_plain_message_passes(body):
    assert imessage.draft_problem(body) == ""


# ---- 2. each agent introduces himself, in his own words, once (decision 0262) ----

NATURAL = {"alfred": "Hi Sana, it's Alfred, Mr Nair's assistant. The table is booked for four.",
           "fox": "Hello Sana, Lucius here, Mr Nair's engineer. The table is booked for four.",
           "oracle": "Hi Sana! This is Donna, Mr Nair's researcher. The table is booked for four."}
UNNAMED = "Hi Sana. The table is booked for four, see you on Saturday."


def test_a_double_introduction_comes_out_signed_once():
    # Decision 0262: "signed once" now means introduced once, in the agent's words
    out = imessage.signed("Alfred here: Hello Rosa, it's Alfred")
    assert out.count("Alfred") == 1 and out == "Alfred here: Hello Rosa"
    out = imessage.once("Hi Rosa, it's Donna. Donna here: the car is booked.")
    assert out == "Hi Rosa, it's Donna. the car is booked."


@pytest.mark.parametrize("agent", ["alfred", "fox", "oracle"])
def test_the_prefix_follows_the_agent(agent):
    # Decision 0262: no prefix follows any agent; the body goes as written
    assert not hasattr(imessage, "PREFIXES")
    assert imessage.signed("On my way", agent) == "On my way"
    assert imessage.signed(NATURAL[agent], agent) == NATURAL[agent]


def test_an_unknown_agent_signs_as_alfred():
    # Decision 0262: an unknown agent is held to Alfred's name, and gets no prefix
    assert imessage.signed("On my way", "gordon") == "On my way"
    assert imessage.introduced("Hi Sam, it's Alfred.", "gordon")
    assert "as Alfred" in imessage.refusal({"to": MUM, "body": UNNAMED}, "gordon")


def test_the_name_must_be_in_the_first_sentence_or_two():
    assert imessage.introduced("Hi Sam. It's Alfred here. Running late.", "alfred")
    assert not imessage.introduced("Hi Sam. Running late. Traffic is bad. Alfred", "alfred")
    assert imessage.introduced("Fox here, the car is booked.", "fox")
    assert imessage.introduced("Hi, Lucius, Mr Nair's engineer.", "fox")
    assert not imessage.introduced("Hi, it's Alfred.", "oracle")
    assert not imessage.introduced("Hi, it's Donna.", "gordon")   # unknown agents are Alfred


@pytest.mark.parametrize("agent, name", [("alfred", "Alfred"), ("fox", "Fox"), ("oracle", "Donna")])
def test_a_natural_introduction_is_queued_as_written(tmp_path, agent, name):
    check = _gate_for(tmp_path, agent)
    check({"to": MUM, "body": NATURAL[agent]})
    row = approvals.Store(tmp_path).get(1)
    assert row["tool"] == "send_imessage" and row["args"]["agent"] == agent
    assert imessage.card(row["args"]).endswith(f": {NATURAL[agent]}")


@pytest.mark.parametrize("agent, name", [("alfred", "Alfred"), ("fox", "Fox"), ("oracle", "Donna")])
def test_a_text_without_the_name_is_refused_before_any_card(tmp_path, agent, name):
    reason = _gate_for(tmp_path, agent)({"to": MUM, "body": UNNAMED})
    assert f"Introduce yourself naturally in the first line, as {name}" in reason
    assert "isn't Mr Nair" in reason
    assert approvals.Store(tmp_path).pending() == 0


@pytest.mark.parametrize("agent, name", [("alfred", "Alfred"), ("fox", "Fox"), ("oracle", "Donna")])
def test_a_double_introduction_is_queued_once(tmp_path, agent, name):
    body = f"{name} here: Hi Sam, it's {name}. The car is booked."
    _gate_for(tmp_path, agent)({"to": MUM, "body": body})
    card = imessage.card(approvals.Store(tmp_path).get(1)["args"])
    assert card.endswith(f": {name} here: Hi Sam, The car is booked.")
    assert card.count(name) == 1 + card.count(f"Drafted by {name}")


def test_another_agents_name_is_not_an_introduction():
    body = "Hi Sam, it's Donna, Mr Nair's researcher. The car is booked."
    assert "as Fox" in imessage.refusal({"to": MUM, "body": body}, "fox")
    assert imessage.refusal({"to": MUM, "body": body}, "oracle") == ""


# ---- 3. whose line is whose -------------------------------------------------------

def test_read_lines_say_you_and_them_oldest_first(messages):  # noqa: F811
    out = imessage.read_imessages(1)
    assert imessage.READ_KEY in out
    them = out.index(f"them (Mum ({MUM})): Did you land safely?")
    you = out.index("you: Yes, landed. Call you tonight.")
    assert them < you
    assert "2026-12-08 09:00 UTC" in out


# ---- 4. who holds the tools -------------------------------------------------------

def test_fox_and_donna_hold_the_three_tools_and_gordon_none():
    for agent in texting.TEXTERS:
        names = sorted(s["name"] for s in texting.registry(agent).schemas())
        assert names == sorted(texting.TOOLS)
    assert texting.registry(agents.GORDON).schemas() == []
    assert texting.hook(SimpleNamespace(), agents.GORDON, "text Sam") is None


def test_foxs_build_turn_holds_no_texting_tool(tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    fox.respond(app, "Add a test for the greeting.")
    (turn,) = seen
    names = {s["name"] for s in turn["server"].tools.schemas()}
    assert not names & set(texting.TOOLS)
    assert not any(t in str(turn.get("allowed")) for t in texting.TOOLS)


def test_donnas_desk_turn_holds_no_texting_tool():
    source = inspect.getsource(oracle_turns)
    assert "tools=ToolRegistry()" in source and "texting" not in source


def test_donnas_talk_carries_the_tools_and_a_hook_and_gordons_neither(
        tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    peers.respond(app, "oracle", "reply to Sana for me")
    peers.respond(app, "gordon", "text Sam for me")
    donna, gordon = seen
    # and look_into (15 Dec): research asked in his own words
    assert sorted(s["name"] for s in donna["server"].tools.schemas()) == sorted((*texting.TOOLS, "look_into"))
    assert donna["hooks"]
    assert not (gordon.get("server") and gordon["server"].tools.schemas())
    assert not gordon.get("hooks")


# ---- 5. every send waits for his Approve -----------------------------------------

def _hook(tmp_path, agent):
    app = SimpleNamespace(settings=SimpleNamespace(home=tmp_path), tracer=SimpleNamespace(turn_id="t1"))
    return texting.hook(app, agent, "reply to Sana")


def _run(check, name, args):
    return asyncio.run(check({"tool_name": f"mcp__alfred__{name}", "tool_input": args}, "c1", None))


def _denied(out) -> str:
    spec = out["hookSpecificOutput"]
    assert spec["permissionDecision"] == "deny"
    return spec["permissionDecisionReason"]


def test_a_send_is_queued_even_when_a_rule_would_allow_it(tmp_path):
    approvals.Store(tmp_path).add_rule("send_imessage", "", approvals.ALLOW)
    check = _hook(tmp_path, agents.FOX)
    _denied(_run(check, "send_imessage", {"to": MUM, "body": "Hi, it's Fox. The car is booked for 9am."}))
    store = approvals.Store(tmp_path)
    assert store.pending() == 1
    row = store.get(1)
    assert row["tool"] == "send_imessage" and row["args"]["agent"] == "fox"


def test_a_send_that_speaks_as_the_owner_is_refused_and_nothing_queued(tmp_path):
    check = _hook(tmp_path, agents.ORACLE)
    reason = _denied(_run(check, "send_imessage", {"to": MUM, "body": "Miss you lots, night x"}))
    assert "not Mr Nair" in reason and "Donna" in reason
    assert approvals.Store(tmp_path).pending() == 0


def test_a_read_runs_without_asking(tmp_path):
    check = _hook(tmp_path, agents.FOX)
    assert _run(check, "list_imessages", {}) == {}
    assert approvals.Store(tmp_path).pending() == 0


# ---- 6. the card he approves ------------------------------------------------------

def test_donnas_card_shows_the_whole_recipient_and_body_and_the_warning(messages):  # noqa: F811
    body = "Mr Nair asked me to confirm the booking for Saturday. " * 6
    args = {"to": MUM, "body": body, "agent": "oracle"}
    card = imessage.card(args)
    assert card.startswith(imessage.DONNA_WARNING)
    assert f"Mum ({MUM})" in card and body.strip() in card and "here: " not in card
    line = approvals.detail("send_imessage", args)
    assert len(line) > approvals.SUMMARY_MAX and imessage.DONNA_WARNING in line and body.strip() in line


def test_alfreds_card_shows_the_whole_body_too():
    """Decision 0237: every sender's card is whole, not only Donna's."""
    args = {"to": MUM, "body": "word " * 100}
    line = approvals.detail("send_imessage", args)
    assert ("word " * 100).strip() in line and "..." not in line
    assert imessage.DONNA_WARNING not in imessage.card(args)


def test_a_spoken_ask_for_donnas_text_names_the_recipient(messages):  # noqa: F811
    from estate.gateway import call
    args = {"to": MUM, "body": "The car is booked for 9am.", "agent": "oracle"}
    line = call.ask_line({"tool": "send_imessage", "summary": approvals.detail("send_imessage", args)})
    assert "Send iMessage to Mum" in line and "booked" not in line


# ---- 7. Alfred's own sends wait too, signed by the gate --------------------------

def _alfred_gate(tmp_path, runner=None):
    reg = imessage.make_tools(runner=runner)
    from estate.tools.registry import ToolRegistry
    registry = ToolRegistry()
    for tool in reg:
        registry.register(tool)
    return approvals.Gate(registry, tmp_path, turn_id="t1")


def _gate_for(tmp_path, agent):
    """One send through the gate `agent`'s send passes: Alfred's Gate, or the
    talk-turn hook for Fox and Donna. Returns what the model is told."""
    if agent == "alfred":
        gate = _alfred_gate(tmp_path)
        return lambda args: gate.execute("send_imessage", dict(args))
    check = _hook(tmp_path, agent)
    return lambda args: _denied(_run(check, "send_imessage", dict(args)))


def test_alfreds_send_waits_even_when_a_rule_would_allow_it(tmp_path):
    approvals.Store(tmp_path).add_rule("send_imessage", "", approvals.ALLOW)
    ran = []
    gate = _alfred_gate(tmp_path, runner=lambda *a, **k: ran.append(a))
    gate.execute("send_imessage", {"to": MUM, "body": "Hi, it's Alfred. The car is booked for 9am."})
    assert ran == [] and approvals.Store(tmp_path).pending() == 1


def test_an_agent_the_model_names_is_overwritten_by_the_gate(tmp_path):
    gate = _alfred_gate(tmp_path)
    gate.execute("send_imessage", {"to": MUM, "body": "Alfred here. The car is booked.", "agent": "oracle"})
    assert approvals.Store(tmp_path).get(1)["args"]["agent"] == "alfred"


def test_alfreds_draft_that_speaks_as_the_owner_is_refused(tmp_path):
    gate = _alfred_gate(tmp_path)
    out = gate.execute("send_imessage", {"to": MUM, "body": "Miss you lots x"})
    assert "never as Mr Nair" in out and approvals.Store(tmp_path).pending() == 0


@pytest.mark.parametrize("body", ["Mr Nair would love you to come on Saturday.",
                                  "The Project X review moved to Monday."])
def test_ordinary_texts_are_not_mistaken_for_his(body):
    assert imessage.draft_problem(body) == ""


# ---- 8. request 69: texting goes through send_imessage (decision 0235) ----------

REQUEST_69 = "Telescope is my pick. Selfridges might have the Lego or the books too xx"


@pytest.mark.parametrize("body, why", [
    (REQUEST_69, ""),
    ("Telescope is my pick.", "pick"),
    ("Selfridges might have the Lego or the books too xx", "kiss"),
])
def test_the_request_69_body_is_caught_for_my_pick_and_for_xx(body, why):
    assert why in imessage.draft_problem(body)


def test_fox_signs_as_lucius_alfred_as_alfred_and_donna_as_donna():
    # Decision 0262: each names himself in his own words; Fox answers to Lucius or Fox
    assert imessage.introduced("Hello Sam, Lucius here.", "fox")
    assert imessage.NAMES == {"alfred": "Alfred", "fox": "Fox", "oracle": "Donna"}
    assert imessage.signed("Fox here: The car is booked.", "fox") == "Fox here: The car is booked."


def _fake(name):
    ran = []
    tool = Tool(name=name, description=name, fn=lambda **k: ran.append(k) or "done",
                input_schema={"type": "object", "properties": {}})
    return tool, ran


def _text_gate(tmp_path, signer="alfred"):
    (tmp_path / "outbox").mkdir(exist_ok=True)
    registry, ran = ToolRegistry(), {}
    registry.register(outbox.make_tool(tmp_path))
    for name in ("draft_imessage", "draft_whatsapp"):
        tool, ran[name] = _fake(name)
        registry.register(tool)
    gate = approvals.Gate(registry, tmp_path, turn_id="t1")
    gate.signer = signer
    return gate, ran


@pytest.mark.parametrize("to", ["Rosa", "Rosa Smith", "+44 7700 900123"])
def test_send_message_to_someone_he_texts_is_refused_and_nothing_queued(tmp_path, monkeypatch, to):
    monkeypatch.setattr(imessage, "contact_names", lambda *a, **k: {"k": "Rosa Smith"})
    gate, _ = _text_gate(tmp_path)
    out = gate.execute("send_message", {"to": to, "body": "The telescope is in stock."})
    assert "use send_imessage" in out
    assert approvals.Store(tmp_path).pending() == 0
    assert list((tmp_path / "outbox").iterdir()) == []


def test_send_message_with_the_request_69_body_is_refused_even_by_email(tmp_path):
    gate, _ = _text_gate(tmp_path)
    out = gate.execute("send_message", {"to": "sam@example.com", "body": REQUEST_69})
    assert "never as Mr Nair" in out and "send_message" in out
    assert approvals.Store(tmp_path).pending() == 0


@pytest.mark.parametrize("tool", ["draft_imessage", "draft_whatsapp"])
def test_a_draft_with_the_request_69_body_is_refused(tmp_path, tool):
    approvals.Store(tmp_path).add_rule(tool, "", approvals.ALLOW)
    gate, ran = _text_gate(tmp_path)
    out = gate.execute(tool, {"to": "Rosa", "body": REQUEST_69})
    assert "never as Mr Nair" in out and tool in out
    assert ran[tool] == [] and approvals.Store(tmp_path).pending() == 0


def test_an_allowed_draft_runs_as_written_with_one_introduction(tmp_path):
    approvals.Store(tmp_path).add_rule("draft_imessage", "", approvals.ALLOW)
    gate, ran = _text_gate(tmp_path, signer="fox")
    gate.execute("draft_imessage", {"to": "Rosa", "body": "Fox here: it's Fox. The telescope is in stock."})
    assert ran["draft_imessage"] == [{"to": "Rosa", "body": "Fox here: The telescope is in stock."}]


@pytest.mark.parametrize("tool", ["draft_imessage", "draft_whatsapp"])
def test_a_draft_without_the_name_is_refused(tmp_path, tool):
    approvals.Store(tmp_path).add_rule(tool, "", approvals.ALLOW)
    gate, ran = _text_gate(tmp_path, signer="oracle")
    out = gate.execute(tool, {"to": "Rosa", "body": "The telescope is in stock."})
    assert "as Donna" in out and tool in out
    assert ran[tool] == [] and approvals.Store(tmp_path).pending() == 0


def test_a_plain_send_message_queues_and_its_outbox_file_is_signed_once(tmp_path):
    gate, _ = _text_gate(tmp_path)
    body = "Alfred here: Alfred here: hi there"
    gate.execute("send_message", {"to": "sam@example.com", "body": body})
    row = approvals.Store(tmp_path).get(1)
    assert row["tool"] == "send_message" and row["args"]["body"] == body
    outbox.make_tool(tmp_path).fn(**row["args"])
    (path,) = (tmp_path / "outbox").iterdir()
    assert path.read_text(encoding="utf-8").count("Alfred here:") == 1


def test_the_outbox_file_is_signed_once(tmp_path):
    (tmp_path / "outbox").mkdir()
    outbox.make_tool(tmp_path).fn(to="Sam", body="Alfred here: Running late.")
    (path,) = (tmp_path / "outbox").iterdir()
    assert path.read_text(encoding="utf-8") == "To: Sam\n\nAlfred here: Running late.\n"


def test_send_message_says_it_is_not_for_texting(tmp_path):
    assert "Not for texting: use send_imessage." in outbox.make_tool(tmp_path).description
