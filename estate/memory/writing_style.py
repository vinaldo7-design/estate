"""Writes like you: how the owner writes, counted from his own text (decision 0062).

The profile is built from messages the owner wrote himself, never from
Alfred's replies, and kept as one small JSON file in Alfred's home. It is
rebuilt only on demand (`estate style rebuild`) and used only on a turn that
drafts something for the owner to send: `block()` is the short text that turn's
prompt gets. Counting only: no model call, nothing leaves the Mac.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

FILE = "writing_style.json"
VERSION = 1
MIN_MESSAGES = 5        # fewer than this and the counts mean nothing
MAX_CHARS = 1500        # longer than this is a paste, not his writing
READ_LIMIT = 2000       # the newest messages read
EM_DASH = "—"
# Channels where only the owner types. Discord and WhatsApp can carry other
# people's messages, and brief, scheduler and workshop rows are written by code.
OWN_SOURCES = ("cli", "dashboard", "phone", "voice")

GREETINGS = ("good morning", "hi", "hey", "hello", "hiya", "morning", "dear", "yo")
# matched only as a whole last line, or after the last comma of one line
SIGN_OFFS = ("thank you", "thanks", "thx", "cheers", "regards", "best wishes")
# formal drafting words a model reaches for; listed as avoided when he never uses one
WATCH = ("regards", "kindly", "furthermore", "delve", "sincerely", "apologies",
         "hereby", "please find", "hope this finds you", "warmly")
STOP = frozenset((
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does", "for",
    "from", "get", "got", "has", "have", "he", "her", "him", "his", "how", "i", "i'm", "if",
    "in", "is", "it", "it's", "its", "just", "me", "my", "no", "not", "of", "on", "or",
    "our", "she", "so", "that", "the", "their", "them", "then", "there", "they", "this",
    "to", "up", "us", "was", "we", "what", "when", "where", "which", "who", "will", "with",
    "would", "you", "your", "yes", "okay", "ok", "also", "all", "any", "into", "out",
    "about", "more", "some", "than", "too", "very", "did", "don't", "can't", "let's"))

# "draft a reply", "send a message", "reply to sam", "text sam", "email the landlord".
# A following word that is not a recipient ("tell me", "message from") does not count.
_NOT_RECIPIENT = (r"(?!(?:me|us|you|it|i|my|from|in|on|about|was|is|that|this|what|if"
                  r"|and|or|are|has|will|address|file|thread|said|says)\b)")
# a noun after one of these ("did my email go through") is not a verb
_NOUN_BEFORE = "".join(f"(?<!{w} )" for w in (
    "my", "the", "a", "an", "last", "your", "this", "that", "his", "her", "their", "any", "each"))
_DRAFTS = r"(?:message|text|email|note|reply|whatsapp|imessage)"
_DRAFTING = re.compile(
    r"(?<!the )(?<!this )(?<!that )\b(?:draft|compose)\b"
    r"|\bsend (?:\w+ ){0,2}?" + _DRAFTS + r"\b"
    r"|\bwrite (?:a |an )?(?:\w+ )?" + _DRAFTS + r"\b"
    r"|\b(?:reply|respond) to\b|\bwrite back\b"
    r"|\bwrite to (?!(?:a |the )?(?:file|disk|db|database|log)\b)"
    r"|\blet \w+ know\b"
    r"|" + _NOUN_BEFORE +
    r"\b(?:message|text|email|whatsapp|imessage|tell|remind)\s+" + _NOT_RECIPIENT + r"[a-z]",
    re.IGNORECASE)


def is_drafting(message: str) -> bool:
    """Does this message ask Alfred to draft something the owner will send?"""
    return bool(_DRAFTING.search(message or ""))


def owner_texts(conn: sqlite3.Connection, limit: int = READ_LIMIT) -> list[str]:
    """The owner's own messages to Alfred, newest first, from the channels in
    OWN_SOURCES: slash commands, pastes and what he shared from his phone
    (decision 0063) left out. Only reads."""
    from estate.gateway import share
    marks = ", ".join("?" * len(OWN_SOURCES))
    rows = conn.execute(
        "SELECT content FROM chat_log WHERE role = 'user' "
        f"AND COALESCE(source, 'cli') IN ({marks}) ORDER BY id DESC LIMIT ?",
        (*OWN_SOURCES, limit))
    texts = []
    for (content,) in rows:
        text = (content or "").strip()
        if text and not text.startswith("/") and len(text) <= MAX_CHARS and not share.is_shared(text):
            texts.append(text)
    return texts


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z][a-z']*", text.lower())


def _opening(text: str, phrases: tuple[str, ...]) -> str:
    head = " ".join(_words(text)[:3])
    return next((p for p in phrases if head == p or head.startswith(p + " ")), "")


def _closing(text: str, phrases: tuple[str, ...]) -> str:
    """The sign-off: the whole last line of several, or what follows the
    last comma of one line ("see you then, thanks")."""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    last = lines[-1] if len(lines) > 1 else lines[-1].rsplit(",", 1)[-1]
    if len(lines) == 1 and "," not in lines[0] and len(_words(last)) > 2:
        return ""
    tail = " ".join(_words(last))
    return next((p for p in phrases if tail == p), "")


def _rate(count: int, total: int) -> float:
    return round(count / total, 2) if total else 0.0


def _percentile(values: list[int], share: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))] if ordered else 0


def _habit(found: list[str], total: int) -> dict:
    seen = Counter(f for f in found if f)
    return {"rate": _rate(sum(seen.values()), total),
            "common": [p for p, _ in seen.most_common(3)]}


def build_profile(texts: list[str], sources: dict | None = None) -> dict | None:
    """The counted profile of `texts`, or None when there are too few."""
    texts = [t.strip() for t in texts if t and t.strip()]
    total = len(texts)
    if total < MIN_MESSAGES:
        return None
    lengths = [len(_words(t)) for t in texts]
    joined = "\n".join(texts).lower()
    in_messages = Counter(w for t in texts for w in set(_words(t))
                          if len(w) >= 3 and w not in STOP)
    return {
        "version": VERSION,
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": dict(sources or {"chat": total}),
        "messages": total,
        "words": {"median": _percentile(lengths, 0.5), "p90": _percentile(lengths, 0.9)},
        "greeting": _habit([_opening(t, GREETINGS) for t in texts], total),
        "sign_off": _habit([_closing(t, SIGN_OFFS) for t in texts], total),
        "punctuation": {
            "em_dash": _rate(sum(EM_DASH in t for t in texts), total),
            "exclamation": _rate(sum("!" in t for t in texts), total),
            "question": _rate(sum("?" in t for t in texts), total),
            "full_stop_end": _rate(sum(t.endswith(".") for t in texts), total),
            "lowercase_start": _rate(sum(t[0].islower() for t in texts), total),
            "ellipsis": _rate(sum("..." in t for t in texts), total),
        },
        "uses": [w for w, n in in_messages.most_common(8) if n >= 2],
        "avoids": [w for w in WATCH if not re.search(rf"\b{re.escape(w)}\b", joined)],
    }


def path_for(home: Path) -> Path:
    return Path(home) / FILE


def load(home: Path) -> dict | None:
    """The saved profile, or None when there is none or it cannot be read."""
    try:
        data = json.loads(path_for(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None


def rebuild(conn: sqlite3.Connection, home: Path) -> dict | None:
    """Count the owner's messages and save the profile in Alfred's home.
    Writes nothing when there are too few messages."""
    profile = build_profile(owner_texts(conn))
    if profile is not None:
        path_for(home).write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return profile


def _often(rate: float) -> str:
    if rate >= 0.6:
        return "usually"
    if rate >= 0.25:
        return "often"
    return "rarely"


def _habit_line(name: str, habit: dict) -> str:
    if habit["rate"] < 0.25 or not habit["common"]:
        return f"- {name}: usually none."
    return f"- {name}: {_often(habit['rate'])} " + " or ".join(f'"{p}"' for p in habit["common"]) + "."


def block(profile: dict | None) -> str:
    """The short prompt block a drafting turn gets, or "" with no profile."""
    if not profile:
        return ""
    try:
        return _render(profile)
    except (KeyError, TypeError, IndexError):
        return ""      # a hand-edited or damaged file: no block, never a broken turn


def _render(profile: dict) -> str:
    p = profile["punctuation"]
    marks = ["never an em-dash" if p["em_dash"] == 0 else f"{_often(p['em_dash'])} an em-dash",
             f"{_often(p['lowercase_start'])} starts lowercase",
             f"{_often(p['full_stop_end'])} ends with a full stop",
             f"{_often(p['exclamation'])} uses '!'"]
    lines = [
        ("\nThis turn drafts something for the owner to send. Write the draft (only the "
         "body you pass to send_message, draft_imessage or draft_whatsapp) the way he "
         f"writes, counted from {profile['messages']} of his own messages:"),
        (f"- Length: about {profile['words']['median']} words, rarely over "
         f"{profile['words']['p90']}."),
        _habit_line("Greeting", profile["greeting"]),
        _habit_line("Sign-off", profile["sign_off"]),
        "- Punctuation: " + ", ".join(marks) + ".",
    ]
    if profile["uses"]:
        lines.append("- Words he uses: " + ", ".join(profile["uses"]) + ".")
    if profile["avoids"]:
        lines.append("- Never: " + ", ".join(f'"{w}"' for w in profile["avoids"]) + ".")
    lines.append("Your own reply to him keeps your own voice.")
    return "\n".join(lines)


def cli_main(args: list[str], home: Path | None = None) -> int:
    """`estate style` prints the block a draft gets; `estate style rebuild`
    counts the owner's messages again and saves the profile."""
    if home is None:
        from estate.config import load_settings  # noqa: PLC0415

        home = load_settings().home
    if args[:1] == ["rebuild"]:
        from estate.db import connect  # noqa: PLC0415

        conn = connect(Path(home))
        try:
            profile = rebuild(conn, Path(home))
        finally:
            conn.close()
        if profile is None:
            print(f"Fewer than {MIN_MESSAGES} of your own messages to count; nothing saved.")
            return 1
        print(f"Counted {profile['messages']} of your messages; saved {path_for(home)}.")
        print(block(profile))
        return 0
    if args:
        print("usage: estate style [rebuild]", file=sys.stderr)
        return 2
    profile = load(Path(home))
    if profile is None:
        print("No style profile yet. Run: estate style rebuild")
        return 1
    print(f"{path_for(home)}, built {profile['built_at']}:")
    print(block(profile))
    return 0
