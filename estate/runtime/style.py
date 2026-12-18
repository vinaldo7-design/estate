"""House style for Alfred's replies: no em-dashes, and the shape each channel gets.

Vinay does not like em-dashes, and a rule in the prompt alone leaks, so every
reply also passes through `no_em_dashes` before any gateway sees it
(estate/app.py). Code is left alone: fenced blocks and `inline code` keep
whatever they hold, because changing a character inside code changes the code.

How a dash is rewritten, by where it sits:

  - at the start of a line, as a bullet:            "- "
  - before a capital letter, starting a new thought: ". "
  - anywhere else, between two parts of a sentence:  ", "
"""

from __future__ import annotations

import re

DASH = "\N{EM DASH}"   # the em-dash; en-dashes in ranges like 9-5 are left alone

RULE = "\nStyle: no em-dash. No good-night sign-offs; look facts up yourself."

# Decision 0032: a call turn is heard, not read. Added to the prompt only when
# the turn is spoken (Session.spoken); for_channel below stays the safety net.
SPOKEN = ("\nThis turn is a phone call: your reply is spoken aloud, not read. Speak as "
          "Alfred the butler would on the telephone: a formal, warm British manner, dry "
          "and understated wit, quiet concern for the person's wellbeing, and \"sir\" "
          "where it falls naturally. Economy of words: two to four short sentences, the "
          "answer first, then stop. No lists, headings, bold, tables, symbols, links or "
          "emojis. Say numbers the way a person says them aloud, rounded where exact "
          "figures do not matter (thirty degrees, not 30.5°C). Summarise; never recite "
          "tool output. If there is more worth knowing, offer it in one short question "
          "at the end instead of saying it. If you are about to do work, say in one "
          "sentence what you will do, then do it. Never quote films or books; the "
          "manner is the point, not the lines.")

# Decision 0069: on a call the phone asks for a waiting write's yes itself,
# once. Added after SPOKEN, so the reply never makes a second ask.
CALL_ASKS = ("\nNever say that something is waiting for approval: the call asks him "
             "for that yes itself, once. Decision 0208: when you draft a message for him "
             "to approve, say who it is to and what it covers in one sentence; never read "
             "it out and never ask whether to send it.")

# Fenced blocks first, then inline code, so a backtick inside a fence is not
# read as the start of inline code.
_CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.DOTALL)
_BULLET = re.compile(rf"(?m)^(\s*){DASH}\s*")
_BEFORE_CAPITAL = re.compile(rf"\s*{DASH}\s*(?=[A-Z])")
_ANY = re.compile(rf"\s*{DASH}+\s*")


def _prose(text: str) -> str:
    text = _BULLET.sub(r"\1- ", text)
    text = _BEFORE_CAPITAL.sub(". ", text)
    text = _ANY.sub(", ", text)
    return text.replace(",,", ",").replace(", .", ".").replace(". .", ".")


def no_em_dashes(text: str) -> str:
    """`text` with every em-dash outside code rewritten."""
    if not text or DASH not in text:
        return text
    out, last = [], 0
    for match in _CODE.finditer(text):
        out.append(_prose(text[last:match.start()]))
        out.append(match.group(0))
        last = match.end()
    out.append(_prose(text[last:]))
    return "".join(out)


# ---- decision 0019, changed by 0237: channel shaping ------------------------------
# A spoken reply (voice, or a call on the phone) is heard: plain text, cut at a
# sentence. A typed phone reply is read: plain text, never cut, because a cut
# made here is one the model never sees, so no rule he saves could stop it
# (the owner's correction, 2026-12-13). History and the dashboard keep the Markdown.
SHORT = {"voice": 600}
PLAIN = frozenset({"phone"})   # plain text, whole
SHORTENED = "(Shortened here. The full reply is in the dashboard chat.)"
_TABLE_RULE = re.compile(r"(?m)^\s*\|?\s*:?-{3,}.*(?:\n|$)")
_TABLE_ROW = re.compile(r"(?m)^\s*\|(.*?)\|?\s*$")


def plain(text: str) -> str:
    """`text` without Markdown: no headings, emphasis, code marks, link
    targets, bullets or table rules; a table row reads as "a, b"."""
    text = re.sub(r"```[^\n]*\n?", "", text)
    text = _TABLE_RULE.sub("", text)
    text = _TABLE_ROW.sub(lambda m: ", ".join(c.strip() for c in m.group(1).split("|") if c.strip()),
                          text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def for_channel(text: str, channel: str, spoken: bool = False) -> str:
    """The reply as `channel` should get it: cut short only when it is heard
    (`channel` in SHORT, or `spoken`), plain and whole on the phone, and
    unchanged anywhere else."""
    limit = SHORT["voice"] if spoken else SHORT.get(channel)
    if not text or not (limit or channel in PLAIN):
        return text
    out = plain(text)
    if not limit or len(out) <= limit:
        return out
    room = limit - len(SHORTENED) - 1
    cut = out[:room]
    end = max(cut.rfind(". "), cut.rfind("\n"))
    if end > room // 2:
        cut = cut[:end + 1]
    return cut.rstrip() + " " + SHORTENED


def streamed(delta: str) -> str:
    """A streamed piece of a reply, rewritten without seeing its neighbours.
    The finished reply is rewritten whole, and that is what is stored and
    shown at the end; this only keeps a dash from flashing up meanwhile."""
    return delta.replace(f" {DASH} ", ", ").replace(DASH, ", ") if DASH in delta else delta
