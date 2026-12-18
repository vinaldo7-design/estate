"""`estate import claude <path>`: the owner's Claude history, into Alfred's memory (decision 0045).

    estate import claude ~/.claude/projects                 dry run: what it would import
    estate import claude ~/Downloads/claude-export.zip --apply

What <path> is decides the source:
  - Claude Code memory files, `<project>/memory/*.md` with frontmatter. Each
    file is one subject and one fact. A file of type `user` is about the owner
    and becomes an owner fact; any other file that names Alfred is about his
    own build and goes nowhere (it is listed as left out).
  - the claude.ai data export: the zip holding conversations.json, the JSON
    itself, or the folder it was unpacked into.
  - Claude Code session transcripts, `*.jsonl`. Subagent transcripts are
    skipped, and so are automated runs (decision 0050): a session whose user
    lines carry an `entrypoint` of sdk-py or sdk-cli, and anything in a
    temporary or scratch project folder. In a project thread's <wake> turn
    only the trust="principal" messages and the owner's citations are his.
A folder is walked for all three.

Each conversation becomes one episode on the channel `claude-import`. Only
the owner's own messages go to the summariser, so Claude's replies are never
read as facts about him; they are counted. A message, memory file or proposed
fact holding something shaped like a key (estate/runtime/secrets_guard.py)
is skipped.

A dry run by default: it counts what it would import, asks the summariser
about a few conversations for a sample of the facts it would propose, and
writes nothing. `--apply` writes episodes and facts to state.db, Alfred's own
store, and nowhere else. Each item written is recorded in the `imported`
table, so a second run adds nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import re
import sqlite3
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from estate.memory import consolidation
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore
from estate.runtime.secrets_guard import found as secret_in

log = logging.getLogger(__name__)

CHANNEL = "claude-import"      # the episodes' channel
SOURCE = "claude-import"       # the facts' source, and the `imported` rows' source
SAMPLE = 3                     # conversations the dry run asks the summariser about
MESSAGE_CHARS = 2000           # of one owner message, in the summariser's prompt
PROMPT_CHARS = 12000           # of one conversation, in the summariser's prompt
FACT_CHARS = 500
_ALFRED = re.compile(r"\balfred\b", re.IGNORECASE)
ZIP_MAX_BYTES = 1 << 30        # a conversations.json larger than 1 GB is not read
# The owner's turn in a transcript that is not his words: a slash command, its
# output, a hook's or system reminder, or the note Claude Code writes on an
# interrupt. Named tags only, so his own pasted HTML is still his.
_NOT_SAID = ("<command-", "<local-command-", "<system-reminder", "<bash-", "<user-prompt-submit-hook",
             "[Request interrupted")
# Transcript lines Claude Code writes in the owner's role: a compaction
# summary is Claude's words; the others are not shown to him as his turn.
_NOT_HIS = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")
# Decision 0050. A session started by code, not typed by the owner: Alfred's
# own plan-route calls (sdk-py) and scripted runs (sdk-cli).
AUTOMATED = ("sdk-py", "sdk-cli")
# A temporary or scratch place. Claude Code names a project folder after the
# session's cwd with "/" and "." as "-"; only such names (they start with "-")
# are matched, never the real folders above them.
_SCRATCH_FOLDER = re.compile(r"^-(private-)?(tmp|var-folders)(-|$)|^-.*scratch-workspaces")
_SCRATCH_CWD = re.compile(r"^/(private/)?(tmp|var/folders)(/|$)|/scratch-workspaces(/|$)")
# A project thread's turn: a <wake> holding messages from several senders and
# notes. Only a principal message, and the owner's own citations, are his.
_WAKE = re.compile(r"\s*(<system-reminder>.*?</system-reminder>\s*)*<wake\b", re.DOTALL)
_ASIDE = re.compile(r"<(note|system-reminder)\b[^>]*>.*?</\1>", re.DOTALL)
# Non-greedy, so a <message> quoted inside another sender's message ends that
# match and is never read as one of its own.
_MESSAGE = re.compile(r"<message\b([^>]*)>(.*?)</message>", re.DOTALL)
_PRINCIPAL = re.compile(r"(?<![\w-])trust=[\"']principal[\"']")
_HIS_CITED = re.compile(r"<cited\b[^>]*(?<![\w-])author=[\"']user[\"'][^>]*>(.*?)</cited>", re.DOTALL)
_CITED = re.compile(r"<cited\b[^>]*>.*?</cited>", re.DOTALL)

IMPORT_RULE = """
These are only the owner's own messages from earlier conversations with
Claude, imported into this assistant's memory. Claude's replies are left out
on purpose. Keep only facts about the owner, their people, plans and
preferences. Do NOT extract facts about the Alfred software, its code, its
tests or how it is built. Set "company_research" to false."""


@dataclass
class Conversation:
    key: str                   # "claude.ai:<uuid>" or "claude-code:<session id>"
    origin: str                # "claude.ai" or "Claude Code"
    title: str
    day: str                   # YYYY-MM-DD, "" when nothing says
    owner: list[str] = field(default_factory=list)   # the owner's own messages
    replies: int = 0           # Claude's replies: counted, never read


@dataclass
class Note:
    key: str
    path: str
    subject: str
    content: str
    owner: bool
    why: str = ""              # why a note that is not the owner's is left out


@dataclass
class Found:
    conversations: list[Conversation] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    secret_messages: int = 0
    secret_files: int = 0
    automated: int = 0         # files left out as automated runs (decision 0050)
    unreadable: list[str] = field(default_factory=list)


def _clip(text, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _day(stamp) -> str:
    text = str(stamp or "")
    return text[:10] if re.match(r"\d{4}-\d{2}-\d{2}", text) else ""


def _text(content) -> str:
    """A message's plain text: the string, or the text blocks of a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _said(found: Found, conv: Conversation, text: str) -> None:
    """One of the owner's messages, unless it holds something shaped like a key."""
    text = text.strip()
    if not text:
        return
    if secret_in(text):
        found.secret_messages += 1
        return
    conv.owner.append(text)


def _claude_ai(data, found: Found, where: str) -> None:
    if not isinstance(data, list):
        found.unreadable.append(f"{where}: not a list of conversations")
        return
    for item in data:
        if not isinstance(item, dict) or not item.get("uuid"):
            continue
        name = str(item.get("name") or "")
        conv = Conversation(key=f"claude.ai:{item['uuid']}", origin="claude.ai",
                            title="" if secret_in(name) else _clip(name, 80),
                            day=_day(item.get("created_at")))
        for msg in item.get("chat_messages") or []:
            if not isinstance(msg, dict):
                continue
            text = str(msg.get("text") or "") or _text(msg.get("content"))
            if msg.get("sender") == "human":
                _said(found, conv, text)
            elif msg.get("sender") == "assistant" and text.strip():
                conv.replies += 1
            conv.day = conv.day or _day(msg.get("created_at"))
        found.conversations.append(conv)


def _zip(path: Path, found: Found) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            members = [m for m in archive.infolist() if m.filename.rsplit("/", 1)[-1] == "conversations.json"]
            if not members:
                found.unreadable.append(f"{path}: no conversations.json inside")
                return
            if members[0].file_size > ZIP_MAX_BYTES:
                found.unreadable.append(f"{path}: conversations.json is larger than 1 GB")
                return
            data = json.loads(archive.read(members[0]).decode("utf-8"))
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        found.unreadable.append(f"{path}: {exc}")
        return
    _claude_ai(data, found, str(path))


def _export_json(path: Path, found: Found) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        found.unreadable.append(f"{path}: {exc}")
        return
    _claude_ai(data, found, str(path))


def _principal(text: str) -> list[str]:
    """The owner's words in a project thread's <wake> turn (decision 0050):
    each trust="principal" message without its notes, reminders and
    citations, then every citation he authored outside a note or reminder."""
    text = _ASIDE.sub("", text)
    said = [_CITED.sub("", body) for attrs, body in _MESSAGE.findall(text) if _PRINCIPAL.search(attrs)]
    said += _HIS_CITED.findall(text)
    return [html.unescape(s).strip() for s in said if s.strip()]


def _transcript(path: Path, found: Found) -> None:
    """A Claude Code session file: its owner messages and a count of its
    replies. Meta lines, sidechains (subagents), compaction summaries, tool
    results and commands are not his words. The key is the file's own name
    (Claude Code names it by session id): a resumed session's file copies
    lines that carry the old session id, and must not take that one's key."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as exc:
        found.unreadable.append(f"{path}: {exc}")
        return
    conv, said, automated, cwd = None, [], False, None
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "user":
            automated = automated or entry.get("entrypoint") in AUTOMATED
            if cwd is None and entry.get("cwd"):
                # where the session started; a later cd does not make it scratch
                cwd = str(entry["cwd"])
                automated = automated or bool(_SCRATCH_CWD.search(cwd))
        if (entry.get("type") not in ("user", "assistant")
                or any(entry.get(flag) for flag in _NOT_HIS)
                or not isinstance(entry.get("message"), dict)):
            continue
        if conv is None:
            conv = Conversation(key=f"claude-code:{path.stem}", origin="Claude Code", title="", day="")
        conv.day = conv.day or _day(entry.get("timestamp"))
        text = _text(entry["message"].get("content")).strip()
        if entry["type"] == "user":
            if _WAKE.match(text):
                said += _principal(text)
            elif not text.startswith(_NOT_SAID):
                said.append(text)
        elif text:
            conv.replies += 1
    if automated:      # nothing from it is read, not even its secrets
        found.automated += 1
        return
    for text in said:
        _said(found, conv, text)
    if conv is not None:
        conv.title = _clip(conv.owner[0].splitlines()[0], 80) if conv.owner else ""
        found.conversations.append(conv)


def _frontmatter(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            meta = {}
            for row in lines[1:i]:
                key, sep, value = row.partition(":")
                if sep:
                    meta[key.strip().lower()] = value.strip().strip("\"'")
            return meta, "\n".join(lines[i + 1:])
    return {}, text


def _note(path: Path, found: Found) -> None:
    """One memory file, one subject, one fact (decision 0045)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        found.unreadable.append(f"{path}: {exc}")
        return
    if secret_in(text):
        found.secret_files += 1
        return
    meta, body = _frontmatter(text)
    paragraph = next((p for p in re.split(r"\n\s*\n", body)
                      if p.strip() and not p.lstrip().startswith("#")), "")
    content = _clip(meta.get("description") or paragraph, FACT_CHARS)
    if not content:
        return
    subject = _clip(meta.get("name") or path.stem.replace("_", " ").replace("-", " "), 80)
    owner = meta.get("type", "").lower() == "user" or not _ALFRED.search(text)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    found.notes.append(Note(
        key=f"memory:{path.parent.parent.name}/{path.name}:{digest}", path=str(path),
        subject=subject, content=content, owner=owner,
        why="" if owner else "about Alfred's own build, so not the owner's memory"))


def _one(path: Path, found: Found, walking: bool) -> None:
    name = path.name.lower()
    # a temporary or scratch project folder (decision 0050): what would be
    # read from it is counted, not read
    scratch = any(_SCRATCH_FOLDER.search(part) for part in path.parent.parts)
    if name.endswith(".zip"):
        _zip(path, found)
    elif name == "conversations.json":
        _export_json(path, found)
    elif name.endswith(".jsonl"):
        if "subagents" in path.parts:
            pass
        elif scratch:
            found.automated += 1
        else:
            _transcript(path, found)
    elif name.endswith(".md") and path.parent.name == "memory" and name != "memory.md":
        if scratch:
            found.automated += 1
        else:
            _note(path, found)
    elif not walking:
        found.unreadable.append(f"{path}: not a Claude export, transcript or memory file")


def read(path: Path) -> Found:
    """Everything importable under `path`. Only reads."""
    path = Path(path).expanduser()
    found = Found()
    if path.is_dir():
        for child in sorted(path.rglob("*")):
            if child.is_file() and not child.is_symlink():
                _one(child, found, walking=True)
    elif path.is_file():
        _one(path, found, walking=False)
    else:
        found.unreadable.append(f"{path}: nothing there")
    # an export read twice, or a session file copied, counts once: the copy
    # with the most of the owner's words is kept
    longest: dict[str, Conversation] = {}
    for conv in found.conversations:
        if conv.key not in longest or len(conv.owner) > len(longest[conv.key].owner):
            longest[conv.key] = conv
    found.conversations = list(longest.values())
    return found


def _done(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT key FROM imported WHERE source = ?", (SOURCE,))}


def pending(conn: sqlite3.Connection, found: Found) -> dict:
    """What a run would write, and what it would not and why."""
    done = _done(conn)
    return {
        "conversations": [c for c in found.conversations if c.owner and c.key not in done],
        "notes": [n for n in found.notes if n.owner and n.key not in done],
        "left_out": [n for n in found.notes if not n.owner],
        "already": (sum(c.key in done for c in found.conversations)
                    + sum(n.key in done for n in found.notes)),
        "empty": sum(1 for c in found.conversations if not c.owner and c.key not in done),
    }


def propose(client, model: str, conv: Conversation) -> tuple[str, list[dict]]:
    """The summariser's episode and the facts that pass the filters, read from
    the owner's messages only. Raises when the summariser fails or answers
    no JSON object."""
    said = "\n".join(f"user: {_clip(t, MESSAGE_CHARS)}" for t in conv.owner)[:PROMPT_CHARS]
    response = client.messages.create(
        model=model, max_tokens=4096,
        messages=[{"role": "user",
                   "content": consolidation.SUMMARIZER_PROMPT.format(log=said) + IMPORT_RULE}])
    text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
    if "{" not in text:
        raise ValueError("the summariser answered no JSON")
    distilled = json.loads(text[text.index("{"): text.rindex("}") + 1])
    if not isinstance(distilled, dict):
        raise TypeError("the summariser answered no JSON object")
    facts = []
    for f in distilled.get("facts") or []:
        if not isinstance(f, dict) or not f.get("subject") or not f.get("content"):
            continue
        fact = {"subject": _clip(f["subject"], 80), "content": _clip(f["content"], FACT_CHARS)}
        if (consolidation.is_ops_state(fact) or consolidation.is_memory_state(fact)
                or _ALFRED.search(fact["subject"]) or secret_in(f"{fact['subject']} {fact['content']}")):
            continue
        facts.append(fact)
    episode = "\n".join(str(distilled.get("episode") or "").strip().splitlines()[:2])
    return ("" if secret_in(episode) else episode), facts


def episode_text(conv: Conversation, summary: str = "") -> str:
    """At most three lines: where it came from, then the summary or his first words."""
    head = f"Claude conversation ({conv.origin}): {conv.title or _clip(conv.owner[0], 80)}"
    return "\n".join([head, *(summary or _clip(conv.owner[0], 200)).splitlines()[:2]])


def _counts(todo: dict, found: Found) -> dict:
    convs = todo["conversations"]
    return {
        "conversations": len(convs),
        "by_origin": {o: sum(c.origin == o for c in convs) for o in ("claude.ai", "Claude Code")},
        "owner_messages": sum(len(c.owner) for c in convs),
        "replies": sum(c.replies for c in convs),
        "already": todo["already"], "empty": todo["empty"],
        "secret_messages": found.secret_messages, "secret_files": found.secret_files,
        "automated": found.automated,
        "left_out": [{"path": n.path, "why": n.why} for n in todo["left_out"]],
        "unreadable": list(found.unreadable),
    }


def dry_run(conn: sqlite3.Connection, found: Found, client=None, model: str = "",
            sample: int = SAMPLE) -> dict:
    """What --apply would do. Writes nothing; asks the summariser about the
    first `sample` conversations when there is a client."""
    todo = pending(conn, found)
    facts = SqliteFactStore(conn)
    notes = [{"subject": n.subject, "content": n.content,
              "write": facts.decide(n.subject, n.content)["decision"]} for n in todo["notes"]]
    proposed, failed, asked = [], [], 0
    for conv in todo["conversations"][: max(sample, 0)] if client is not None else []:
        asked += 1
        try:
            _, got = propose(client, model, conv)
        except Exception as exc:
            log.warning("the summariser failed on %s (%s: %s)", conv.key, type(exc).__name__, exc)
            failed.append(conv.title)
            continue
        proposed += [{**f, "from": conv.title,
                      "write": facts.decide(f["subject"], f["content"])["decision"]} for f in got]
    return {**_counts(todo, found), "notes": notes, "sample": proposed, "sampled": asked,
            "failed": failed, "summariser_calls": len(todo["conversations"])}


def _mark(conn: sqlite3.Connection, key: str, commit: bool = True) -> None:
    conn.execute("INSERT OR IGNORE INTO imported (source, key) VALUES (?,?)", (SOURCE, key))
    if commit:
        conn.commit()


def apply(conn: sqlite3.Connection, found: Found, client, model: str) -> dict:
    """Write what the dry run listed: the owner's memory-file facts, and one
    episode with its facts per conversation. A conversation the summariser
    fails on is left unrecorded, so the next run tries it again."""
    todo = pending(conn, found)
    facts, episodes = SqliteFactStore(conn), SqliteEpisodeStore(conn)
    added, written_episodes, failed = 0, 0, []
    try:
        for note in todo["notes"]:
            # the mark is uncommitted until the fact's own commit takes both
            _mark(conn, note.key, commit=False)
            added += facts.write(note.subject, note.content, source=SOURCE)["decision"] != "skip"
        for conv in todo["conversations"]:
            try:
                summary, got = propose(client, model, conv)
            except Exception as exc:
                log.warning("the summariser failed on %s (%s: %s); the next run tries it again",
                            conv.key, type(exc).__name__, exc)
                failed.append(conv.title)
                continue
            # one commit holds the mark and the episode: a crash leaves both or neither
            _mark(conn, conv.key, commit=False)
            episode_id = episodes.add(episode_text(conv, summary),
                                      happened_at=conv.day or date.today().isoformat(), channel=CHANNEL)
            conn.execute("UPDATE imported SET episode_id = ? WHERE source = ? AND key = ?",
                         (episode_id, SOURCE, conv.key))
            ids = []
            for f in got:
                written = facts.write(f["subject"], f["content"], source=SOURCE, episode_ids=[episode_id])
                ids.append(written["id"])
                added += written["decision"] != "skip"
            episodes.set_facts(episode_id, ids)
            written_episodes += 1
    except BaseException:
        conn.rollback()     # an uncommitted mark must not ride on a later commit
        raise
    return {**_counts(todo, found), "episodes": written_episodes, "facts": added,
            "memory_facts": len(todo["notes"]), "failed": failed}


def _common(s: dict) -> list[str]:
    lines = [f"Already imported: {s['already']}. With no words from the owner: {s['empty']}.",
             f"Skipped as secrets: {s['secret_messages']} message(s), {s['secret_files']} memory file(s).",
             (f"Left out, automated runs: {s['automated']} file(s) (sessions started by code, "
              "and temporary or scratch project folders).")]
    for item in s["left_out"]:
        lines.append(f"  left out, {item['why']}: {item['path']}")
    lines += [f"Could not read: {u}" for u in s["unreadable"]]
    return lines


def render_dry_run(s: dict) -> str:
    lines = ["Dry run: nothing is written. Run again with --apply to import.",
             (f"Conversations: {s['conversations']} new ({s['by_origin']['claude.ai']} claude.ai, "
              f"{s['by_origin']['Claude Code']} Claude Code), {s['owner_messages']} message(s) from "
              f"the owner, {s['replies']} reply(ies) from Claude (counted, never read for facts)."),
             *_common(s),
             f"Memory files: {len(s['notes'])} owner fact(s).",
             *(f"  {n['write']}: [{n['subject']}] {n['content']}" for n in s["notes"]),
             f"--apply makes {s['summariser_calls']} summariser call(s), one per conversation.",
             f"Sample of the facts it would propose, from {s['sampled']} conversation(s):"]
    lines += [f"  {f['write']}: [{f['subject']}] {f['content']} (from \"{f['from']}\")" for f in s["sample"]]
    if s["sampled"] and not s["sample"]:
        lines.append("  The summariser proposed no facts.")
    if s["failed"]:
        lines.append(f"The summariser failed on {len(s['failed'])} sampled conversation(s).")
    return "\n".join(lines)


def render_applied(s: dict) -> str:
    lines = [(f"Imported {s['episodes']} conversation(s) as episodes on channel {CHANNEL}, and "
              f"added {s['facts']} fact(s) ({s['memory_facts']} memory file(s) read). "
              "Written to state.db only."),
             *_common(s)]
    if s["failed"]:
        lines.append(f"The summariser failed on {len(s['failed'])} conversation(s); "
                     "the next run tries them again.")
    return "\n".join(lines)


def _setup():
    """The connection to state.db, the model client and the small model."""
    from estate.config import load_settings
    from estate.db import connect
    from estate.loop.models import get_client

    settings = load_settings()
    return connect(settings.home), get_client(settings), settings.small_model


def cli_main(argv: list[str]) -> int:
    """`estate import claude <path> [--apply] [--sample N]`."""
    parser = argparse.ArgumentParser(
        prog="estate import",
        description="Bring history from another assistant into Alfred's memory. A dry run "
                    "unless --apply.")
    sources = parser.add_subparsers(dest="source", required=True)
    claude = sources.add_parser("claude", help="Claude Code memory files and transcripts, "
                                               "or the claude.ai export zip")
    claude.add_argument("path", help="a file, or a folder to walk (e.g. ~/.claude/projects)")
    claude.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    claude.add_argument("--sample", type=int, default=SAMPLE,
                        help="conversations the dry run asks the summariser about (0: none)")
    args = parser.parse_args(argv)
    path = Path(args.path).expanduser()
    if not path.exists():
        print(f"Nothing at {path}.")
        return 1
    found = read(path)
    conn, client, model = _setup()
    try:
        if args.apply:
            print(render_applied(apply(conn, found, client, model)))
        else:
            print(render_dry_run(dry_run(conn, found, client if args.sample > 0 else None,
                                         model, args.sample)))
    finally:
        conn.close()
    return 0
