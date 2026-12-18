"""Ephemeral Agent Run — assembles working memory for each turn.

The inner box on the whiteboard: everything here is rebuilt per run and thrown
away. What persists lives in estate/memory. Working memory =

    system prompt (SOUL.md)            ← who Alfred is
  + YOU.md                             ← who the owner is (decision 0068)
  + matched skills                     ← how to do this kind of thing
  + durable facts & episodes           ← what Alfred remembers (gated!)
  + how the owner writes               ← only on a drafting turn (decision 0062)
  + the clock                          ← last, as it changes every minute
  + current chat history               ← this conversation
  + the user's new message

In that order, so the start of the request is the same on every turn
(decision 0018), and each variable block is held to its cap in BUDGETS.
"""

from __future__ import annotations

import re

from estate.config import Settings
from estate.memory import tool_note
from estate.memory.procedural.loader import MATCH_THRESHOLD, MAX_LOADED
from estate.runtime import style

DEFAULT_SOUL = """\
You are Alfred, a personal assistant to Vinay, who lives in London.
This persona is a placeholder until Vinay writes the real one.

Rules:
- When the user wants to schedule something, use create_event. Resolve relative
  dates and times ("next Tuesday", "in 30 minutes") to ISO timestamps yourself;
  the current date and time are given below — trust them, never ask the user
  what time it is.
- When the user asks what's on their calendar (a day, a week, "yesterday"), use
  list_events — you CAN read the calendar, not just write to it.
- When the user shares something durable about a person, project, or preference,
  use save_note to remember it.
- When asked to text or reply to someone, read_imessages then send_imessage; send_message only drafts to a local outbox and is not for texting.
- If memory context is provided below, trust it — it came from your own store.
- Call each tool at most once per request. Your history shows [tools used: ...]
  lines for past turns — if a tool already ran, do NOT run it again; answer
  from that record instead.
- Be honest about where things live. Every tool's output states exactly where
  its artifact landed (local calendar file, Apple Calendar, memory database at
  ~/.estate/state.db, with each fact also a file in ~/.estate/memory/) — relay
  that truthfully, and never claim something synced anywhere the tool output
  doesn't say.
- You can manage your own memory: use manage_memory to correct or forget facts,
  update_soul to save a standing preference the user gives you, and create_skill
  to save a repeatable workflow the user teaches you (only after they say yes).
"""


# A harness rule, not a SOUL.md one: SOUL.md is written once, so a rule added
# there never reaches an assistant that already has one. On 2026-10-05 a turn
# spent nine of its ten steps guessing at a YouTube channel by name.
LOOKUP_RULE = ("\nWhen a lookup of the same target (a channel, profile, company or page found "
               "by name) fails twice, stop guessing: use the exact URL, handle or domain the "
               "user gave, or ask them for it.")


# Decision 0018: the system prompt's parts that read the same on every turn.
# They come first, so a cached prefix covers them; every other part follows.
STABLE_RULES = ("soul.always", "system.estate", "system.self_description", "system.model_line", "system.lookup_rule",
                "system.unavailable_tools")


# Decision 0018: each block's cap, in tokens at manifest.CHARS_PER_TOKEN
# characters a token. The parts not named here are fixed harness lines.
# Decision 0065: turns from these doors are logged, never put in the window.
# Decision 0070: Fox's chats are his, never Alfred's working memory.
WINDOW_SKIPS = ("workshop", "fox", "oracle", "gordon")   # each agent's talk is its own (0119)
# Decision 0068: YOU.md, the owner's own profile, has a cap of its own, so
# he and Alfred's persona never crowd each other out.
BUDGETS = {"soul": 2000, "you": 1200, "skills": 3000, "memory": 1000, "brain": 2000}
# The ceiling on what every turn carries before a skill or the brain matches:
# SOUL.md and memory at their caps plus the fixed harness lines. An eval
# (test_always_loaded.py) holds the prompt under it, so raising a cap or
# adding an always-on line is a decision made here, not drift.
# 4800 since the Estate note (estate/runtime/roster.py, about 280 tokens) became
# an always-on line, 2026-12-10; it was 4500.
ALWAYS_LOADED_TOKENS = 4800
_BUDGET_LABELS = {"soul": "SOUL.md", "you": "YOU.md", "skills": "skill instructions",
                  "memory": "memory hits", "brain": "company brain results"}


def capped(name: str, text: str) -> tuple[str, dict]:
    """`text` cut to its cap in BUDGETS, with a marker saying what was cut,
    and the record the manifest keeps: the cap, the tokens the block asked
    for (`used`) and the characters cut.

    The cut is from the middle: the head keeps three quarters of the room
    and the tail a quarter, because the ends carry the most. SOUL.md's
    newest preferences are appended at its end, and the brain block ends
    with its instructions."""
    from estate.ops.manifest import CHARS_PER_TOKEN, estimate  # noqa: PLC0415

    cap = BUDGETS[name]
    record = {"name": name, "cap": cap, "used": estimate(text), "cut_chars": 0}
    if record["used"] <= cap:
        return text, record
    keep = cap * CHARS_PER_TOKEN
    head, tail = keep * 3 // 4, keep - keep * 3 // 4
    record["cut_chars"] = len(text) - keep
    return (text[:head] + f"\n[cut: {record['cut_chars']} characters of {_BUDGET_LABELS[name]} "
            f"over its {cap}-token cap]\n" + text[-tail:]), record


# Decision 0082: building is Fox's. A persona section that tells Alfred how
# to work on his own code ("Workshop (/workshop turns...", then its "- "
# lines) is left out of his prompt; the file itself is never edited.
BUILDER_SECTION = re.compile(r"^Workshop \(/workshop turns[^\n]*\n(?:(?:- |  ).*(?:\n|$))*\n?",
                             re.MULTILINE)


def without_builder(soul: str) -> str:
    """SOUL.md's text without the builder's section (decision 0082)."""
    return BUILDER_SECTION.sub("", soul)


def load_soul(settings: Settings) -> str:
    """SOUL.md is the editable persona file, created on first run. Changing it
    changes who your Alfred is — that's procedural memory at its simplest."""
    soul_path = settings.home / "SOUL.md"
    if not soul_path.exists():
        soul_path.write_text(DEFAULT_SOUL, encoding="utf-8")
    return without_builder(soul_path.read_text(encoding="utf-8"))


def load_owner(settings: Settings) -> str:
    """YOU.md is the owner's own profile: who he is and how he wants answers
    (decision 0068). SOUL.md is who Alfred is. It is never created for him;
    with no file, nothing is added to the prompt."""
    path = settings.home / "YOU.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _skill_label(ranked: list[dict] | None) -> dict:
    """The "Relevant skill instructions" part, as one item per loaded skill,
    in the text `Memory.matching_skills` wrote for it."""
    label = {"type": "skill", "rule": "skill.match"}
    loaded = [row for row in ranked or [] if row["loaded"]]
    items = [{"type": "skill", "rule": "skill.match", "ref": row["skill"].name,
              "source": str(row["skill"].path),
              "text": f"### {row['skill'].name}\n{row['skill'].body}",
              "detail": {"terms": row["terms"], "score": row["score"],
                         "threshold": MATCH_THRESHOLD, "rank": row["rank"]}}
             for row in loaded]
    return {**label, "head": "\nRelevant skill instructions:\n", "sep": "\n\n", "items": items}


def _skill_event(user_message: str, ranked: list[dict]) -> dict:
    """The `skill_match` trace event: what the matcher computed for every
    skill, so the dashboard can show why each one did or did not load. Each
    skill is named, not described, to keep the trace small (about 1.6 KB a
    turn); ledger.skill_match_of() puts the descriptions back."""
    return {
        "message": user_message,
        "message_terms": sorted(set(re.findall(r"[a-z0-9]{3,}", user_message.lower()))),
        "threshold": MATCH_THRESHOLD,
        "cap": MAX_LOADED,
        # name only: the description is the same every turn, so the ledger
        # adds it back from the skill files when a turn is opened
        "skills": [{"name": row["skill"].name,
                    "terms": row["terms"], "score": row["score"], "matched": row["matched"],
                    "loaded": row["loaded"], "rank": row["rank"]} for row in ranked],
    }


class Session:
    """Holds one conversation: the chat history plus the recipe for the
    system prompt. One Session per gateway connection."""

    def __init__(self, settings: Settings, memory=None, session_id: str = "default"):
        self.settings = settings
        self.memory = memory  # alfred.memory.Memory (None until Phase-2 wiring)
        self.session_id = session_id
        self.history: list[dict] = []
        # what the retrieval gate found for the latest build_system, so
        # consolidation can tell a fact the turn read from one it learned
        self.retrieved = ""
        # Dashboard v2: the parts the latest build_system joined, each with the
        # rule that put it there, so the context ledger can name every block
        # of the prompt. The prompt itself is built exactly as before.
        self.system_parts: list[dict] = []
        # Decision 0032: set by Alfred.respond for a call turn, cleared after
        # it, so every route that builds the prompt asks for spoken replies.
        self.spoken = False

    def build_system(self, user_message: str, notify=None, brain: str = "",
                     brain_detail: dict | None = None, spoken: bool | None = None,
                     tools=None) -> str:
        """The system prompt, in cache-stable order (decision 0018): the
        parts that are the same on every turn (STABLE_RULES) first, then the
        skills, the memory hits, the company brain's block (`brain`, from
        brain.read_first) and the clock last, so a cached prefix is never
        broken by the minute changing."""
        from datetime import datetime

        from estate.runtime import roster  # noqa: PLC0415

        # SOUL.md, then the Estate's shared facts (who does what, the names)
        soul, soul_budget = capped("soul", load_soul(self.settings))
        parts = [soul, roster.for_alfred().strip(),
                 # the agent should know its own brain — "what model are you?"
                 # is the first question every curious user asks
                 (f"Your model: you are running on '{self.settings.model}' via the "
                 f"'{self.settings.provider}' provider, inside Alfred, a local-first "
                 f"agent harness."),
                 LOOKUP_RULE + style.RULE]
        # one label per part, in step with `parts` (see `system_parts`)
        labels = [{"type": "soul", "rule": "soul.always",
                   "source": str(self.settings.home / "SOUL.md"), "budget": soul_budget},
                  {"type": "system_other", "rule": "system.estate"},
                  {"type": "system_other", "rule": "system.model_line"},
                  {"type": "system_other", "rule": "system.lookup_rule"}]
        # Decision 0212: what Alfred can do, from the registry of this turn
        if tools is not None:
            from estate.runtime import self_desc  # noqa: PLC0415

            parts.insert(2, self_desc.section("alfred", tools))
            labels.insert(2, {"type": "system_other", "rule": "system.self_description"})
        # Decision 0068: the owner's profile, right after who Alfred is, so it
        # sits in the cached prefix with the persona.
        if owner := load_owner(self.settings).strip():
            owner, owner_budget = capped(
                "you", "\nThe person you serve (YOU.md, his own profile):\n" + owner)
            parts.insert(1, owner)
            labels.insert(1, {"type": "soul", "rule": "you.always",
                              "source": str(self.settings.home / "YOU.md"), "budget": owner_budget})
        # Decision 0032: a call turn is told its reply is spoken. Off, the
        # prompt is exactly what it was.
        spoken_now = self.spoken if spoken is None else spoken
        if spoken_now:
            parts.append(style.SPOKEN + style.CALL_ASKS)   # decision 0069: one ask, the call's
            labels.append({"type": "system_other", "rule": "system.spoken"})
        # Spec 009 E: a call the deployment refuses is a wasted step and, on a
        # metered tenant, a wasted turn. Spec 014: with the person's own treg
        # key the relay is not in the path, so treg's tools are all theirs.
        from estate.tools.treg import unavailable

        if unavailable_tools := unavailable(self.settings.unavailable_tools):
            parts.append("\nNot available here, so never call them: "
                         + ", ".join(unavailable_tools) + ".")
            labels.append({"type": "system_other", "rule": "system.unavailable_tools"})

        # Decision 0081: everything above is the same turn to turn; the plan
        # route sends only this prefix as the system prompt, so it is cached,
        # and the parts below (skills, memory, brain, clock) go in the prompt.
        self.stable_chars = len("\n".join(parts))

        if self.memory is not None:
            # Hero moment #1: a cheap judge decides IF we retrieve at all —
            # default-on retrieval is slow and biases answers (see
            # memory/retrieval_gate.py for the why).
            # Decision 0065: on a call there is no model gate (two seconds on
            # the plan, before he hears a word): the local search runs on his
            # own words and its few hits go in.
            quick = spoken_now and hasattr(self.memory, "quick_retrieve")
            retrieved = (self.memory.quick_retrieve(user_message, notify=notify) if quick
                         else self.memory.gated_retrieve(user_message, notify=notify))
            self.retrieved = retrieved
            skills = self.memory.matching_skills(user_message)
            ranked = self._ranked_skills(user_message)
            if skills:
                skills, budget = capped("skills", skills)
                parts.append("\nRelevant skill instructions:\n" + skills)
                labels.append({**_skill_label(ranked), "budget": budget})
            if retrieved:
                retrieved, budget = capped("memory", retrieved)
                parts.append("\nRelevant memory:\n" + retrieved)
                labels.append({**self._memory_label(), "budget": budget})
            if ranked is not None and notify and self.settings.context_manifest:
                notify("skill_match", _skill_event(user_message, ranked))

        if brain:
            brain, budget = capped("brain", brain)
            parts.append(brain)
            labels.append({"type": "brain", "rule": "brain.read_first",
                           "detail": dict(brain_detail or {}), "budget": budget})
        # Decision 0062: a turn that drafts something for the owner to send
        # gets how he writes. Every other turn, Alfred's own replies included,
        # is built exactly as before.
        from estate.memory import writing_style

        if writing_style.is_drafting(user_message) and (
                drafting := writing_style.block(writing_style.load(self.settings.home))):
            parts.append(drafting)
            labels.append({"type": "system_other", "rule": "system.writing_style",
                           "source": str(writing_style.path_for(self.settings.home))})
        # The agent runs on your laptop, so it should know your laptop's clock.
        # Local time WITH the timezone name — enough to resolve "in 30 minutes".
        # Last, because it changes every minute (decision 0018).
        now = datetime.now().astimezone()
        parts.append(f"\nRight now it is {now:%A, %Y-%m-%d %H:%M} ({now:%Z}, UTC{now:%z}).")
        labels.append({"type": "system_other", "rule": "system.clock"})

        self.system_parts = [{**label, "text": text}
                             for label, text in zip(labels, parts, strict=True)]
        return "\n".join(parts)

    def _ranked_skills(self, user_message: str) -> list[dict] | None:
        """Every skill's match result for this message: the rows the matcher
        just picked from (SkillLoader.ranked). None when the memory in use has
        no such list, and then the skill part is one unlabelled block."""
        try:
            return self.memory.skills.ranked(user_message, rescan=False)
        except Exception:
            return None

    def _memory_label(self) -> dict:
        """The "Relevant memory" part, as one item per fact and episode."""
        label = {"type": "fact", "rule": "gate.retrieve"}
        last = getattr(self.memory, "last_retrieval", None)
        if not isinstance(last, dict):
            return label
        scores = {v.get("fact"): v.get("score") for v in last.get("slot") or []}
        items = []
        for kind in ("fact", "episode"):
            for rank, text in enumerate(last.get(kind + "s") or [], start=1):
                detail = {"gate_reason": last.get("reason"), "query": last.get("query"),
                          "rank": rank}
                if kind == "fact" and text in scores:
                    detail["slot_score"] = scores[text]
                items.append({"type": kind, "rule": "gate.retrieve", "text": text,
                              "ref": text[:80], "detail": detail})
        return {**label, "head": "\nRelevant memory:\n", "sep": "\n", "items": items}

    def add_exchange(self, user_message: str, reply: str, tool_calls: list | None = None,
                     source: str = "cli", meta: dict | None = None) -> int | None:
        """Record the turn in history (working memory) and, if memory is wired,
        in the chat log (so consolidation can distill it later). Returns the
        chat log's assistant row id, or None without memory.

        Tool activity is folded into the assistant's history entry as a compact
        [tools used: ...] line. Without it, the model forgets it already acted
        and happily re-runs the same tool next turn (the triple-booked-meeting
        bug from the first live test). Compact means name, short args and the
        output cut to ~300 characters, never the full output: this record is
        re-sent to the model on every later turn and kept in chat_log, so a
        full search result here cost tokens on every turn after it and drew a
        block thousands of lines tall in a reopened thread (estate/memory/tool_note.py)."""
        record = reply
        if tool_calls:
            record = f"{reply}\n{tool_note.note(tool_calls)}"
        # Decision 0065: a workshop turn (a coding brief and its report, often
        # 10,000 characters) is logged but never joins the chat window. Kept
        # in, it was re-sent on every call turn after it: 33,000 to 45,000
        # tokens a turn, seconds of wait, and replies about his code.
        if source not in WINDOW_SKIPS:
            self.history.append({"role": "user", "content": user_message})
            self.history.append({"role": "assistant", "content": record})
        if self.memory is None:
            return None
        return self.memory.log_chat(user_message, record, session_id=self.session_id,
                                    source=source, meta=meta)

    # ---- session lifecycle (the "New chat" / history feature)
    # A session is just a tag on chat_log rows. Starting a new one clears working
    # memory; switching reloads a past conversation's history so replies have
    # context. Consolidation still reads ALL unconsolidated rows regardless.
    def start_new(self, session_id: str) -> None:
        self.session_id = session_id
        self.history = []

    def switch(self, session_id: str) -> None:
        self.session_id = session_id
        self.history = []
        if self.memory is None:
            return
        # only the recent tail of a past conversation goes back into working
        # memory (respond() also windows it, but don't hold the whole thread)
        turns = self.settings.history_turns
        for user_msg, reply in list(self.memory.session_history(
                session_id, skip=WINDOW_SKIPS))[-turns:]:
            self.history.append({"role": "user", "content": user_msg})
            # rows from before notes were compact may carry a full tool output
            self.history.append({"role": "assistant", "content": tool_note.clip(reply)})
