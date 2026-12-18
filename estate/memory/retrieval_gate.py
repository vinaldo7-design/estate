"""HERO MOMENT #1 — the gate that decides WHETHER to retrieve memory at all.

The top audience question across platforms: "why hit the memory store every
turn?" Default-on retrieval is (a) slow — an extra search before every reply —
and (b) worse: irrelevant memories bias the answer ("over-interpretation").

So before touching any store, a cheap fast model answers one question:
    does THIS message need the user's memory?
"what's 2+2" → no. "when am I meeting Alex?" → yes, and here's the search query.

Cost: one small-model call (~a few hundred tokens). Payoff: retrieval only
when it helps. This is the same judge pattern as LLM-as-judge in evals —
a small model making one narrow decision.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta

import anthropic

GATE_PROMPT = """\
You are a retrieval gate for a personal assistant's long-term memory.
Given the user's message, decide if answering well requires the user's stored
memories (facts about people, projects, preferences, or past events).

Reply with ONLY this JSON, nothing else:
{{"retrieve": true/false, "query": "<search keywords if true, else empty>", "reason": "<5 words>"}}

General knowledge, math, small talk, or self-contained requests → false.
Anything referencing the user's life, people, plans, or history → true.

User message: {message}"""

# Decision 0019: the accuracy set. Each message is labelled True (retrieve) or
# False (skip). The rule path is held to it in evals/deterministic, the model
# path in evals/judge, and the Gate audit page shows both.
LABELLED: tuple[tuple[str, bool], ...] = (
    ("hi", False), ("Hello Alfred", False), ("hey", False), ("Good morning", False),
    ("morning alfred", False), ("Thanks!", False), ("thank you so much", False),
    ("cheers", False), ("Thanks, appreciate it", False), ("ok", False),
    ("sounds good", False), ("perfect, thanks", False), ("yes please", False),
    ("go ahead", False), ("/model haiku", False), ("/record off", False),
    ("/triage what's on today", False), ("That's awesome lol", False),
    ("the second one", False), ("make it shorter", False), ("how are you?", False),
    ("What's 17 times 23?", False), ("Translate 'good night' into French", False),
    ("Explain how prompt caching works", False), ("Write a haiku about rain", False),
    ("What is the capital of Portugal?", False), ("How many ounces in a pound?", False),
    ("Summarise the plot of Hamlet in two lines", False),
    ("When is my meeting with Alex?", True), ("What's my dog's name?", True),
    ("Which language do I prefer for backend work?", True), ("What did I do last week?", True),
    ("Who was at the party last Saturday?", True), ("What's Sarah's phone number?", True),
    ("Remind me what I promised Priya", True), ("What did we decide about the Lisbon trip?", True),
    ("How did my talk go in November?", True), ("What did I have for breakfast yesterday?", True),
    ("Where am I staying in London?", True), ("What's the name of my accountant?", True),
    ("Did I already send the invoice to Acme?", True), ("What do you know about Raj?", True),
    ("When does my flight land?", True), ("What are my preferences for meeting times?", True),
    ("Tell me about the alfred-platform project", True),
    ("What happened with the landlord yesterday?", True),
    ("Hi Alfred, when am I seeing Mum?", True), ("Thanks, and what was Alex's new address?", True),
    ("Raj's number", True), ("ok, and Priya?", True),
)

# ---- decision 0019: rules first, then the cache, then the model ---------------
# A rule only ever says skip. A message made only of courtesy words (a
# greeting, thanks, an acknowledgement, a short follow-up like "make it
# shorter") cannot be asking about the owner's life, so it costs no model call.
# Any other word, a name, a digit or a possessive sends it to the model.
_GREET = {"hi", "hello", "hey", "hiya", "yo", "howdy", "morning", "afternoon", "evening", "good"}
_THANK = {"thanks", "thank", "cheers", "ta", "appreciate", "appreciated"}
_COURTESY = _GREET | _THANK | {
    "ok", "okay", "k", "cool", "great", "perfect", "nice", "lovely", "brilliant", "awesome", "lol",
    "haha", "sounds", "got", "noted", "yes", "yep", "yeah", "yup", "sure", "fine", "right",
    "alright", "no", "nope", "nah", "please", "go", "ahead", "do", "it", "on", "carry", "that's",
    "thats", "that", "is", "all", "done", "bye", "goodbye", "night", "see", "later", "you", "so",
    "much", "very", "how", "are", "going", "it's", "its", "alfred", "sir", "the", "a", "an",
    "this", "one", "first", "second", "third", "other", "again", "shorter", "longer", "simpler",
    "more", "less", "make", "try", "instead", "both"}
_WORD = re.compile(r"[a-z']+")
MAX_RULE_WORDS = 6
CACHE_SECONDS = 3600
CACHE_SIZE = 256


def by_rule(message: str) -> str:
    """Why a rule skips `message` ("greeting", "thanks", "slash command",
    "short follow-up"), or "" when the model must decide."""
    text = (message or "").strip()
    if text.startswith("/"):
        return "slash command"
    words = _WORD.findall(text.lower())
    # a name in another script, an accent or an emoji may be the point
    if (not text.isascii() or not words or len(words) > MAX_RULE_WORDS or any(c.isdigit() for c in text)
            or any(w not in _COURTESY for w in words)):
        return ""
    if any(w in _THANK for w in words):
        return "thanks"
    if words[0] in _GREET or words[:2] == ["how", "are"]:
        return "greeting"
    return "short follow-up"


def normalise(message: str) -> str:
    """The cache key: case, spacing and closing punctuation do not count."""
    return " ".join((message or "").lower().split()).rstrip("?!. ")


def _failed_open(reason: str) -> bool:
    return "failed open" in reason or "failing open" in reason


def decide(client, small_model: str, message: str, cache: dict | None = None,
           now: float | None = None) -> tuple[bool, str, str, str]:
    """(retrieve?, query, reason, by): `by` is "rule", "cache" or "model".
    `cache` maps a normalised message to (time, decision); the caller owns it."""
    if reason := by_rule(message):
        return False, "", f"rule: {reason}", "rule"
    key, now = normalise(message), time.time() if now is None else now
    if cache is not None and key in cache and now - cache[key][0] < CACHE_SECONDS:
        return (*cache[key][1], "cache")
    got = should_retrieve(client, small_model, message)
    if cache is not None and not _failed_open(got[2]):
        if len(cache) >= CACHE_SIZE:
            cache.pop(next(iter(cache)))
        cache[key] = (now, got)
    return (*got, "model")


def rule_accuracy(cases=LABELLED) -> dict:
    """The rule path on the labelled set: how many it decided, and any it got
    wrong (a retrieve message it skipped). Shown on the Gate audit page."""
    ruled = [(m, needs) for m, needs in cases if by_rule(m)]
    wrong = [m for m, needs in ruled if needs]
    return {"cases": len(cases), "ruled": len(ruled), "right": len(ruled) - len(wrong),
            "wrong": wrong}


# ---- decision 0019: time words become a date window on the episode search ----
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december")
_IN_MONTH = re.compile(r"\b(?:in|during|since|from)\s+(" + "|".join(_MONTHS) + r")\b")


def _today() -> date:
    return date.today()


def _month_start(year: int, month: int) -> date:
    return date(year + (month - 1) // 12, (month - 1) % 12 + 1, 1)


def date_window(message: str, today: date | None = None) -> tuple[str, str, str] | None:
    """(since, until, phrase) for the first time phrase in `message`, as ISO
    dates with `until` exclusive, or None. Weeks start on Monday."""
    low, today = (message or "").lower(), today or _today()
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    spans = [
        # decision 0027: last night runs past midnight, so it is yesterday and today
        (r"\blast night\b|\bovernight\b", today - timedelta(days=1), today + timedelta(days=1)),
        (r"\byesterday\b", today - timedelta(days=1), today),
        (r"\btoday\b", today, today + timedelta(days=1)),
        (r"\blast week\b", monday - timedelta(days=7), monday),
        (r"\bthis week\b", monday, monday + timedelta(days=7)),
        (r"\blast month\b", _month_start(first.year, first.month - 1), first),
        (r"\bthis month\b", first, _month_start(first.year, first.month + 1)),
    ]
    for pattern, since, until in spans:
        if m := re.search(pattern, low):
            return since.isoformat(), until.isoformat(), m.group(0)
    if m := _IN_MONTH.search(low):
        month = _MONTHS.index(m.group(1)) + 1
        start = date(today.year if month <= today.month else today.year - 1, month, 1)
        # "in"/"during" a month is that month; "since"/"from" one runs to today
        until = (today + timedelta(days=1) if m.group(0).startswith(("since", "from"))
                 else _month_start(start.year, month + 1))
        return start.isoformat(), until.isoformat(), m.group(0)
    return None


def should_retrieve(
    client: anthropic.Anthropic, small_model: str, message: str
) -> tuple[bool, str, str]:
    """Returns (retrieve?, search_query, reason). Fails open: if the gate
    itself errors, we retrieve — a stale memory beats a lost one."""
    try:
        response = client.messages.create(
            model=small_model,
            # generous budget: reasoning models (Kimi K3, ...) spend a thinking
            # block BEFORE the JSON — 100 tokens was truncating the answer away
            max_tokens=600,
            messages=[{"role": "user", "content": GATE_PROMPT.format(message=message)}],
        )
        text = "".join(b.text for b in response.content if b.type == "text")
        if "{" not in text:   # a reasoning-only / truncated reply, not an error
            return True, message, "gate returned no JSON — failing open"
        decision = json.loads(text[text.index("{") : text.rindex("}") + 1])
        return bool(decision.get("retrieve")), decision.get("query", message), decision.get("reason", "")
    except Exception as exc:
        return True, message, f"gate failed open ({type(exc).__name__})"
