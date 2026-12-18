"""A hello to the whole team is answered by all four (decision 0216).

"Hello team", "morning everyone", "how are you all", or any plain hello sent
with "All four" picked, is small talk. It needs no tool and no approval, so
code decides it (a word list, no model) and each of Alfred, Fox, Donna and
Gordon then answers in turn. Anything with more in it than a greeting, to
the team or not, goes where it went before.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

from estate.loop import plan_route
from estate.runtime import agents, roster, stop, style, talk_models
from estate.runtime import workshop as workshop_mode
from estate.tools.registry import ToolRegistry

ALL = "all"          # the `to` field a client sends when "All four" is picked
ORDER = (agents.ALFRED, agents.FOX, agents.ORACLE, agents.GORDON)

# Words that address the team, and words a greeting is made of. A message is a
# team greeting when nothing is left once these are taken out, a greeting word
# was among them, and it was sent to all four or named the team.
TEAM = {"team", "group", "squad", "everyone", "everybody", "guys", "folks", "gents",
        "lads", "four", "crew", "all", "y", "ya", "yall"}
TEAM_PHRASE = re.compile(r"\b(?:team|group|squad|everyone|everybody|all of you|you all|"
                         r"y'all|all four|guys|folks|crew)\b", re.IGNORECASE)
HELLO = {"hello", "hi", "hey", "heya", "hiya", "howdy", "yo", "morning", "afternoon",
         "evening", "greetings", "gm", "sup", "hullo", "ahoy", "whats", "how"}
FILLER = {"good", "of", "you", "your", "are", "is", "doing", "going", "things", "today",
          "up", "there", "to", "the", "my", "and", "a", "all", "s", "everything", "do",
          "hows", "hope", "well", "having", "great", "day", "night", "mr", "nair", "vinay", "vinny"}


def is_greeting(message: str) -> bool:
    """Only a greeting or small talk: hello, hi, good morning, how are you."""
    words = re.findall(r"[a-z]+", message.lower().replace("'", ""))
    rest = [w for w in words if w not in TEAM and w not in FILLER]
    return bool(words) and not [w for w in rest if w not in HELLO] and any(w in HELLO for w in rest)


def to_team(message: str, to: str = "") -> bool:
    """Whether `message` is a greeting to the whole team."""
    named = to.strip().lower() == ALL or bool(TEAM_PHRASE.search(message))
    return named and is_greeting(message)


NOTE = """
## A hello to the whole team

Mr Nair has said hello to all four of you: you, Fox, Donna and Gordon, who are
fellow agents. Answer with one or two short, warm sentences in your own manner.
Do not use a tool, ask for an approval, or start any work: a greeting needs none.
"""


def alfred_reply(app, message: str, observer=None, stream: bool = False, source: str = "dashboard"):
    """Alfred's answer to a team greeting: a talk turn with no tools, logged as his."""
    from estate.runtime.session import load_soul  # noqa: PLC0415

    home = app.settings.home
    model = talk_models.model_for(home, agents.ALFRED, workshop_mode.model(app.settings.model or ""))
    system = load_soul(app.settings) + roster.for_alfred() + NOTE
    t0 = time.perf_counter()
    result = plan_route.run_turn(app.client, model=model, system=system, history=[],
                                 user_message=message, tools=ToolRegistry(), max_iterations=2,
                                 notify=observer, stream=stream, should_stop=stop.requested)
    result.reply = style.no_em_dashes(result.reply)
    app.memory.log_chat(message, result.reply, session_id=app.session.session_id, source=source,
                        meta={"model": model, "team_greeting": True,
                              "latency_ms": int((time.perf_counter() - t0) * 1000),
                              "at": datetime.now().isoformat(timespec="seconds")})
    return result


def can_run(provider: str) -> bool:
    """The four talk only on the Claude plan, as Fox, Donna and Gordon do alone."""
    return provider == plan_route.PROVIDER


def run(emit, turns: dict) -> None:
    """Run each agent's turn in order. `turns` maps an agent to a callable
    `turn(emit)`. Every turn but the last ends with a `done` marked `more`, so
    a page keeps its stream open for the next speaker; one that fails says
    so as that agent and the rest still answer."""
    from estate.loop.agent import error_text  # noqa: PLC0415

    for i, who in enumerate(ORDER):
        last = i == len(ORDER) - 1

        def tagged(kind, ev, last=last):
            if kind == "done":
                ev = {**ev, "team": True, **({} if last else {"more": True})}
            emit(kind, ev)
        try:
            turns[who](tagged)
        except Exception as exc:    # one agent failing must not silence the others
            tagged("done", {"error": error_text(exc), "reply": "", "agent": who})
