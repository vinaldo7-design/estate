"""Workshop offer: a chat message that asks for code work gets an offer, not a turn.

An ordinary chat turn has no files and no shell, so a message such as "fix the
bug in the gate" used to run a whole turn that ended in "send it again with
/workshop" (2026-12-08). Now the dashboard answers it at once with one line and
two buttons: Yes sends the same message to Fox as `/fox <message>` (decision
0072; it was `/workshop`), No sends it again as an ordinary turn that is not
checked again. Alfred never passes work to Fox on his own: only the Yes
button does (decision 0035).

The check is plain rules, no model call, so the offer costs nothing and takes
no time. It asks for a verb of doing and a thing in code close after it ("fix
... the bug", "run the evals"). A miss means an ordinary turn, as before; a
false offer costs one press of No.
"""

from __future__ import annotations

import re

LINE = "That's work for Fox, sir. Shall I pass it to him?"

_VERBS = (r"build|implement|add|fix|edit|change|update|refactor|write|create|make|run|"
          r"rename|remove|delete|wire|patch|debug|commit|merge|start|test|rewrite|port")
# Things that live in the repo. Calendar events, notes, memories and messages
# are not here: Alfred handles those in an ordinary turn.
_THINGS = (r"code|codebase|repo|repository|files?|functions?|modules?|class(?:es)?|"
           r"tests?|evals?|scripts?|prs?|pull requests?|branch(?:es)?|commits?|bugs?|"
           r"features?|tools?|endpoints?|migrations?|lint|views?|dashboard|"
           r"piece \d+|alfred/\S+|\S+\.(?:py|js|css|html|md|toml|json)")
_ASK = re.compile(rf"\b(?:{_VERBS})\b(?:\W+\w+){{0,6}}?\W+(?:{_THINGS})\b", re.IGNORECASE)
# A question about how something works is answered, not offered.
_QUESTION = re.compile(r"^\s*(?:what|why|how|when|where|who|which|explain|describe)\b",
                       re.IGNORECASE)


def asks(message: str) -> bool:
    """True when `message` asks for work that needs files or a shell."""
    text = (message or "").strip()
    if not text or text.startswith("/") or _QUESTION.match(text):
        return False
    return _ASK.search(text) is not None


def offer(message: str) -> dict:
    """The `done` payload the chat shows: the line and what Yes sends."""
    text = message.strip()
    return {"reply": LINE, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None,
            "offer": {"fox": f"/fox {text}", "plain": text}}
