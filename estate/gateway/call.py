"""Call mode: talking to Alfred like a phone call (dashboard now, phone later).

The browser keeps the mic open and works out when you have stopped talking.
Each sentence you say is one turn on the voice channel, so the reply is shaped
short and plain (decision 0019) and spoken in the cloned voice
(estate/gateway/voice.py). This module holds the call's words, so they can be
pinned by deterministic evals and shared by every door:

  narrate(tool)    what Alfred says as a tool starts, so you hear the work happen
  heard_verdict()  whether what you said to a waiting write was a yes or a no
  ask_line(req)    how Alfred asks for that yes out loud
  done_line()      what he says once a yes has run: "Sent, sir." only on a real send
  greeting(hour)   how he answers when you call, by the phone's time of day

A write still waits in the approval queue (decision 0005). On a call a spoken
yes approves it, through the same verdict as the Approvals page.
"""

from __future__ import annotations

import random
import re

# What Alfred says as each tool starts. A tool not listed gets its own name.
PHRASES = {
    "list_events": "Checking your calendar.",
    "create_event": "Putting that in your calendar.",
    "search_memory": "Looking through what I remember.",
    "search_web": "Let me look that up.",
    "get_weather": "Checking the weather.",
    "read_page": "Let me have a read.",
    "save_note": "Writing that down.",
    "send_message": "Drafting that message.",
    "own_work": "Looking at my build notes.",
    "pass_to_fox": "Writing that up for Fox.",
    "forward": "Fetching Fox's report.",
    "builds": "Looking at Fox's job board.",
    "disk_report": "Looking at what fills your disk.",
    "move_to_trash": "Moving those to the Bin.",
    "read_result": "Reading the result.",
    "manage_memory": "Updating what I remember.",
    "update_soul": "Updating my standing rules.",
    "create_skill": "Writing a new skill.",
    "edit_skill": "Editing a skill.",
    "choose_model": "Choosing a model.",
    "switch_route": "Switching route.",
}


def narrate(tool: str) -> str:
    """One short line for a tool that is starting."""
    tool = (tool or "").strip()
    if not tool:
        return ""
    return PHRASES.get(tool) or f"Working on it: {tool.replace('_', ' ')}."


_YES = re.compile(r"^(yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|approve|approved|"
                  r"please do|go for it|confirm|confirmed|affirmative)\b")
_NO = re.compile(r"^(no|nope|nah|don'?t|do not|cancel|decline|declined|stop|"
                 r"hold off|not now|never mind|negative)\b")


def heard_verdict(text: str) -> str | None:
    """"approve" or "decline" when what you said opens with a plain yes or no,
    else None, and the words go to Alfred as an ordinary message. "No" is read
    first, so "no, don't" is never taken for a yes."""
    said = re.sub(r"[^a-z' ]", " ", (text or "").lower())
    said = re.sub(r"\s+", " ", said).strip()
    said = re.sub(r"^(alfred|um|uh|well|so)\s+", "", said)
    if _NO.match(said):
        return "decline"
    if _YES.match(said):
        return "approve"
    return None


# Writes that send something to another person. Their summary carries the
# text itself after the first ": ", and the yes is never asked by reading it.
# The text is the agent's own, introduced in its own words, with no prefix
# added (decision 0262), so nothing here strips or expects one.
SEND_TOOLS = ("send_imessage",)


def ask_line(request: dict, fresh: bool = False) -> str:
    """How Alfred asks for a spoken yes to one waiting write.

    `fresh`: the write was queued by the turn he just spoke, whose reply has
    described it, so the ask is the question alone (decision 0208). Otherwise
    the ask names it, and a send is named by its recipient, never its text."""
    tool = str(request.get("tool") or "")
    if fresh:
        ask = "Shall I send it, sir?" if tool in SEND_TOOLS else "Shall I go ahead, sir?"
        warn = _apple_prompt(tool)   # decision 0276: said at once, not after a timeout
        return f"{warn} {ask}" if warn else ask
    summary = str(request.get("summary") or tool or "a change").strip().rstrip(".")
    if tool in SEND_TOOLS:
        # Named from "Send iMessage to", past any warning before it (Donna's, 0230)
        start = summary.find("Send iMessage to ")
        summary = summary[max(start, 0):].split(": ", 1)[0]
    return f"This one needs your yes: {summary}. Shall I go ahead?"


def done_line(tool: str, result: str) -> str:
    """What Alfred says once a spoken yes has run (decision 0208). One short
    line, said only after the run returned: "Sent, sir." only when the send
    reports that it went, and a plain line when it did not."""
    result = str(result or "")
    if tool in SEND_TOOLS:
        if result.startswith("Sent to "):
            return "Sent, sir."
        if "Automation" in result:
            return ("That didn't send, sir: Messages needs my permission, under Automation "
                    "in System Settings.")
        return "That didn't send, sir. The reason is on the Approvals page."
    if result.startswith(("Reminder failed", "Note failed")):   # decision 0276
        start = result.find("The Mac is showing a permission prompt")
        if start >= 0:
            return "That didn't go through, sir. " + result[start:].split(" (It timed out", 1)[0]
    if result.startswith(("Error running", "Reminder failed", "Note failed")):
        return "That didn't go through, sir. The reason is on the Approvals page."
    return "Done, sir."


def _apple_prompt(tool: str) -> str:
    """The permission prompt line known today for an Apple write (0276)."""
    from estate.tools import apple

    app = apple.TOOL_APPS.get(tool)
    return apple.known_prompt(app) if app else ""


def settled_line(verb: str, count: int, failed: int = 0) -> str:
    """What Alfred says after one yes or no settled `count` waiting writes at
    once, such as an interview's answers (decision 0069). One short line."""
    done = count - failed
    if verb == "approve":
        line = f"Done. All {count} kept." if not failed else f"{done} of {count} kept."
    else:
        line = f"Very well. None of the {count} kept." if not failed else f"{done} of {count} declined."
    if failed:
        line += f" {failed} didn't go through: they are still on the Approvals page."
    return line


# How he answers a call, by the phone's own time of day. Never "I'm
# listening": the core already shows that. One line, short, in his voice.
GREETINGS = {
    "morning": (
        "Good morning, sir. The day is unwritten. Where shall we start?",
        "Morning, Master Nair. Up with the larks, I see. What can I do?",
        "Good morning, sir. I have the kettle on, figuratively. What do you need?",
        "Ah, sir. Bright and early. What shall we tackle first?",
    ),
    "afternoon": (
        "Good afternoon, sir. You have my full attention.",
        "Afternoon, Master Nair. What are we up to?",
        "Sir. Always a pleasure. What can I do for you?",
        "Good afternoon, sir. Shall I take something off your plate?",
    ),
    "evening": (
        "Good evening, sir. How was the day?",
        "Evening, Master Nair. What can I do for you tonight?",
        "Ah, there you are, sir. What do you need?",
        "Good evening, sir. Shall we see to whatever is left of the day?",
    ),
    "night": (
        "Burning the midnight oil, sir? I'm here. What is it?",
        "Still up, Master Nair? Very well. How can I help?",
        "A late call, sir. Nothing alarming, I hope. Go ahead.",
        "The house is quiet, sir, and I'm all yours. What is it?",
    ),
    "any": (
        "At your service, sir.",
        "You rang, sir?",
        "Alfred here. What can I do for you, sir?",
    ),
}


def part_of_day(hour: int) -> str:
    """morning 5 to 11, afternoon 12 to 16, evening 17 to 21, night otherwise."""
    if 5 <= hour <= 11:
        return "morning"
    if 12 <= hour <= 16:
        return "afternoon"
    if 17 <= hour <= 21:
        return "evening"
    return "night"


# Decision 0074: Fox answers his own calls, in his own manner. He calls the
# owner Mr Nair, never sir, and never Master Nair: that is Alfred's.
FOX_GREETINGS = (
    "Fox here, Mr Nair. What are we building?",
    "Fox. Go ahead, Mr Nair.",
    "Fox. You have the workshop, Mr Nair. What is it?",
)
# Donna and Gordon answer their own calls too, each in the manner of their
# persona (estate/runtime/personas/ORACLE.md and GORDON.md): Donna calls the
# owner Vinny, Gordon calls him Vinay.
DONNA_GREETINGS = (
    "Donna here, Vinny.",
    "Donna. You rang, Vinny?",
    "Donna here. What do you need found, Vinny?",
)
GORDON_GREETINGS = (
    "Gordon. Go ahead, Vinay.",
    "Gordon here, Vinay.",
    "Commissioner Gordon. What needs checking, Vinay?",
)
OWN_GREETINGS = {"fox": FOX_GREETINGS, "oracle": DONNA_GREETINGS, "gordon": GORDON_GREETINGS}
# What the line says as it is handed over, before the other agent greets.
HANDOVER = {"fox": "Putting you through to Fox.", "alfred": "Putting you back to Alfred."}


def greeting(hour, last: str = "", rng: random.Random | None = None, agent: str = "alfred") -> str:
    """One line to open a call with, for `hour` (0 to 23) on the phone's clock.
    Picked from that part of the day's lines and the any-time ones, never the
    `last` line the phone heard. A missing or odd hour gets an any-time line.
    A call with Fox, Donna or Gordon gets one of their own lines, whatever the hour."""
    try:
        h = int(hour)
    except (TypeError, ValueError):
        h = -1
    own = OWN_GREETINGS.get(agent)
    pool = list(own or GREETINGS["any"])
    if 0 <= h <= 23 and not own:
        pool += GREETINGS[part_of_day(h)]
    fresh = [line for line in pool if line != last] or pool
    return (rng or random).choice(fresh)
