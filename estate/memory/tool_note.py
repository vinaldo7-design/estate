"""The "[tools used: ...]" note an assistant turn carries in history.

After a turn that called tools, Session.add_exchange appends one line to the
assistant's record:

    Booked it.
    [tools used: create_event({'title': 'X'}) -> Created "X" on Mon 9:00 ...]

The note has one job: the next turn's model must see that it already acted,
or it re-runs the tool (the triple-booked-meeting bug). It used to carry each
tool's FULL output. That record is the history the model is sent on every
later turn of the conversation and the row chat_log keeps, so one
treg_catalog_search (tens of kilobytes of JSON) was re-sent to the model on
every turn after it, fed whole to consolidation, and drawn in the chat as a
block thousands of lines tall when the thread was reopened. The full output
already lives where it belongs: in the turn's trace and in the live tool row.

So the note is compact: the tool's name, its arguments cut short, and its
output cut to OUTPUT_MAX characters, which keeps a status line ("Created
...", "error: ...") and the start of any JSON. Rows written before this keep
their long notes; clip() caps those wherever old history is read back, and
the chat strips the note before drawing a reply (stripToolNote in render.js).
"""

from __future__ import annotations

import re

PREFIX = "[tools used: "
ARGS_MAX = 120
OUTPUT_MAX = 300
# A whole note read back from an old row (one or several calls) is held to this.
NOTE_MAX = 600

_SPACE = re.compile(r"\s+")
# Decision 0018: a spotlighted result's begin line is ~120 characters; in a
# 300-character note it becomes a short tag, and the end line goes.
_DATA_BEGIN = re.compile(r"<<<BEGIN DATA from ([^.>]*)\.[^>]*>>>")
_DATA_END = re.compile(r"\s*<<<END DATA from [^>]*>>>")


def _untag(text: str) -> str:
    return _DATA_END.sub("", _DATA_BEGIN.sub(r"[data from \1]", text))


def _short(text: object, limit: int) -> str:
    """One line, at most `limit` characters, saying how much was cut."""
    flat = _SPACE.sub(" ", str(text)).strip()
    if len(flat) <= limit:
        return flat
    return f"{flat[:limit]}... [{len(flat) - limit} more chars]"


def note(tool_calls: list[dict]) -> str:
    """The compact note for one turn's tool calls, or "" when there were none."""
    if not tool_calls:
        return ""
    calls = "; ".join(
        f"{c['tool']}({_args(c.get('args'))}) -> {_short(_untag(str(c.get('output', ''))), OUTPUT_MAX)}"
        for c in tool_calls)
    return f"{PREFIX}{calls}]"


def _args(args: object) -> str:
    """A call's arguments for the note. Arguments holding something shaped
    like a key are never kept: the note is re-sent and stored (decision 0010)."""
    from estate.runtime import secrets_guard  # noqa: PLC0415 -- memory loads without the runtime

    if secrets_guard.found(args):
        return "{'arguments': 'held a key, not kept'}"
    return _short(args, ARGS_MAX)


# ---- clearing old outputs (decision 0010) -----------------------------------
# When history is assembled for a new turn, the notes of turns older than the
# last KEEP_TURNS keep each call's name and arguments (so the model still sees
# that it acted) and lose its output, which becomes one stub. N counts the
# output as the note kept it, plus what the note had already cut.

KEEP_TURNS = 3
CLEARED = "tool {tool} returned {n} characters, cleared"
# where one call starts in a note: its name, then its arguments as a dict
_HEAD = re.compile(r"(?:^|; )([A-Za-z_][\w.:\-]*)\((?=\{|None\))")
_MORE = re.compile(r"\.\.\. \[(\d+) more chars\]$")


def cleared(record: str) -> str:
    """The record with every call's output in its note replaced by a stub.
    A note that cannot be read as calls is left as it is."""
    i = (record or "").find(PREFIX)
    if i < 0:
        return record
    body = record[i + len(PREFIX):].rstrip().removesuffix("]")
    heads = list(_HEAD.finditer(body))
    if not heads:
        return record
    calls = []
    for n, head in enumerate(heads):
        end = heads[n + 1].start() if n + 1 < len(heads) else len(body)
        call = body[head.start():end].removeprefix("; ")
        tool, cut = head.group(1), call.find(") -> ")
        output = call[cut + len(") -> "):] if cut >= 0 else ""
        done = output.startswith(f"tool {tool} returned ") and output.endswith(" characters, cleared")
        if cut < 0 or done:
            calls.append(call)   # no output to clear, or already cleared
            continue
        more = _MORE.search(output)
        size = len(output) - len(more.group(0)) + int(more.group(1)) if more else len(output)
        calls.append(f"{call[:cut]}) -> {CLEARED.format(tool=tool, n=size)}")
    return record[:i] + PREFIX + "; ".join(calls) + "]"


def clear_old(history: list[dict], keep: int = KEEP_TURNS) -> list[dict]:
    """A copy of `history` with the tool outputs of every assistant turn but
    the last `keep` cleared. The list passed in is not changed."""
    turns = [n for n, m in enumerate(history) if m.get("role") == "assistant"]
    old = set(turns[:-keep] if keep > 0 else turns)
    return [{**m, "content": cleared(m["content"])}
            if n in old and isinstance(m.get("content"), str) else m
            for n, m in enumerate(history)]


def strip(record: str) -> str:
    """The reply alone: the record with its note removed (for display)."""
    i = (record or "").find(PREFIX)
    return (record or "").strip() if i < 0 else record[:i].strip()


def clip(record: str) -> str:
    """An old record with its note held to NOTE_MAX characters, so a row
    written before notes were compact is not re-sent to a model whole."""
    i = (record or "").find(PREFIX)
    if i < 0 or len(record) - i <= NOTE_MAX:
        return record
    return record[:i] + _short(record[i:], NOTE_MAX - 1) + "]"
