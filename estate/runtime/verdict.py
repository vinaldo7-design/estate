"""Gordon's verdict in words Mr Nair reads, built by code (decision 0272).

The gate decides once, after the second look, and keeps that one decision
with its numbered findings. This module turns those findings into what the
cards show: a short headline, up to three plain reasons and a pipeline
strip. It also reads Fox's answer to a fix brief, one line per finding id.
Nothing here calls a model.
"""

from __future__ import annotations

import re

from estate.runtime import style

PASS = "pass"
SENT_BACK = "block"      # the brief's three: pass, block, stuck
STUCK = "stuck"

MAX_ROUNDS = 3
OWNER_WORDS = 25
HEADLINE_WORDS = 8

# what build_notes.plain leaves of a test id or a code word ("::test_x", "do_it()")
_CODE = re.compile(r"::|`|\(\)|\w_\w")
_ANSWER = re.compile(r"^\s*[-*]?\s*(F\d+)\s+(fixed|disputed)\s*:\s*(.*)$", re.IGNORECASE | re.MULTILINE)


def _plain(text: str) -> list[str]:
    from estate.runtime import build_notes  # noqa: PLC0415 -- the house's one path filter

    said = build_notes._PATH.sub("", style.no_em_dashes(text or ""))
    return [w for w in said.split() if not _CODE.search(w)]


def owner(text: str, fallback: str) -> str:
    """At most 25 plain words: no path (build_notes' own filter), test id or
    code word. The fallback is filtered the same way, so it never brings a
    path back."""
    words = _plain(text)
    if len(words) < 3:
        words = _plain(fallback) or words
    said = " ".join(words[:OWNER_WORDS]).rstrip(" .,;:")
    return said + "." if said else ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def headline(kind: str, findings, rounds: int = 1) -> str:
    """The card's first line, at most 12 words."""
    if kind == PASS:
        if not findings:
            return "Ready for you: Gordon found nothing wrong"
        return f"Ready for you: {_plural(len(findings), 'thing')} to know"
    if kind == STUCK:
        return f"Stuck after {_plural(rounds, 'round')}: your call"
    first = next((f for f in findings if f.get("blocking")), None)
    said = (first or {}).get("for_owner", "") or "something to fix"
    words = re.sub(r"[^\w\s'-]", "", said).split()[:HEADLINE_WORDS]
    return "Sent back to Fox: " + " ".join(words)


def why(findings) -> list[str]:
    """Up to three plain reasons, blocking ones first."""
    ordered = sorted(findings, key=lambda f: not f.get("blocking"))
    return [f["for_owner"] for f in ordered if f.get("for_owner")][:3]


def pipeline(kind: str, round_: int, max_rounds: int = MAX_ROUNDS) -> list[dict]:
    """Fox built, Gordon checked, then where it sits now."""
    third = "Sent back" if kind == SENT_BACK else "Your call"
    return [
        {"label": "Fox built", "state": "done"},
        {"label": f"Gordon checked (round {min(max(round_, 1), max_rounds)} of {max_rounds})", "state": "done"},
        {"label": third, "state": "now"},
        {"label": "Live", "state": "todo"},
    ]


def parse_answers(text: str, ids) -> dict[str, tuple[str, str]]:
    """Fox's reply, by finding id: fixed, disputed or not addressed."""
    found: dict[str, tuple[str, str]] = {}
    for fid, status, said in _ANSWER.findall(text or ""):
        found.setdefault(fid.upper(), (status.lower(), said.strip()))
    return {i: found.get(i, ("not addressed", "")) for i in ids}
