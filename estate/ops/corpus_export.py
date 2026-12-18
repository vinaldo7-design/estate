"""`estate corpus export`: a cleaned copy of the training record.

The raw record in <home>/corpus (estate/ops/corpus.py) holds the owner's
messages and whatever the tools returned, and it never leaves this machine.
This module writes a second copy that is meant to be read by someone else:

  - an email address becomes <EMAIL_1>, a phone number <PHONE_1>, a name
    <NAME_1>; the same value gets the same number within one episode
  - /Users/<name> becomes /Users/<USER>, and a key-shaped string becomes ***
  - a tool result tagged `third_party` is replaced by "[left out: <source>]"
    unless its source is switched on with --include
  - `calls` and `sdk` are not copied: they hold each request whole, and a
    request repeats earlier tool results in places no tag reaches
  - the "[tools used: ...]" note is cut from earlier turns in the chat window

What it cannot do. A name is replaced only when Alfred knows it: the words
of `git config user.name`, the subjects in personal memory, a display name
written beside an email address, the capitalised words of a tool call's `to`
or `attendees`, and the lines of <home>/corpus/names.txt. A name Alfred has
never been told stays. A reply that quotes a left-out result still quotes it,
which is what --strict is for: it drops every episode that had a result left
out. Read a sample of an export before sharing it.

Nothing here opens a network connection, and the raw record is only read.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from estate.config import load_settings
from estate.memory import tool_note
from estate.ops import corpus
from estate.ops.observability import redact
from estate.runtime.selfmem import EMAIL, ISO_DATE, PHONE, PHONE_MIN_DIGITS, private_terms

EXPORT_FOLDER = "corpus-export"
NAMES_FILE = "names.txt"
# The episode's own keys that are copied as they are: none of them is text
# the owner, a model or a tool wrote.
META = ("v", "episode_id", "ts", "latency_ms", "source", "workshop", "route", "provider",
        "model", "tokens", "iterations", "stopped", "history_len")
# Tool arguments that name a person.
NAME_ARGS = ("to", "attendees")
# Words a placeholder is made of; never treated as a name.
RESERVED = frozenset({"name", "email", "phone", "user"})
MIN_LEARNED = 2          # letters in a name read from a display name or an argument

HOME_DIR = re.compile(r"(/Users/|/home/|[A-Za-z]:\\Users\\)[^\s/\\\"']+")
# `Jane Doe <jane@example.com>`, with or without quotes round the name.
# A full stop ends the run of words, so "Asked. Tunde Bello <tb@...>" names two
# words and not three.
DISPLAY_NAME = re.compile(
    r"\"?([A-Z][\w'-]*(?:[ \t]+[A-Z][\w'-]*){0,3})\"?[ \t]*<\s*" + EMAIL.pattern + r"\s*>")
CAPITALISED = re.compile(r"\b[A-Z][\w'-]*")


def left_out(source: str) -> str:
    """What stands in an export where a tool result was."""
    return f"[left out: {source}]"


def known_names(home: Path, owner: Iterable[str] | None = None) -> frozenset[str]:
    """The names an export replaces in every episode, lower case: the owner's
    (`owner`, or git's user.name), each subject in personal memory, and each
    line of <home>/corpus/names.txt."""
    names = set(private_terms(home, owner).names)
    try:
        lines = (Path(home) / corpus.FOLDER / NAMES_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    names |= {line.strip().lower() for line in lines if line.strip() and not line.startswith("#")}
    return frozenset(n for n in names if n not in RESERVED)


class Cleaner:
    """Replaces what identifies a person in one episode's text. One Cleaner
    serves one episode, so <NAME_1> is the same person all the way through
    it and tells nobody who <NAME_1> is in the next."""

    def __init__(self, names: Iterable[str] = ()) -> None:
        self.names = {n.lower() for n in names if n and n.lower() not in RESERVED}
        self._numbers: dict[str, dict[str, int]] = {"EMAIL": {}, "PHONE": {}, "NAME": {}}
        self._pattern: re.Pattern | None = None

    # ---- names this episode itself gives away -------------------------------

    def _add(self, name: str) -> None:
        name = name.strip().lower()
        if len(name) >= MIN_LEARNED and name not in RESERVED:
            self.names.add(name)
            self._pattern = None

    def learn(self, value, key: str = "") -> None:
        """Walk an episode for names it spells out: a display name beside an
        email address anywhere, and the capitalised words of a `to` or
        `attendees` argument."""
        if isinstance(value, dict):
            for k, v in value.items():
                self.learn(v, str(k))
        elif isinstance(value, list):
            for v in value:
                self.learn(v, key)
        elif isinstance(value, str):
            for match in DISPLAY_NAME.finditer(value):
                for word in match.group(1).split():
                    self._add(word)
            if key in NAME_ARGS:
                for word in CAPITALISED.findall(EMAIL.sub(" ", value)):
                    self._add(word)

    # ---- replacing -----------------------------------------------------------

    def _token(self, kind: str, value: str) -> str:
        seen = self._numbers[kind]
        return f"<{kind}_{seen.setdefault(value.lower(), len(seen) + 1)}>"

    def _phones(self, text: str) -> str:
        dates = [m.span() for m in ISO_DATE.finditer(text)]

        def swap(match: re.Match) -> str:
            found = match.group()
            if sum(c.isdigit() for c in found) < PHONE_MIN_DIGITS:
                return found
            if any(start < match.end() and match.start() < end for start, end in dates):
                return found      # a date or a timestamp, not a phone number
            return self._token("PHONE", re.sub(r"\D", "", found))
        return PHONE.sub(swap, text)

    def _names(self, text: str) -> str:
        if not self.names:
            return text
        if self._pattern is None:
            words = "|".join(re.escape(n) for n in sorted(self.names, key=len, reverse=True))
            self._pattern = re.compile(rf"(?<![\w<])(?:{words})(?![\w>])", re.IGNORECASE)
        return self._pattern.sub(lambda m: self._token("NAME", m.group()), text)

    def text(self, text: str) -> str:
        text = redact(text)                                   # key-shaped strings
        text = EMAIL.sub(lambda m: self._token("EMAIL", m.group()), text)
        text = HOME_DIR.sub(lambda m: m.group(1) + "<USER>", text)
        return self._names(self._phones(text))

    def clean(self, value):
        """A cleaned copy of a string, a list or a dict. Keys are kept."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.clean(v) for v in value]
        if isinstance(value, dict):
            return {k: self.clean(v) for k, v in redact(value).items()}
        return value


def _arguments(cleaner: Cleaner, raw) -> str:
    """A tool call's JSON arguments, cleaned and still JSON."""
    try:
        return json.dumps(cleaner.clean(json.loads(raw)), ensure_ascii=False)
    except (TypeError, ValueError):
        return cleaner.text(str(raw))


def clean_episode(episode: dict, names: Iterable[str] = (),
                  include: Iterable[str] = ()) -> dict:
    """One episode as an export holds it. `include` names the sources whose
    third-party results are kept. `left_out` on the result counts, per
    source, what was not."""
    include = set(include)
    cleaner = Cleaner(names)
    cleaner.learn({k: episode.get(k) for k in ("user", "reply", "messages", "tool_calls", "labels")})
    for message in episode.get("messages") or []:
        for call in message.get("tool_calls") or []:
            try:
                cleaner.learn(json.loads((call.get("function") or {}).get("arguments") or "{}"))
            except (TypeError, ValueError):
                pass
    counts: dict[str, int] = {}
    gone: dict[str, str] = {}             # call id -> the source that was left out

    def leave_out(source: str) -> str:
        counts[source] = counts.get(source, 0) + 1
        return left_out(source)

    # First decide, for every tool call, whether its result stays. Then clean
    # in reading order (the owner's message, the conversation, the tool calls,
    # the reply), so the placeholders are numbered as a reader meets them.
    decided = []
    for call in episode.get("tool_calls") or []:
        tagged = corpus.tag(call.get("tool") or "")
        source = call.get("source") or tagged["source"]
        # a result stays in only when the episode recorded it as the owner's
        # or Alfred's own words and today's closed list still agrees
        third = call.get("third_party") is not False or tagged["third_party"]
        # a fact written from someone else's mail stays only when the mail
        # does (decision 0003): `--include mail`, not `--include memory`
        whose = call.get("from") or source
        keep = not third or whose in include
        if not keep:
            leave_out(whose)
            if call.get("call_id"):
                gone[call["call_id"]] = whose
        decided.append((call, source, third, keep))
    user = cleaner.clean(episode.get("user"))

    raw = episode.get("messages") or []
    first = 1 if raw and raw[0].get("role") == "system" else 0
    history = range(first, first + int(episode.get("history_len") or 0))
    messages = []
    for i, message in enumerate(raw):
        out = dict(message)
        content = message.get("content")
        if message.get("role") == "tool" and message.get("tool_call_id") in gone:
            content = left_out(gone[message["tool_call_id"]])
        elif isinstance(content, str):
            if message.get("role") == "system":
                content = _cut_context(content, episode.get("context") or {}, include, leave_out)
            elif i in history and message.get("role") == "assistant":
                content = tool_note.strip(content)     # quotes a result no tag covers
            content = cleaner.text(content)
        out["content"] = content
        if message.get("tool_calls"):
            out["tool_calls"] = [
                {**call, "function": {**(call.get("function") or {}),
                                      "arguments": _arguments(
                                          cleaner, (call.get("function") or {}).get("arguments"))}}
                for call in message["tool_calls"]]
        messages.append(out)

    tool_calls = []
    for call, source, third, keep in decided:
        args = cleaner.clean(call.get("args"))
        tool_calls.append({"call_id": call.get("call_id") or "", "tool": call.get("tool") or "",
                           "args": args,
                           "output": (cleaner.clean(call.get("output")) if keep
                                      else left_out(call.get("from") or source)),
                           "duration_ms": call.get("duration_ms"),
                           "source": source, "third_party": third,
                           **({"from": call["from"]} if call.get("from") else {}),
                           **({"read_first": True} if call.get("read_first") else {})})

    return {**{k: episode.get(k) for k in META},
            "user": user,
            "reply": cleaner.clean(episode.get("reply")),
            "error": cleaner.clean(episode.get("error")),
            "messages": messages,
            "tools": cleaner.clean(episode.get("tools") or []),
            "tool_calls": tool_calls,
            "labels": cleaner.clean(episode.get("labels") or []),
            "left_out": counts}


def _cut_context(system: str, context: dict, include: set, leave_out) -> str:
    """The system prompt without the text a left-out source put in it. When
    that text cannot be found where it should be, the whole prompt goes.
    A key `memory:<origin>:<n>` is a remembered fact written from someone
    else's mail (decision 0003), and stays when `include` names the origin."""
    for key, text in context.items():
        source = key.split(":")[1] if key.startswith("memory:") else key
        if not text or source in include:
            continue
        if text not in system:
            return leave_out(source)
        system = system.replace(text, "\n" + leave_out(source) + "\n")
    return system


class ExportError(Exception):
    """An export that cannot run; the message says why."""


def export(home: Path, out: Path | None = None, *, include: Iterable[str] = (),
           month: str | None = None, strict: bool = False, bare: bool = False,
           owner: Iterable[str] | None = None) -> dict:
    """Write the cleaned copy, one file per month, and say what was done.
    The raw record is read and never changed. An existing file is never
    overwritten."""
    home = Path(home)
    raw = (home / corpus.FOLDER).resolve()
    out = Path(out).expanduser() if out else (
        home / EXPORT_FOLDER / datetime.now().strftime("%Y%m%d-%H%M%S"))
    target = out.resolve()
    if target == raw or target.is_relative_to(raw):
        raise ExportError(f"An export cannot be written inside the raw record at {raw}.")
    names = known_names(home, owner)
    summary = {"out": str(out), "files": [], "episodes": 0, "dropped": 0, "left_out": {},
               "names_known": len(names), "include": sorted(set(include))}
    for path in corpus.months(home):
        if month is not None and path.stem != month:
            continue
        lines = []
        for episode in corpus.episodes(home, path.stem):
            cleaned = clean_episode(episode, names, include)
            for source, n in cleaned["left_out"].items():
                summary["left_out"][source] = summary["left_out"].get(source, 0) + n
            if strict and cleaned["left_out"]:
                summary["dropped"] += 1
                continue
            if bare:
                cleaned = {"messages": cleaned["messages"], "tools": cleaned["tools"]}
            lines.append(json.dumps(cleaned, ensure_ascii=False, default=str))
        if not lines:
            continue
        file = out / path.name
        if file.exists():
            raise ExportError(f"{file} already exists. Choose another --out; an export "
                              "never overwrites a file.")
        out.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        summary["files"].append(str(file))
        summary["episodes"] += len(lines)
    return summary


def report(summary: dict) -> str:
    """What the command prints once an export is written."""
    if not summary["files"]:
        return "No episodes to export: the training record is empty for that month."
    lines = [f"Wrote {summary['episodes']} episode(s) to {summary['out']}."]
    for source, n in sorted(summary["left_out"].items()):
        lines.append(f"  left out: {n} result(s) from {source} (keep them with --include {source})")
    if summary["dropped"]:
        lines.append(f"  dropped: {summary['dropped']} episode(s) that had a result left out (--strict)")
    lines.append(f"  names known to Alfred: {summary['names_known']}. A name he has never been "
                 "told is not replaced, so read a sample before you share this.")
    return "\n".join(lines)


def cli_main(argv: list[str]) -> int:
    """`estate corpus export [--out DIR] [--include SOURCES] [--month YYYY-MM]
    [--strict] [--bare]`."""
    parser = argparse.ArgumentParser(
        prog="estate corpus",
        description="The training record in ~/.estate/corpus. The raw record never leaves "
                    "this machine; `export` writes a cleaned copy.")
    commands = parser.add_subparsers(dest="command", required=True)
    exp = commands.add_parser("export", help="write a cleaned copy of the record")
    exp.add_argument("--out", help="folder to write to (default: ~/.estate/corpus-export/<time>)")
    exp.add_argument("--include", default="",
                     help="sources whose results are kept, comma-separated, e.g. web,calendar")
    exp.add_argument("--month", help="export one month only, as YYYY-MM")
    exp.add_argument("--strict", action="store_true",
                     help="drop every episode that had a result left out")
    exp.add_argument("--bare", action="store_true",
                     help="write only `messages` and `tools` on each line")
    args = parser.parse_args(argv)
    include = [s.strip() for s in args.include.split(",") if s.strip()]
    try:
        summary = export(load_settings().home, args.out, include=include, month=args.month,
                         strict=args.strict, bare=args.bare)
    except ExportError as exc:
        print(str(exc))
        return 1
    print(report(summary))
    return 0
