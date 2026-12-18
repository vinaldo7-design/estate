"""Memory facade — the three pillars behind one small interface.

    procedural  SKILL.md files      how to act
    semantic    facts table (FTS5)  what is durably true
    episodic    episodes table      what happened, when

Plus the two agents that manage them:
    retrieval_gate   decides IF a turn needs memory   (hero moment #1)
    consolidation    distills chats into facts, every N exchanges
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import anthropic

from estate.config import Settings
from estate.memory import consolidation, retrieval_gate, slot_gate
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.procedural.loader import SkillLoader
from estate.memory.semantic.store import SqliteFactStore
from estate.ops.tracing import metered


def bundled_skill_dirs() -> list[Path]:
    """Where the skills that SHIP with Alfred live — and why there are two answers.

    Contributors add skills to `skills/` at the repo root: that is what
    CONTRIBUTING.md documents, what CI validates, and what a checkout has. But
    the wheel only packages the `estate/` directory, so a `pip install estate`
    would have found nothing there and silently started with zero skills —
    procedural memory, one of the four pillars, quietly missing. (It did, until
    2026-07-31.) pyproject force-includes the same folder into the wheel at
    `estate/skills`, so an installed Alfred finds it next to the code.

    Exactly one of these exists at a time — the package copy only in a built
    wheel, the repo copy only in a checkout — so returning both is not a
    double-load, it is "wherever you installed from, the skills came too".
    """
    here = Path(__file__).resolve()
    return [p for p in (here.parents[1] / "skills", here.parents[2] / "skills") if p.is_dir()]


def _fact_file_text(row: sqlite3.Row) -> str:
    """One fact as the file the shared-memory importer reads (spec 003).

    Front matter first, then the fact. The text depends only on the row, so an
    unchanged fact produces an identical file and re-importing it is free.
    """
    def one_line(value) -> str:
        return " ".join(str(value or "").split())

    return (f"---\nsubject: {one_line(row['subject'])}\nsource: {one_line(row['source'])}\n"
            f"created_at: {one_line(row['created_at'])}\n---\n{row['content'].strip()}\n")


class Memory:
    def __init__(self, conn: sqlite3.Connection, settings: Settings, client: anthropic.Anthropic,
                 episode_store=None):
        # episode_store: inject an already-built store (the dashboard caches ONE
        # NotionEpisodeStore process-wide — its constructor hits the network,
        # so building one per Memory would re-query Notion on every poll).
        self.conn = conn
        self.settings = settings
        self.client = client
        # Facts live in SQLite only: the hosted backends went in decision 0052.
        self.facts = SqliteFactStore(conn)
        self.episodes = episode_store if episode_store is not None else self._make_episode_store(conn, settings)
        self.skills = SkillLoader([*bundled_skill_dirs(), settings.home / "skills"])
        # Spec 006: sends each fact consolidation keeps to Shared Memory. app.py
        # sets it once the MCP servers have connected; None means no send.
        self.remember = None
        # Dashboard v2. `recorder` is the turn's manifest recorder (app.py sets
        # it for a turn and clears it after), so the gate and consolidation
        # calls get a context manifest. `last_retrieval` is what the last gate
        # decision put in the prompt, item by item, so the session can label
        # each fact and episode as its own block.
        self.recorder = None
        self.last_retrieval: dict = {}
        # Decision 0019: the gate's decisions of the last hour, by normalised
        # message, for as long as this Memory lives (retrieval_gate.decide)
        self._gate_cache: dict = {}
        # Decision 0044: a gate decision started early (start_gate), as
        # (message, thread, result holder, the model calls it made), or None
        self._early_gate: tuple | None = None
        # Decision 0003: the source of someone else's words this turn read
        # ("mail"), or "". app.py sets it for a turn; save_note stores it on
        # the fact as `origin`.
        self.origin = ""

    def foreign_facts(self) -> list[tuple[str, str]]:
        """(origin, line) for each fact the last retrieval put in the prompt
        that was written from someone else's mail. Only the SQLite store
        records an origin."""
        if not isinstance(self.facts, SqliteFactStore):
            return []
        return self.facts.origins(list(self.last_retrieval.get("facts") or []))

    @staticmethod
    def _make_episode_store(conn, settings):
        if settings.episodic_store == "notion":
            from estate.memory.episodic.notion_store import NotionEpisodeStore

            return NotionEpisodeStore()
        return SqliteEpisodeStore(conn)

    # ---- retrieval (gated — see retrieval_gate.py for why)
    def local_gate(self) -> bool:
        """Decision 0125: on the Claude plan the gate's model call takes two
        seconds before the turn can start, and 820 tokens, to save a search
        that takes milliseconds and puts in fewer tokens than that. So on the
        plan no model is asked: a rule still skips a greeting, and otherwise
        the local search runs on his own words and only what matches goes in.
        ESTATE_GATE=model keeps the model's decision; ESTATE_GATE=local uses
        the local one on any route."""
        chosen = os.environ.get("ESTATE_GATE", "").strip().lower()
        if chosen in ("model", "local"):
            return chosen == "local"
        return getattr(self.settings, "provider", "") == "claude-plan"

    def start_gate(self, message: str) -> None:
        """Decision 0044: start the gate's decision for `message` on a thread,
        so work that does not need it (the research read-first) runs
        meanwhile. gated_retrieve waits for it and reports its model call
        then, on the turn's thread, where the call always appeared.

        Decision 0048: a call may start it while he is still talking. Started
        again for the same message, the decision already running is kept; for
        another message, the earlier one is joined and its calls reported
        with this one's, when the turn collects it."""
        if self.local_gate():
            return      # nothing to start early: the local gate asks no model
        if self._early_gate is not None and self._early_gate[0] == message:
            return
        replaced = [self._early_gate] if self._early_gate is not None else []
        calls: list = []
        holder: dict = {"replaced": replaced}

        def create(**kwargs):
            got = self.client.messages.create(**kwargs)
            calls.append((kwargs, got))   # a call that raised is not reported, as in metered
            return got
        client = SimpleNamespace(messages=SimpleNamespace(create=create))

        def run() -> None:
            try:
                holder["decision"] = retrieval_gate.decide(
                    client, self.settings.small_model, message, cache=self._gate_cache)
            except Exception as exc:   # raised again on the turn's thread, as inline
                holder["error"] = exc
        thread = threading.Thread(target=run, name="retrieval-gate", daemon=True)
        self._early_gate = (message, thread, holder, calls)
        thread.start()

    def _early_decision(self, message: str, notify) -> tuple | None:
        """The early gate's decision for `message`, once it has finished, or
        None. Its model calls are reported either way, so none goes uncounted."""
        early, self._early_gate = self._early_gate, None
        if early is None:
            return None
        started_for, thread, holder, calls = early
        thread.join()
        stack = list(holder.get("replaced") or [])
        while stack:   # decision 0048: gates a call started and replaced
            _, old_thread, old_holder, old_calls = stack.pop()
            old_thread.join()
            calls = old_calls + calls
            stack.extend(old_holder.get("replaced") or [])
        if notify:
            for kwargs, got in calls:
                done = SimpleNamespace(messages=SimpleNamespace(create=lambda _got=got, **_: _got))
                metered(done, "gate", notify, self.recorder).messages.create(**kwargs)
        if started_for != message:
            return None
        if "error" in holder:
            raise holder["error"]
        return holder["decision"]

    def keep_gate(self, started_for: str, message: str) -> None:
        """Decision 0048: a gate started early on `started_for` decides for
        `message` too, because their words are the same (hearing.differs_materially)."""
        if self._early_gate is not None and self._early_gate[0] == started_for:
            self._early_gate = (message, *self._early_gate[1:])

    def finish_gate(self, notify=None) -> None:
        """Collect an early gate the turn never reached (it failed first), so
        its call is counted on this turn and never leaks into the next."""
        self._early_decision("", notify)

    def gated_retrieve(self, message: str, notify=None) -> str:
        # Spec 011 A2: with a notify, the gate's model call is counted too.
        client = metered(self.client, "gate", notify, self.recorder) if notify else self.client
        # Decision 0044: a decision started early is collected here; the
        # prompt waits for it, so memory the turn needs still reaches it.
        # Decision 0019: a rule or the hour's cache may answer before the model
        if self.local_gate():
            self._early_decision("", notify)    # one left from before a switch is still counted
            rule = retrieval_gate.by_rule(message)
            retrieve, query, reason, by = ((False, "", f"rule: {rule}", "rule") if rule else
                                           (True, message, "his own words, searched locally", "local"))
        else:
            retrieve, query, reason, by = (
                self._early_decision(message, notify)
                or retrieval_gate.decide(client, self.settings.small_model, message,
                                         cache=self._gate_cache))
        window = retrieval_gate.date_window(message)
        from estate.ops.observability import hit_id

        if notify:
            notify("gate", {"decision": "retrieve" if retrieve else "skip", "reason": reason,
                            "query": query, "by": by,
                            "window": list(window[:2]) if window else None})
        self.last_retrieval = {"decision": "retrieve" if retrieve else "skip", "reason": reason,
                               "query": query, "by": by, "facts": [], "episodes": [], "slot": []}
        if not retrieve:
            self._shadow_retrieve(message, query, notify)
            if notify:   # decision 0013: nothing entered the prompt, said so
                notify("memory_injected", {"hit_ids": [], "facts": 0, "episodes": 0, "chars": 0})
            return ""
        facts = self.facts.search(query, self.settings.retrieval_top_k)
        if notify:
            # Decision 0013: what each store found, by id, before the slot gate
            notify("memory_query", {"store": "facts", "query": query,
                                    "top_k": self.settings.retrieval_top_k, "hits": len(facts),
                                    "hit_ids": [hit_id(f) for f in facts]})
        # Spec 005: Jev keeps only the facts that change the answer. Off by
        # default, and it fails open, so without ESTATE_SLOT_GATE=jev this is
        # every fact, as before.
        facts, verdicts = slot_gate.select(message, facts)
        if notify and verdicts:
            notify("slot", {"verdicts": verdicts})
        # Decision 0020: a fact put in the prompt counts one use, which the
        # hybrid ranking reads. The shadow search above never counts.
        if facts and isinstance(self.facts, SqliteFactStore):
            self.facts.mark_used(facts)
        # Decision 0019: "last week", "in November" keep the episode search to
        # those dates. Only the local store takes a window; facts carry no date.
        if window and isinstance(self.episodes, SqliteEpisodeStore):
            episodes = self.episodes.search(query, top_k=3, since=window[0], until=window[1])
        else:
            episodes = self.episodes.search(query, top_k=3)
        found = facts + episodes
        if notify:
            notify("memory_query", {"store": "episodes", "query": query, "top_k": 3,
                                    "hits": len(episodes), "hit_ids": [hit_id(e) for e in episodes]})
            # and what entered the prompt, after the slot gate
            notify("memory_injected", {"hit_ids": [hit_id(m) for m in found], "facts": len(facts),
                                       "episodes": len(episodes), "chars": len("\n".join(found))})
        self.last_retrieval.update(facts=list(facts), episodes=list(episodes), slot=verdicts)
        if notify and self.settings.context_manifest:
            notify("gate_retrieved", {"query": query, "top_k": self.settings.retrieval_top_k,
                                      "facts": list(facts), "episodes": list(episodes),
                                      "injected": True})
        return "\n".join(found)

    def quick_retrieve(self, message: str, notify=None) -> str:
        """Decision 0065: a call turn's memory, with no gate model call. The
        local fact search runs on his own words and its hits go in, as many
        as retrieval_top_k. An early gate a call started (decision 0048) is
        left running; the next turn's gate collects and reports its call."""
        facts = list(self.facts.search(message, self.settings.retrieval_top_k))
        from estate.ops.observability import hit_id

        self.last_retrieval = {"decision": "retrieve", "reason": "a call: no gate",
                               "query": message, "by": "call", "facts": facts,
                               "episodes": [], "slot": []}
        if notify:
            notify("gate", {"decision": "retrieve", "reason": "a call: no gate",
                            "query": message, "by": "call", "window": None})
            notify("memory_injected", {"hit_ids": [hit_id(f) for f in facts],
                                       "facts": len(facts), "episodes": 0,
                                       "chars": len("\n".join(facts))})
        if facts and isinstance(self.facts, SqliteFactStore):
            self.facts.mark_used(facts)
        return "\n".join(facts)

    def _shadow_retrieve(self, message: str, query: str, notify) -> None:
        """Gate audit: on a turn the gate skipped, log what retrieval would
        have found. It is the same two local searches and nothing else: the
        result goes to the trace and never into the prompt, no model is
        called, and the slot gate (a network call) is not run. The Notion
        episodic store is a network call too, so the shadow only runs on the
        local ones."""
        if not notify or not self.settings.context_manifest:
            return
        event = {"query": query or message, "query_from": "gate" if query else "message",
                 "top_k": self.settings.retrieval_top_k, "facts": [], "episodes": [],
                 "injected": False, "slot_gate": "not run", "ran": False, "skipped": ""}
        try:
            if (isinstance(self.facts, SqliteFactStore)
                    and isinstance(self.episodes, SqliteEpisodeStore)):
                event["facts"] = list(self.facts.search(event["query"], event["top_k"]))
                event["episodes"] = list(self.episodes.search(event["query"], top_k=3))
                event["ran"] = True
            else:
                event["skipped"] = "the Notion episode store is a network call, so no shadow search"
        except Exception as exc:
            event["skipped"] = f"shadow search failed ({type(exc).__name__})"
        notify("gate_shadow", event)

    # ---- procedural
    def matching_skills(self, message: str) -> str:
        matched = self.skills.match(message)
        return "\n\n".join(f"### {s.name}\n{s.body}" for s in matched)

    # ---- write paths
    def log_chat(self, user_message: str, reply: str, session_id: str = "default",
                 source: str = "cli", meta: dict | None = None) -> int:
        """Store one exchange and return the assistant row's id, which
        `update_meta` takes once the turn's receipt is built.

        A workshop turn (Alfred changing his own code) is stored as already
        consolidated, so facts about code never enter Vinay's memory. So is
        a turn with Fox, the builder (decision 0070)."""
        return log_chat_row(self.conn, user_message, reply, session_id, source, meta)

    def update_meta(self, row_id: int, meta: dict) -> None:
        """Replace one assistant row's meta. The turn's receipt (spec 011)
        counts what consolidation kept, and consolidation reads the chat log
        the exchange was just written to, so the receipt is added after."""
        import json as _json
        self.conn.execute("UPDATE chat_log SET meta = ? WHERE id = ?",
                          (_json.dumps(meta), row_id))
        self.conn.commit()

    # ---- sessions (for the dashboard's chat history + "New chat")
    def session_history(self, session_id: str, skip: tuple[str, ...] = ()) -> list[tuple[str, str]]:
        """The (user, assistant) exchanges of one past session, in order — used
        to reload working memory when the user switches back to a conversation.
        Rows from a door in `skip` are left out (decision 0065: workshop)."""
        rows = [r for r in self.conn.execute(
            "SELECT role, content, source FROM chat_log WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall() if r["source"] not in skip]
        pairs, pending = [], None
        for r in rows:
            if r["role"] == "user":
                pending = r["content"]
            elif pending is not None:
                pairs.append((pending, r["content"]))
                pending = None
        return pairs

    def list_sessions(self) -> list[dict]:
        """One row per conversation: id, first user message (the title), message
        count, and when it started — newest first."""
        rows = self.conn.execute(
            """SELECT session_id,
                      COUNT(*) AS messages,
                      MIN(created_at) AS started_at,
                      MAX(created_at) AS last_at
               FROM chat_log GROUP BY session_id ORDER BY last_at DESC"""
        ).fetchall()
        out = []
        for r in rows:
            first = self.conn.execute(
                "SELECT content FROM chat_log WHERE session_id = ? AND role = 'user' ORDER BY id LIMIT 1",
                (r["session_id"],),
            ).fetchone()
            out.append({
                "id": r["session_id"],
                "title": (first["content"][:60] if first else "(empty)"),
                "messages": r["messages"],
                "started_at": r["started_at"],
                "last_at": r["last_at"],
            })
        return out

    def export_markdown(self) -> None:
        """Mirror memory to a human-readable MEMORY.md next to state.db — so the
        whiteboard's `~/.estate/MEMORY.md` box is literally real, and "your memory
        is a file you can open" is true. state.db stays the queryable source of
        truth; this file is a generated view, refreshed after each turn."""
        facts = self.conn.execute(
            # decision 0020: open facts only; a closed one is history in state.db
            "SELECT subject, content FROM facts WHERE valid_to IS NULL ORDER BY subject, id"
        ).fetchall()
        eps = self.conn.execute(
            "SELECT happened_at, summary FROM episodes ORDER BY happened_at DESC, id DESC"
        ).fetchall()
        lines = [
            "# Alfred memory",
            "",
            ("_A human-readable mirror of what Alfred remembers. The source of truth is "
            "`state.db` (the `facts` and `episodes` tables, keyword-searchable via FTS5); "
            "this file is regenerated after every turn._"),
            "",
            f"## Facts — semantic memory ({len(facts)})",
            "",
        ]
        lines += [f"- **{f['subject']}** — {f['content']}" for f in facts] or ["_none yet_"]
        lines += ["", f"## Episodes — episodic memory ({len(eps)})", ""]
        lines += [f"- **{e['happened_at']}** — {e['summary']}" for e in eps] or ["_none yet_"]
        (self.settings.home / "MEMORY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.export_fact_files()

    def export_fact_files(self) -> None:
        """Write each fact to <home>/memory/<id>.md, one file per fact.

        This is the shape Claude Code's memory already has, so the shared-memory
        importer can upload Alfred's facts one memory each. Episodes stay in
        state.db. Only files named <id>.md are ever removed, and only when
        their fact is gone; anything else in the folder is left alone.
        """
        folder = self.settings.home / "memory"
        folder.mkdir(parents=True, exist_ok=True)
        rows = self.conn.execute(
            # decision 0020: a closed fact's file is removed below, so an old
            # value never reaches Shared Memory as if it were current
            "SELECT id, subject, content, source, created_at FROM facts "
            "WHERE valid_to IS NULL").fetchall()
        current = set()
        for row in rows:
            path = folder / f"{row['id']}.md"
            current.add(path.name)
            text = _fact_file_text(row)
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8")
        for path in folder.glob("*.md"):
            if path.stem.isdigit() and path.name not in current:
                path.unlink()

    def maybe_consolidate(self, notify=None, report: str = "", recalled: str = "") -> None:
        """`report` is the research report this turn saved, if it saved one
        (spec 009 B): its findings stay in it, not in loose facts. `recalled`
        is the memory this turn read: a fact that only repeats it is not kept
        again."""
        detail: dict = {}
        kept = consolidation.kept_if_due(
            self.conn,
            metered(self.client, "consolidation", notify, self.recorder) if notify else self.client,
            self.settings.small_model,
            self.settings.consolidate_every,
            self.facts,
            self.episodes,
            remember=self.remember,
            report=report,
            recalled=recalled,
            detail=detail,
            trigger=consolidation.trigger_mode(),   # decision 0021
        )
        # Spec 006: `kept` lists each fact (subject, content, project, its
        # Shared Memory id when the send succeeded, and `sent`), so a chat panel
        # can show what the turn kept, link each one, and say which ones Alfred
        # Memory did not take. `new_facts` stays the count.
        #
        # Dashboard v2: the event also carries the batch's `detail` (the turns
        # read, every proposed fact with the filter that dropped it, the stored
        # ids and the episode), and a batch that kept nothing is reported too,
        # so the memory ledger can show it.
        detail.pop("ran", None)
        if (kept or detail) and notify:
            notify("consolidation", {"new_facts": len(kept), "kept": kept, **detail})


def log_chat_row(conn, user_message: str, reply: str, session_id: str = "default",
                 source: str = "cli", meta: dict | None = None) -> int:
    """`Memory.log_chat` on any connection: Fox's lane writes through its own
    connection, so the two agents never share one across threads (decision 0075)."""
    import json as _json
    # never consolidated: the builders' rows, his talks with Donna and Gordon (0119),
    # and a verdict on a queued write (0208)
    done = 1 if source in ("workshop", "fox", "fox_shipped", "oracle", "gordon", "verdict") else 0
    conn.execute(
        "INSERT INTO chat_log (role, content, session_id, source, consolidated) "
        "VALUES ('user', ?, ?, ?, ?)",
        (user_message, session_id, source, done),
    )
    # meta (gate/latency/iterations/tools) rides on the assistant row so a
    # reopened thread can render the full turn card, not just the text.
    row = conn.execute(
        "INSERT INTO chat_log (role, content, session_id, source, meta, consolidated) "
        "VALUES ('assistant', ?, ?, ?, ?, ?)",
        (reply, session_id, source, _json.dumps(meta) if meta else None, done),
    )
    conn.commit()
    return row.lastrowid
