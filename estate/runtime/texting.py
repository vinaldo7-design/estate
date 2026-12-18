"""Texting for the house: Fox and Donna text from a talk turn (decision 0230).

Alfred already carries the iMessage tools. A talk turn with Fox or Donna now
carries three of them, behind a hook:

    registry(agent)   list_imessages, read_imessages and send_imessage for
                      Fox and Donna; empty for anyone else (Gordon never texts)
    hook(app, agent, message)
                      the PreToolUse hook: a send that speaks as the owner is
                      refused and nothing is queued; every other send is
                      queued for his Approve, whatever a rule says, except
                      when his own next message plainly says "send it" and
                      the call repeats, byte for byte, the card or the
                      quoted draft the agent's last reply showed him: it is
                      sent and recorded as approved (decision 0263)
    exchange(app, agent, sid)
                      his message and the agent's last reply in this talk
                      thread, read from chat_log, for that check

Since decision 0235 the approval gate also checks and signs every text tool,
so the hook's check and the gate's agree.

Only talk turns call these. Fox's build turn and Donna's research desk never
do, so their work turns hold no texting tool. The queued request stores
`agent`, so the card names who drafted it. No prefix is added (decision
0262): the gate refuses a text whose opening does not name that agent, and
the body goes as written, with a doubled introduction cut to one.
"""
from __future__ import annotations

import json
import sqlite3

from estate.loop import plan_route
from estate.runtime import agents, approvals, send_it
from estate.tools import imessage
from estate.tools.registry import ToolRegistry

TOOLS = ("list_imessages", "read_imessages", "send_imessage")
TEXTERS = (agents.FOX, agents.ORACLE)
ITERATIONS = 6     # a talk turn that may text: list, read, send, then answer
REWRITE = ("Not queued: that text {why}. You are {name}, not Mr Nair. Rewrite it in your own "
           "voice with only what he asked for, then call send_imessage once more.")


def registry(agent: str, runner=None) -> ToolRegistry:
    """The texting tools a talk turn with `agent` carries: three, or none."""
    reg = ToolRegistry()
    if agent not in TEXTERS:
        return reg
    for tool in imessage.make_tools(runner=runner, agent=agent):
        if tool.name in TOOLS:
            reg.register(tool)
    return reg


def hook(app, agent: str, message: str, notify=None):
    """The PreToolUse hook for a talk turn, or None for an agent who does
    not text. Built inside the traced turn, so requests carry its turn id.
    `notify` is the turn's own: approval_queued, with any card a redraft
    withdrew, reaches the phone and the dashboard (decision 0250)."""
    if agent not in TEXTERS:
        return None
    # Decision 0250: a redraft replaces only within this agent's talk thread
    sid = getattr(getattr(app, "session", None), "session_id", "")
    asked, shown = exchange(app, agent, sid)
    gate = approvals.Gate(registry(agent), app.settings.home, turn_id=getattr(app.tracer, "turn_id", ""),
                          origin=lambda: f"{agents.DISPLAY[agent]} talk", user_message=message,
                          conversation=f"{agent} talk:{sid}" if sid else "", notify=notify,
                          asked=asked, shown=shown)
    gate.signer = agent

    async def check(input_data: dict, tool_use_id: str | None, context) -> dict:
        name = plan_route.tool_name(input_data.get("tool_name", ""))
        args = dict(input_data.get("tool_input") or {})
        if name == "send_imessage":
            why = imessage.draft_problem(str(args.get("body") or ""))
            if why:
                return _deny(REWRITE.format(why=why, name=agents.DISPLAY[agent]))
        # The gate queues every send, rule or none, signed by `agent`, or sends
        # the card he just saw on his own "send it" (decision 0263).
        action, text = gate.check(name, args, tool_use_id or "")
        return {} if action != "stop" else _deny(text)
    return check


def exchange(app, agent: str, sid: str) -> tuple[str, str]:
    """(his message, `agent`'s reply to it): the last exchange of this talk
    thread in chat_log, which his "send it" answers (decision 0263). A reply
    composed by code from the records (`act`) quotes others' words, so it
    never counts as shown. ("", "") when there is none or it cannot be read."""
    conn = getattr(getattr(app, "memory", None), "conn", None)
    if conn is None or not sid:
        return "", ""
    try:
        rows = conn.execute("SELECT role, content, meta FROM chat_log WHERE source = ? AND session_id = ? "
                            "ORDER BY id DESC LIMIT 2", (agent, sid)).fetchall()
    except sqlite3.Error:
        return "", ""
    asked, shown = send_it.last_exchange([{"role": r[0], "content": r[1]} for r in reversed(rows)])
    return (asked, "") if any(r[0] == "assistant" and _act(r[2]) for r in rows) else (asked, shown)


def _act(meta) -> bool:
    try:
        return bool(json.loads(meta or "{}").get("act"))
    except (TypeError, ValueError, AttributeError):
        return False


def _deny(text: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": text}}


def waiting(app, reply: str) -> str:
    """The reply with the waiting line for any text this turn queued. A turn
    with no id has nothing of its own waiting, so it adds nothing."""
    turn_id = getattr(app.tracer, "turn_id", "")
    if not turn_id:
        return reply
    return reply + approvals.waiting_note(app.settings.home, turn_id, reply)
