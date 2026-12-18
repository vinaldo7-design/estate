"""How a text says who is writing it (decision 0262).

Every text an agent sends names its writer in its own words, in the first
sentence or two: Alfred; Lucius or Fox; Donna. Nothing is put in front by
code. A second introduction written straight after the first is cut, so
"Alfred here: Hello Rosa, it's Alfred" goes as "Alfred here: Hello Rosa".
The gate in imessage.refusal and imessage.text_refusal uses these.
"""

from __future__ import annotations

import re

# Each agent's name as a text says it, and what counts as saying it. Alfred is the default.
NAMES = {"alfred": "Alfred", "fox": "Fox", "oracle": "Donna"}
ROLES = {"alfred": "assistant", "fox": "engineer", "oracle": "researcher"}
_CALLED = {"alfred": re.compile(r"\balfred\b", re.IGNORECASE),
           "fox": re.compile(r"\b(?:lucius|fox)\b", re.IGNORECASE),
           "oracle": re.compile(r"\bdonna\b", re.IGNORECASE)}
OPENING_SENTENCES = 2
OPENING_CHARS = 200
_SENTENCE_END = re.compile(r"[.!?\n]+(?=\s|$)")
NO_INTRO = ("Not queued: that text does not say who is writing. Introduce yourself naturally in "
            "the first line, as {name}, so they know it isn't Mr Nair (for example \"Hi, it's "
            "{name}, Mr Nair's {role}.\"). Then call {tool} once more.")

_NAMES = r"(?:alfred|lucius(?:\s+fox)?|fox|donna)"
_SIGNED = re.compile(rf"^\s*{_NAMES}\s+here\b\s*[:,.\-]*\s*", re.IGNORECASE)
# "Alfred, Mr Nair's assistant." at the start
_OWN = re.compile(rf"^\s*{_NAMES}\s*,\s*(?:master\s+|mr\.?\s+)?nair[’']?s\s+\w+\s*[,.!:\-]*\s*",
                  re.IGNORECASE)
# "Hello Rosa, it's Alfred." : the greeting is kept, the introduction goes
_INTRO = re.compile(rf"^(?P<hello>(?:hi|hello|hey|dear|good\s+(?:morning|afternoon|evening))\b"
                    rf"[^,.!:\n]{{0,40}}[,!.:]?\s*)?(?:it[’']?s|it\s+is|this\s+is)\s+{_NAMES}"
                    rf"(?![’'\w])(?:\s*,\s*(?:master\s+|mr\.?\s+)?nair[’']?s\s+\w+)?\s*[,.!:\-]*\s*",
                    re.IGNORECASE)


def unsigned(body: str) -> str:
    """The text with every leading self-introduction taken off: "Alfred
    here:", "it's Alfred", "Alfred, Mr Nair's assistant" (decision 0230).
    The content checks read this, so an introduction is never judged as content."""
    text = (body or "").strip()
    while True:
        new = _OWN.sub("", _SIGNED.sub("", text, count=1), count=1)
        found = _INTRO.match(new)
        if found:
            hello, rest = (found.group("hello") or "").strip(), new[found.end():].strip()
            new = f"{hello} {rest}".strip() if rest else hello.rstrip(",:.!- ")
        if new == text:
            return text
        text = new


def writer(agent) -> str:
    """The agent a text is from: alfred, fox or oracle; anyone else is Alfred."""
    return agent if agent in NAMES else "alfred"


def _intro_end(text: str) -> int:
    """Where a self-introduction at the very start of `text` ends, or 0."""
    for pattern in (_SIGNED, _OWN, _INTRO):
        found = pattern.match(text)
        if found:
            return found.end()
    return 0


def once(body: str) -> str:
    """The text with its first self-introduction kept and a second one, written
    straight after it, cut: "Alfred here: Hello Rosa, it's Alfred" is sent as
    "Alfred here: Hello Rosa". Nothing is added."""
    text = (body or "").strip()
    end = _intro_end(text)
    if not end:
        return text
    head, rest = text[:end].rstrip(), unsigned(text[end:])
    return f"{head} {rest}" if rest else head.rstrip(",:.!- ")


def signed(body: str, agent: str = "alfred") -> str:
    """The text as it is sent: as the model wrote it, introduced once. `agent`
    adds nothing since decision 0262; the gate checks the name is there."""
    return once(body)


def opening(body: str) -> str:
    """The first two sentences of a text, at most OPENING_CHARS characters."""
    text, end = (body or "").strip(), 0
    for _ in range(OPENING_SENTENCES):
        found = _SENTENCE_END.search(text, end)
        if not found:
            end = len(text)
            break
        end = found.end()
    return text[:min(end, OPENING_CHARS)]


def introduced(body: str, agent: str = "alfred") -> bool:
    """True when the text names its writer in its first sentence or two:
    Alfred; Lucius or Fox; Donna."""
    return bool(_CALLED[writer(agent)].search(opening(body)))


def intro_problem(body: str, agent: str, tool: str) -> str:
    """NO_INTRO for `agent` when the text does not say who is writing, else ""."""
    if introduced(body, agent):
        return ""
    who = writer(agent)
    return NO_INTRO.format(name=NAMES[who], role=ROLES[who], tool=tool)
