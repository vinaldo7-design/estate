"""Tools that let the agent manage its OWN memory — so it feels like a personal
assistant that learns, not a black box. Three tools:

  manage_memory  — search / update / delete facts and episodes (the CRUD)
  search_memory: a read over facts and episodes, with time words (decision 0019)
  update_soul    — append a durable behaviour rule to SOUL.md (its persona)
  create_skill   — write a new SKILL.md, so the agent builds its own procedures

Everything writes to the same local files the dashboard shows; nothing leaves
the machine. update_soul is append-only (the agent can't delete its own honesty
rules); a human does full rewrites in the dashboard.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path

from estate.memory import bundled_skill_dirs, retrieval_gate
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.procedural.loader import WHEN_LINE, _parse_text, lint, when_line
from estate.tools import paging
from estate.tools.registry import Tool

SOUL_MAX = 8000
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_SEARCH_FIRST = "Search first (action search) for the right id, then call it again."


def make_manage_memory_tool(memory) -> Tool:
    facts = memory.facts
    episodes = memory.episodes

    def manage_memory(action: str, kind: str = "fact", id: int = 0,
                      query: str = "", content: str = "", subject: str = "",
                      limit: int = 8, offset: int = 0) -> str:
        action = (action or "").lower()
        if action == "search":
            # Decision 0015: a search pages, and says when there is more.
            offset, limit = paging.window(offset, limit, 8, 50)
            if kind == "episode":
                rows = episodes.list(200)
                if query:
                    rows = [r for r in rows if query.lower() in r["summary"].lower()]
                lines = [f"#{r['id']} ({r['happened_at']}) {r['summary']}"
                         for r in rows[offset:offset + limit]]
                return paging.page(lines, offset, total=len(rows)) if lines else "no episodes"
            # No hasattr guard. It used to read
            #   facts.search_with_ids(...) if hasattr(...) else []
            # which looked defensive and was the opposite: on a backend missing
            # the method, the agent got [] and told the user "no matching
            # facts" while the facts sat in the database. The store now has to
            # prove this method (test_fact_store_conformance.py), so a real
            # absence should be a loud AttributeError, not a confident wrong
            # answer.
            rows = facts.search_with_ids(query, offset + limit + 1)
            lines = [f"#{r['id']} [{r['subject']}] {r['content']}" for r in rows[offset:offset + limit]]
            if not lines:
                return "no matching facts"
            return paging.page(lines, offset, more=len(rows) > offset + limit)
        if action == "update":
            if kind != "fact":
                return ("Only facts can be updated; episodes are history. Tell the user, or "
                        "call it again with kind fact.")
            # Decision 0087: an update replaces. The new text is a new fact
            # with a new id, and fact #id is closed and kept as history.
            ok = facts.update(int(id), content, subject or None)
            return (f"Updated fact #{id}: the new text replaces it, and the old text is kept as "
                    "history. Search again before changing it further; its id has changed."
                    if ok else f"No fact with id {id}. {_SEARCH_FIRST}")
        if action == "delete":
            if kind == "episode":
                # sqlite ids are ints; notion page ids are UUID strings — coerce by shape.
                rid = int(id) if str(id).isdigit() else str(id)
                return (f"Deleted episode #{id}." if episodes.delete(rid)
                        else f"No episode with id {id}. {_SEARCH_FIRST}")
            return f"Deleted fact #{id}." if facts.delete(int(id)) else f"No fact with id {id}. {_SEARCH_FIRST}"
        return "action must be search, update or delete. Call it again with one of them."

    return Tool(
        name="manage_memory",
        description=(
            "Search, correct, or delete the user's long-term memory (facts and episodes). "
            "ALWAYS search first to get the id, then update or delete that id. "
            "Use when the user says something you remember is wrong or should be forgotten."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "update", "delete"]},
                "kind": {"type": "string", "enum": ["fact", "episode"], "description": "default fact"},
                "id": {"type": ["integer", "string"],
                       "description": "row id (from a prior search); a number for sqlite, a page id string when the notion backend is active"},
                "query": {"type": "string", "description": "keywords for search"},
                "content": {"type": "string", "description": "new text for update"},
                "subject": {"type": "string", "description": "optional new subject for a fact update"},
                "limit": {"type": "integer", "description": "search: how many (default 8)"},
                "offset": {"type": "integer", "description": "search: skip this many, to page on"},
            },
            "required": ["action"],
        },
        fn=manage_memory,
    )


def make_search_memory_tool(memory) -> Tool:
    """Decision 0019: a read over facts and episodes, for when the retrieval
    gate skipped and the model finds it needs memory after all. Time words in
    `when` (or the query) keep the episodes to those dates, as the gate does."""
    def search_memory(query: str, when: str = "") -> str:
        window = retrieval_gate.date_window(when or query)
        facts = memory.facts.search(query, memory.settings.retrieval_top_k)
        if window and isinstance(memory.episodes, SqliteEpisodeStore):
            episodes = memory.episodes.search(query, 5, since=window[0], until=window[1])
        else:
            episodes = memory.episodes.search(query, 5)
        lines = [f"fact: {f}" for f in facts] + [f"episode: {e}" for e in episodes]
        head = [f"[episodes from {window[0]} to {window[1]}]"] if window else []
        if not lines:
            # decision 0027: Alfred's own work is in his build record, not here
            return ("Nothing in memory matches. Say so to the owner; do not guess. If the question "
                    "is about what you built or worked on, call own_work instead.")
        return "\n".join(head + lines)

    return Tool(
        name="search_memory",
        description=(
            "Search the owner's long-term memory: facts and dated episodes. Use it when the "
            "answer may be in memory and no memory about it is in your prompt. Read-only."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "keywords: names, places, topics"},
                "when": {"type": "string",
                         "description": "optional time words, e.g. yesterday, last week, in November"},
            },
            "required": ["query"],
        },
        fn=search_memory,
    )


def make_update_soul_tool(settings) -> Tool:
    from estate.runtime.session import load_soul

    def update_soul(rule: str) -> str:
        rule = rule.strip().lstrip("-").strip()
        if not rule:
            return "Nothing to add: the rule was empty. Call it again with the rule as one sentence."
        path = settings.home / "SOUL.md"
        text = load_soul(settings)  # ensures the file exists
        if len(text) > SOUL_MAX:
            return ("SOUL.md is at its size limit, so the rule was not added. Tell the owner to "
                    "trim it on the dashboard, and do not call it again this turn.")
        if "## Learned rules" not in text:
            text = text.rstrip() + "\n\n## Learned rules\n"
        text = text.rstrip() + f"\n- {rule}\n"
        path.write_text(text, encoding="utf-8")
        return f"Noted, I'll remember to: {rule}"

    return Tool(
        name="update_soul",
        description=(
            "Save a durable rule about how you should behave for this user (their "
            "preferences and standing instructions). Appends to your persona; takes "
            "effect next turn. Use when the user tells you how they want you to act."
        ),
        input_schema={
            "type": "object",
            "properties": {"rule": {"type": "string", "description": "one behaviour rule, imperative"}},
            "required": ["rule"],
        },
        fn=update_soul,
    )


# Decision 0021: a skill changes by named bullets, never by a whole new body
# (ACE's itemised edits). A bullet is a "- ", "* " or "1. " line, with the
# more-indented lines under it; an edit names one by the start of its text.
_BULLET = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).lower()


def _bullets(lines: list[str]) -> list[tuple[int, int, str, str]]:
    """(first line, end line exclusive, indent, text) for each bullet. A
    bullet's extent holds every more-indented line under it, sub-bullets
    included. Bullets in the frontmatter or a fenced code block are not
    bullets."""
    out, fenced, start = [], False, 0
    if lines and lines[0].strip() == "---":
        start = next((i + 1 for i in range(1, len(lines)) if lines[i].strip() == "---"), 0)
    for i in range(start, len(lines)):
        line = lines[i]
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        m = None if fenced else _BULLET.match(line)
        if not m:
            continue
        end = i + 1
        while (end < len(lines) and lines[end].strip()
               and len(lines[end]) - len(lines[end].lstrip()) > len(m.group(1))):
            end += 1
        out.append((i, end, m.group(1), m.group(3)))
    return out


def apply_edits(text: str, edits: list) -> tuple[str, str]:
    """(new text, "") or (text, why it was refused). Each edit is
    {"bullet": start of an existing bullet, "text": its new text, or "" to
    delete it} or {"after": start of an existing bullet, "text": a new bullet}."""
    lines = text.splitlines()
    if not isinstance(edits, list) or not edits:
        return text, "Give edits: a list of {bullet, text} or {after, text}."
    for edit in edits:
        edit = edit if isinstance(edit, dict) else {}
        name = edit.get("bullet") if edit.get("bullet") is not None else edit.get("after")
        if not _norm(name):
            return text, "Each edit names a bullet: set 'bullet' (to change or delete) or 'after' (to add)."
        found = [b for b in _bullets(lines) if _norm(b[3]).startswith(_norm(name))]
        # the whole text of a bullet names it, even when a longer one starts with it
        found = [b for b in found if _norm(b[3]) == _norm(name)] or found
        if len(found) != 1:
            return text, (f"{len(found)} bullets start with {name!r}; name exactly one, "
                          "using more of its text.")
        start, end, indent, _ = found[0]
        new = " ".join(str(edit.get("text") or "").split())
        marker = _BULLET.match(lines[start]).group(2)
        if edit.get("bullet") is not None:
            lines[start:end] = [f"{indent}{marker} {new}"] if new else []
        elif new:
            # a numbered list stays numbered: the next number, the rest unchanged
            added = f"{int(marker[:-1]) + 1}." if marker[:-1].isdigit() else marker
            lines[end:end] = [f"{indent}{added} {new}"]
        else:
            return text, "An 'after' edit needs the new bullet's text."
    return "\n".join(lines) + "\n", ""


def _editable(home: Path, name: str) -> Path | None:
    path = Path(home) / "skills" / str(name or "") / "SKILL.md"
    return path if _SLUG.match(str(name or "")) and path.exists() else None


def skill_diff(home: Path, args: dict) -> str:
    """The unified diff an edit_skill call would make, for the approval
    queue; "" when it would not apply."""
    path = _editable(home, (args or {}).get("name"))
    if path is None:
        return ""
    old = path.read_text(encoding="utf-8")
    new, why = apply_edits(old, (args or {}).get("edits"))
    if why:
        return ""
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        f"{args['name']}/SKILL.md", f"{args['name']}/SKILL.md"))


def make_edit_skill_tool(settings, memory) -> Tool:
    def edit_skill(name: str, edits: list) -> str:
        path = _editable(settings.home, name)
        if path is None:
            if any((d / str(name) / "SKILL.md").exists() for d in bundled_skill_dirs()):
                return f"'{name}' is a built-in skill; it changes by pull request, not here."
            return f"No skill named '{name}' in your skills. Check the name, or use create_skill."
        old = path.read_text(encoding="utf-8")
        new, why = apply_edits(old, edits)
        if why:
            return f"Nothing changed. {why}"
        skill = _parse_text(new, path)
        if skill is None:
            return "Nothing changed: the edit would break the skill's frontmatter."
        if problems := lint(skill, description=False):
            return "Nothing changed: the edit fails the skill lint. " + " ".join(problems)
        diff = skill_diff(settings.home, {"name": name, "edits": edits})
        path.write_text(new, encoding="utf-8")
        memory.skills.refresh()
        return f"Edited skill '{name}':\n{diff}"

    return Tool(
        name="edit_skill",
        description=(
            "Change a skill you created by named bullets, never by rewriting it. Each edit is "
            "{bullet: the start of an existing bullet's text, text: its new text, or '' to delete it} "
            "or {after: the start of an existing bullet, text: a new bullet to add under it}. "
            "Only call this after the user agrees."),
        input_schema={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "the skill's slug"},
                "edits": {"type": "array", "items": {"type": "object", "properties": {
                    "bullet": {"type": "string"}, "after": {"type": "string"},
                    "text": {"type": "string"}}}},
            },
            "required": ["name", "edits"],
        },
        fn=edit_skill,
    )


def make_create_skill_tool(settings, memory) -> Tool:
    def create_skill(name: str, description: str, body: str) -> str:
        name = (name or "").strip().lower().replace(" ", "-")
        if not _SLUG.match(name):
            return ("Skill name must be a short slug like 'weekly-review' (lowercase, hyphens). "
                    "Call it again with one.")
        if not (description or "").strip():
            return "A skill needs a description saying when to use it. Call it again with one."
        dest = settings.home / "skills" / name / "SKILL.md"
        # never silently overwrite an existing skill (built-in or user)
        if dest.exists() or any((d / name / "SKILL.md").exists() for d in bundled_skill_dirs()):
            return (f"A skill named '{name}' already exists. Pick another name, or change "
                    "its bullets with edit_skill.")
        body = (body or "").strip()
        # Decision 0021: a skill says when to use it; the description is that line
        if not WHEN_LINE.search(body):
            body = f"{when_line(description)}\n\n{body}"
        text = f"---\nname: {name}\ndescription: {description.strip()}\n---\n\n{body}\n"
        skill = _parse_text(text, dest)
        if skill is None:
            return ("That skill did not validate: the description must say when to use it. "
                    "Call it again with a fuller description.")
        if problems := lint(skill, description=False):
            return "That skill did not pass the skill lint. " + " ".join(problems) + " Call it again."
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        memory.skills.refresh()  # live this session
        return f"Created skill '{name}'. It will trigger on: {description.strip()}"

    return Tool(
        name="create_skill",
        description=(
            "Write a new reusable skill (a SKILL.md the agent loads when relevant) so you "
            "can repeat a workflow the user taught you. Only call this after the user agrees. "
            "body = step-by-step instructions; description = when to use it (include trigger words)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "short slug, e.g. weekly-review"},
                "description": {"type": "string", "description": "one line: what it does and when to use it"},
                "body": {"type": "string", "description": "the step-by-step instructions (markdown)"},
            },
            "required": ["name", "description", "body"],
        },
        fn=create_skill,
    )
