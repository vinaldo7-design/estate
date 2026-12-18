"""Wiring — builds one Alfred from its parts. Gateways call `respond()`.

This file is the assembly diagram in code: config → db → tools → memory →
session → loop. If you want to understand the repo in one place, start here.
"""

from __future__ import annotations

import logging
import re
from contextlib import contextmanager, nullcontext

from estate.config import Settings, load_settings
from estate.db import connect
from estate.gateway import door
from estate.loop import plan_route, trim
from estate.loop.agent import LoopResult, Observer, run_loop
from estate.loop.models import get_client
from estate.memory import brain, reports, tool_note
from estate.ops import corpus
from estate.ops import receipt as receipts
from estate.ops.manifest import Recorder
from estate.ops.tracing import Tracer, compose, metered
from estate.runtime import (
    approvals,
    charter_guard,
    code_map,
    estate_log,
    loop_guard,
    model_retry,
    model_router,
    reflector,
    secrets_guard,
    self_card,
    send_it,
    stop,
    style,
)
from estate.runtime import budget as budgets
from estate.runtime import workshop as workshop_mode
from estate.runtime.session import Session
from estate.tools import build_registry, fox_desk, results
from estate.tools.shared_memory import get_via, remember_via, search_via, tool_name

# The Shared Memory tools that read memory. What they return this turn is
# already kept, so consolidation must not keep it again.
MEMORY_READS = ("memory.search", "memory.get", "memory.recall")

# Tools on demand (2026-12-11): on the plan route these definitions are sent
# on every call, and every other tool's is loaded when the model reaches for
# it (plan_route.split_servers). They are the five that made 53 of the 66
# tool calls in 104 chats; twelve of the other sixteen were never called.
CORE_TOOLS = ("search_web", "read_page", "get_weather", "search_memory", "own_work")

# Decision 0130: words in his message that say which other tool the turn is
# about to reach for. A tool hinted this way is loaded with the core for that
# one turn, which saves the model call that would have gone on finding it
# (about two seconds). A wrong hint costs that tool's definition once, about
# 200 tokens; a missed one costs nothing new, the tool is still found.
TOOL_HINTS: dict[str, tuple[str, ...]] = {
    "create_event": ("book", "schedule", "appointment", "calendar", "diary", "meeting"),
    "list_events": ("calendar", "diary", "agenda", "schedule", "what's on", "whats on", "am i free"),
    "save_note": ("note", "jot"),
    # Decision 0235: texting goes through iMessage; send_message is the outbox only.
    "read_imessages": ("text", "texts", "texted", "imessage", "imessages", "sms"),
    "send_imessage": ("text", "texts", "texted", "imessage", "imessages", "sms"),
    "send_message": ("outbox",),
    "manage_memory": ("forget", "remember", "memory"),
    "pass_to_fox": ("fox",),
    "forward": ("fox",),
    "builds": ("fox", "build", "builds"),
    "disk_report": ("disk", "storage"),
    "choose_model": ("model", "opus", "sonnet", "haiku", "fable"),
}
_WORD = re.compile(r"[a-z']+")
TEXTING_HINTS = ("read_imessages", "send_imessage")
_REPLY_TO = re.compile(r" reply to (?!(?:the|this|that|these|those|my|his|her|their|your|our|its|a|an|it|"
                       r"all|him|them|me|us|everyone|email|emails|mail)\b)[a-z']+ ")


def hinted_tools(message: str) -> tuple[str, ...]:
    """The tools TOOL_HINTS names for this message, by whole word or phrase."""
    text = " ".join(_WORD.findall(str(message).lower()))
    padded = f" {text} "
    names = [name for name, hints in TOOL_HINTS.items() if any(f" {hint} " in padded for hint in hints)]
    if _REPLY_TO.search(padded):   # "reply to Rosa" is a text (decision 0235)
        names += [n for n in TEXTING_HINTS if n not in names]
    return tuple(names)

log = logging.getLogger(__name__)


def _no_dash_stream(observer: Observer | None) -> Observer | None:
    """`observer` with streamed reply text kept free of em-dashes."""
    if observer is None:
        return None

    def wrapped(kind, ev):
        if kind == "text" and isinstance(ev.get("delta"), str):
            ev = {**ev, "delta": style.streamed(ev["delta"])}
        observer(kind, ev)
    return wrapped

class Alfred:
    def __init__(self, settings: Settings | None = None, client=None, conn=None):
        # `client` and `conn` are injectable: evals swap in a scripted model,
        # the dashboard injects a cross-thread connection. Same seam either way.
        self.settings = settings or load_settings()
        self.settings.ensure_home()
        self.conn = conn or connect(self.settings.home)
        self.client = client or get_client(self.settings)

        # Memory first: the memory-management tools need it.
        from estate.memory import Memory

        self.memory = Memory(self.conn, self.settings, self.client)
        self.tools = build_registry(self.conn, self.settings, self.memory)
        self.mcp_bridge = getattr(self.tools, "mcp_bridge", None)
        # Spec 006: with Shared Memory connected, every fact consolidation keeps
        # is sent there too. Without it this is None and nothing is sent.
        self.memory.remember = remember_via(self.mcp_bridge)
        # Spec 009 A: a research turn searches Shared Memory before the model
        # starts. None without Shared Memory, and then nothing is searched.
        self.brain_search = search_via(self.mcp_bridge)
        self.brain_get = get_via(self.mcp_bridge)
        # A research report reaches Shared Memory one way, once a turn: from
        # the reply, through reports.save. The model's own remember tool
        # refuses a report body (2026-10-05: one turn saved two).
        remember_tool = self.tools.get(tool_name(self.mcp_bridge, "memory.remember") or "")
        if remember_tool is not None:
            remember_tool.fn = reports.guard_remember(remember_tool.fn)
        self.session = Session(self.settings, memory=self.memory)
        self.tracer = Tracer(self.settings)
        # Dashboard v2: the turn in progress's manifest recorder
        # (estate/ops/manifest.py), or None between turns and when
        # ESTATE_CONTEXT_MANIFEST is off. It watches requests; it never
        # changes one.
        self._recorder: Recorder | None = None
        # The training record (estate/ops/corpus.py): the turn in progress's
        # episode, and what metered() reports a side call to (the recorder
        # above and the episode). Both None between turns.
        self._episode: corpus.Episode | None = None
        self._side: corpus.both | None = None

    @contextmanager
    def _recording(self, notify, episode: corpus.Episode):
        """Record this turn's model calls: as context manifests, and whole in
        the training record's episode. Both are on the memory too, so the gate
        and consolidation calls reach them. The episode is written when the
        turn ends, whether it answered or raised."""
        if self.settings.context_manifest:
            self._recorder = Recorder(self.settings.home, self.tracer.turn_id, notify)
        episode.id = self.tracer.turn_id
        self._episode = episode
        self._side = corpus.both(self._recorder, episode)
        if self.memory is not None:
            self.memory.recorder = self._side
        try:
            yield
        except BaseException as exc:
            episode.failed(exc)
            raise
        finally:
            self._recorder = self._episode = self._side = None
            if self.memory is not None:
                self.memory.recorder = None
                self.memory.origin = ""
            # ESTATE_RECORD=0, or /record off in the chat, stops new episodes
            # (decision 0003). The live agent's settings follow /record.
            if self.settings.record:
                episode.write()

    def _mark_correspondence(self) -> None:
        """Wrap each tool that reads someone else's mail, once, so running it
        sets memory.origin before any later tool of the turn runs. The tool's
        arguments and result pass through unchanged."""
        if self.memory is None:
            return
        memory = self.memory
        for name in corpus.correspondence_tools():
            tool = self.tools.get(name)
            if tool is None or getattr(tool.fn, "marks_origin", False):
                continue
            source, inner = corpus.correspondence(name), tool.fn

            def marked(*args, _inner=inner, _source=source, **kwargs):
                memory.origin = memory.origin or _source
                return _inner(*args, **kwargs)
            marked.marks_origin = True
            tool.fn = marked

    def close(self) -> None:
        """Release external resources (MCP subprocesses). Called when the
        dashboard rebuilds the agent after a settings change."""
        if self.mcp_bridge is not None:
            self.mcp_bridge.close()

    def respond(self, user_message: str, observer: Observer | None = None,
                source: str = "cli", stream: bool = False,
                workshop: bool = False, handle: str = "", spoken: bool = False) -> LoopResult:
        """One full turn: assemble working memory → run the loop → persist.
        `handle` is who sent it on that channel (a phone's name, a Discord
        user id), read against the identity map (decision 0017).
        `source` tags which gateway the message arrived through (cli / voice /
        discord / whatsapp / dashboard), so the unified chat can show its origin.
        `stream=True` streams the reply text token by token to the observer.
        `workshop=True` lets the turn change Alfred's own code, in a separate
        worktree, on the plan route only (estate/runtime/workshop.py).
        `spoken=True` marks a call turn: the prompt asks for a reply made to be
        heard (style.SPOKEN, decision 0032).
        Everything that happens is both shown (observer) and recorded (tracer)."""
        # capture the gate + graph decisions as they flow by, so we can persist
        # them with the turn (the reopened-thread telemetry the dashboard shows)
        import time

        # Decision 0017: every channel's message passes the door first; an
        # over-limit one is answered with a sentence and runs nothing.
        if refused := door.admit(self.settings.home, source, user_message, internal=workshop):
            return LoopResult(reply=refused)
        # "/pair <code>" from a phone or chat account links it to the owner.
        # It is answered here and never reaches the model or the chat log.
        if pairing := door.PAIR.match(user_message.strip()):
            who = door.redeem(self.conn, pairing[1], source, handle)
            return LoopResult(reply=door.PAIRED if who else door.NOT_PAIRED)
        person = door.person(self.conn, source, handle)
        captured: dict = {}
        # Spec 011: the events a receipt is built from, in the order they came
        turn_events: list[tuple[str, dict]] = []

        def _capture(kind, ev):
            if kind in ("llm", "tool", "consolidation", "report", "taint", "retry", "fallback",
                        "channel"):
                turn_events.append((kind, ev))
            if (kind == "tool" and isinstance(ev, dict) and self.memory is not None
                    and not self.memory.origin):
                # Decision 0003: once this turn has read someone else's mail,
                # a fact save_note writes keeps that source as its origin
                self.memory.origin = corpus.correspondence(ev.get("tool") or "")
            if kind == "gate":
                captured["gate"] = {"decision": ev.get("decision"), "reason": ev.get("reason"),
                                    "by": ev.get("by")}
            if kind == "route":
                captured["graph_route"] = {"target": ev.get("target"), "reason": ev.get("reason")}
            if kind == "triage":
                captured["triage_reason"] = ev.get("reason")
            if kind == "graph_end":
                captured["graph_path"] = ev.get("path")
            if kind == "stopped":
                captured["stopped"] = True
            # Decision 0019: the reply text the person was shown, as shown. The
            # text before a tool call was not the reply, as in run_loop.
            if kind == "text" and isinstance(ev, dict) and isinstance(ev.get("delta"), str):
                captured.setdefault("delivered", []).append(style.streamed(ev["delta"]))
            elif kind == "tool":
                captured["delivered"] = []
            if kind == "loop_guard":   # a signal for the next turn's routing (decision 0016)
                captured["loop_guard"] = captured.get("loop_guard", 0) + 1
        # Decision 0003: a mail tool marks the turn's origin as it runs. On the
        # plan route its `tool` event can arrive after a save_note has run.
        self._mark_correspondence()
        # The training record: this turn's episode watches the same events
        episode = corpus.Episode(self.settings.home, user_message, source=source,
                                 workshop=workshop)
        notify = compose(_no_dash_stream(observer), self.tracer.event, _capture,
                         episode.observe)
        t0 = time.perf_counter()
        # Model routing (estate/runtime/model_router.py): size up the message
        # and pick a model. In shadow mode, the default, the pick is only
        # recorded; with routing on it answers, unless a model was chosen by
        # hand. Routing can never break a turn: any failure means no pick.
        try:
            routing = model_router.decide(user_message, home=self.settings.home,
                                          provider=self.settings.provider, workshop=workshop,
                                          session=self.session.session_id,
                                          call=spoken)   # decision 0046
        except Exception:
            log.exception("model routing failed; the turn runs on its own model")
            routing = None

        with self.tracer.turn(user_message, self._config()), self._recording(notify, episode), \
                self._routed(routing), self._spoken(spoken):
            # Decision 0017: the channel and its trust, on the trace and receipt
            notify("channel", {**door.channel(source), "person": person})
            # Decision 0250: the thread a card is queued in, so a redraft replaces only there
            # (turns on the shared Alfred are serialised by browser_agent.agent_lock)
            sid = getattr(self.session, "session_id", "")
            self._conversation = f"{source}:{sid}" if sid else ""
            # Decision 0078: a pass to Fox carries this message, copied by the harness
            fox_desk.note_turn(self.tools, user_message, self.tracer.turn_id,
                               self.session.session_id, source)
            if hasattr(self.client, "turn_id"):   # alfred-platform: spec 011 B1
                self.client.turn_id = self.tracer.turn_id
            # The graph front door is optional and can NEVER make Alfred worse:
            # flag off → this is exactly the old code path; flag on → the triage
            # graph decides quick vs full, and any failure anywhere falls open
            # to the plain loop below (same fail-open rule as the retrieval gate).
            result = None
            if self.settings.graph_workflows and not workshop:
                try:
                    result = self._respond_via_graph(user_message, notify, stream)
                except Exception as exc:
                    notify("graph_end", {"workflow": "triage", "ms": 0, "steps": 0,
                                         "path": [], "error": repr(exc)})
                    result = None
            if result is None:
                result = self._run_full_turn(user_message, notify, stream, workshop)
            stopped = bool(captured.get("stopped")) and not getattr(result, "budget", "")
            # Decision 0019: a stopped stream keeps what was delivered, not
            # what was generated (the plan route keeps the longer of the two).
            if (stream and stopped and "delivered" in captured
                    and result.reply.rstrip().endswith(stop.NOTE)):
                result.reply = stop.reply("".join(captured["delivered"]))

            # Spec 007: a reply holding a research report sends the report to
            # Shared Memory and keeps only its first sentences in the chat. No
            # Shared Memory, or a failed send, leaves the reply whole.
            # One report a turn: when the model saved one itself, save()
            # sends nothing more and the card points at that memory.
            kept_report = reports.kept_body(result.reply, result.tool_calls)
            reply, report = reports.save(
                result.reply, self.memory.remember,
                lambda r: reports.is_company_research(
                    metered(self.client, "report", notify, self._side),
                    self.settings.small_model, r),
                tool_calls=result.tool_calls)
            if report is not None:
                result.reply = reply
                notify("report", report)
            # Decision 0005: a reply that queued a write says so plainly, one
            # line per request the model's own words did not already name.
            if self.settings.approvals:
                try:
                    result.reply += approvals.waiting_note(
                        self.settings.home, self.tracer.turn_id, result.reply)
                except Exception:
                    log.exception("the approval queue could not be read after the turn")
            # Decision 0019: "I've sent it" needs a send that ran
            if not stopped:
                correction = approvals.claims_note(result.reply, result.tool_calls)
                if correction:
                    # decision 0021: the skill usage log counts a corrected turn
                    self.tracer.event("correction", {"note": correction.strip()})
                result.reply += correction
                # Decision 0078: Fox's report and read-back stand word for
                # word, and "merged" needs the job board to say so
                try:
                    result.reply = fox_desk.settle_reply(self.settings.home, result.reply,
                                                         result.tool_calls)
                except Exception:
                    log.exception("the job board could not be read after the turn")
            # Decision 0019: the memory facts this turn's prompt held, named
            # under the reply on the dashboard
            gate_said = captured.get("gate") or {}
            result.sources = ([str(f)[:160] for f in
                               (self.memory.last_retrieval.get("facts") or [])][:5]
                              if gate_said.get("decision") == "retrieve" and self.memory is not None
                              else [])
            # House style: no em-dashes in any reply, on any channel. The
            # prompt asks; this makes sure (estate/runtime/style.py).
            result.reply = style.no_em_dashes(result.reply)

            quick = captured.get("graph_route", {}).get("target") == "quick_reply"

            def _status(out: str) -> str:
                low = (out or "").lower()
                return "error" if ("failed" in low or "timed out" in low
                                   or low.startswith("error")) else "ok"
            meta = {
                "gate": captured.get("gate"),
                "graph": ({"workflow": "triage",
                           "route": "quick" if quick else "full",
                           "reason": captured.get("triage_reason", ""),
                           "path": captured.get("graph_path")}
                          if "graph_route" in captured else None),
                "iterations": result.iterations,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "tools": [{"tool": c["tool"], "status": _status(c["output"])}
                          for c in result.read_first + result.tool_calls],
                # Spec 009 A: what the brain already knew, read before the turn
                "used": result.used,
                # which brain answered this turn — so a reopened thread (or a
                # thread you switched models mid-way) shows it per card. A quick
                # graph turn was answered by the small model; say so honestly.
                "model": self.settings.small_model if quick else self.settings.model,
                "provider": self.settings.provider,
                # the card a reopened thread draws in place of the report
                "report": report,
                # the person pressed Stop (estate/runtime/stop.py); a turn its
                # budget ended is not one he stopped (decision 0016)
                "stopped": stopped,
                "sources": result.sources or None,
                "budget": getattr(result, "budget", "") or None,
                # what model routing picked for this turn, and why
                "routing": model_router.receipt(routing) if routing else None,
                # who sent it, from the identity map: "owner" on the Mac and on
                # any paired phone or account, "" when nobody is known (0017)
                "person": person,
            }
            # Decision 0218: the route and model, read inside the router's swap
            served = {"route": plan_route.route_of(self.settings.provider),
                      "served_model": meta["model"] or ""}
            row_id = self.session.add_exchange(user_message, result.reply,
                                               tool_calls=result.tool_calls,
                                               source=source, meta=meta)
            if self.memory is not None:
                # Spec 009 B: a turn that saved a report keeps at most two
                # facts, about the person; the findings stay in the report.
                # A turn that answered from memory does not keep that memory
                # again (2026-10-05: a recall turn re-saved five findings).
                self.memory.maybe_consolidate(
                    notify=notify, report=kept_report if report is not None else "",
                    recalled=self._recalled(result))
                self.memory.export_markdown()   # keep MEMORY.md in sync

            # Spec 011: the receipt, once consolidation has kept what it keeps.
            # It goes on the result (the `done` payload), into the stored
            # row's meta, and into the trace as one `receipt` event. The reply
            # is already stored, so a receipt that fails is logged and skipped.
            try:
                self._receipt(result, turn_events, meta, row_id)
            except Exception:
                log.exception("the turn's receipt could not be built")
            episode.finish(reply=result.reply, meta=meta,
                           route=plan_route.route_of(self.settings.provider))
            if routing is not None:
                model_router.record(
                    self.settings.home, routing, turn_id=self.tracer.turn_id,
                    latency_ms=meta["latency_ms"], iterations=result.iterations,
                    tool_failures=sum(1 for t in meta["tools"] if t["status"] == "error"),
                    limit_reached=bool(getattr(result, "limit_reached", False)),
                    retries=1 if model_router.RETRY.search(user_message) else 0,
                    loop_guard=captured.get("loop_guard", 0))

        turn_id = self.tracer.turn_id
        self.tracer.end_turn(result.reply, result.iterations, served)
        estate_log.record(self.settings.home, "alfred", "turn",
                          f"Alfred finished turn {turn_id}.", links={"turn": turn_id},
                          source="trace")
        if workshop:
            self._reflect(turn_id, bool(getattr(result, "limit_reached", False)))
        # Decision 0019, changed by 0237: a spoken reply is cut short and plain;
        # a typed phone reply is plain and whole. History, the trace and the
        # dashboard keep the full Markdown, stored above.
        result.reply = style.for_channel(result.reply, source, spoken)
        return result

    def _config(self) -> dict:
        """Decision 0013: the config hash and model for this turn's turn_start
        line. The model is the configured one; a routed pick is in the turn's
        `route` event. A failure gives no hash, never a failed turn."""
        from estate.ops.observability import config_hash
        from estate.runtime.session import load_owner, load_soul

        try:
            skills = ([(s.name, s.body) for s in self.memory.skills.skills]
                      if self.memory is not None else [])
            from estate.runtime import roster  # noqa: PLC0415

            return {"config_hash": config_hash(load_soul(self.settings) + roster.for_alfred()
                                               + load_owner(self.settings),
                                               self.tools.schemas(),
                                               skills, self.settings.model or ""),
                    "model": self.settings.model or ""}
        except Exception:
            log.exception("the config hash could not be built")
            return {}

    def _reflect(self, turn_id: str, limit_reached: bool) -> None:
        """Decision 0004: the reflector reads the workshop turn back from the
        trace and proposes candidate lessons. It runs after turn_end is written,
        and a failure is logged, never raised: the reply is already stored."""
        try:
            kept = reflector.reflect(self.settings.home, turn_id, limit_reached=limit_reached)
        except Exception:
            log.exception("the reflector failed after workshop turn %s", turn_id)
            return
        if kept:
            log.info("the reflector proposed %d lessons after turn %s", len(kept), turn_id)

    @contextmanager
    def _routed(self, routing):
        """The turn's model: routing's pick when it applies, else the one set.
        Put back after the turn, so a pick never outlives its turn."""
        own = self.settings.model
        if model_router.applies(routing):
            self.settings.model, routing.applied = routing.pick, True
        if routing is not None:
            routing.used, routing.own = self.settings.model or "", own or ""
        self._routing = routing   # the plan turn reads its size's effort (decision 0016)
        try:
            yield
        finally:
            self.settings.model = own
            self._routing = None

    @contextmanager
    def _spoken(self, spoken: bool):
        """Decision 0032: the session asks for a spoken reply for this turn
        only, whichever route builds the prompt."""
        self.session.spoken = spoken
        try:
            yield
        finally:
            self.session.spoken = False

    def _recalled(self, result: LoopResult) -> str:
        """Everything this turn read from memory or saved to it, as text: what
        was read before the loop, what the model's own Shared Memory searches,
        gets and recalls returned, and what save_note saved."""
        reads = {tool_name(self.mcp_bridge, t) for t in MEMORY_READS} - {None}
        outputs = [c["output"] for c in result.tool_calls
                   if c.get("tool") in reads and isinstance(c.get("output"), str)]
        # Spec 018: a fact save_note already saved is memory this turn handled, so
        # consolidation must not extract the same sentence from the chat row again.
        saved = [f"{c['args'].get('subject', '')}: {c['args'].get('content', '')}"
                 for c in result.tool_calls
                 if c.get("tool") == "save_note" and isinstance(c.get("args"), dict)]
        return "\n".join(p for p in (result.recalled, *outputs, *saved) if p)

    def _receipt(self, result: LoopResult, events: list, meta: dict, row_id: int | None) -> None:
        charges = getattr(self.client, "charges", None)   # alfred-platform only
        turn_id = self.tracer.turn_id
        route = plan_route.route_of(self.settings.provider)
        # Decision 0026: the plan turn's cache split, for its API-equivalent estimate
        episode = self._episode
        result.receipt = receipts.build(
            events, turn_id=turn_id, model=meta["model"] or "",
            provider=self.settings.provider, default_model=self.settings.model or "",
            used=len(result.used),
            charges=charges(turn_id) if callable(charges) else None,
            route=route, routing=meta.get("routing"),
            cache=episode.cache_tokens() if episode is not None and route == "plan" else None)
        meta.update(turn_id=turn_id, receipt=result.receipt)
        if row_id is not None:
            self.memory.update_meta(row_id, meta)
        self.tracer.event("receipt", result.receipt)

    def _run_full_turn(self, user_message: str, notify, stream: bool,
                       workshop: bool = False) -> LoopResult:
        """The classic turn: assemble working memory, run THE loop. Extracted
        verbatim so the graph's full_agent node calls the SAME code as the
        flag-off default — loop-as-a-node can never drift from loop-as-default."""
        if workshop and self.settings.provider != plan_route.PROVIDER:
            raise workshop_mode.WorkshopError(
                "Workshop mode runs only on the Claude plan: set ESTATE_PROVIDER=claude-plan.")
        seen: dict = {}

        def _gate(kind, ev):
            if kind == "gate":
                seen["gate"] = ev.get("decision")
        # Spec 009 A: research starts from what the company brain already
        # knows. The searches run here, before the model's first call, and
        # are shown as tool calls; a failed search is skipped, never fatal.
        # Decision 0018: they run before the prompt is built, so the brain's
        # block goes in ahead of the clock.
        known = brain.ReadFirst()
        if self.brain_search is not None and brain.is_research(
                self.memory.skills.match(user_message)):
            # Decision 0044: the gate needs only the message, so its call
            # runs while the searches do; build_system collects it.
            if hasattr(self.memory, "start_gate"):
                self.memory.start_gate(user_message)
            try:
                known = brain.read_first(user_message, self.brain_search, self.brain_get)
                for call in known.calls:
                    notify("tool", call)
            except BaseException:
                # the prompt is never built, so collect the gate here: its
                # call is this turn's, never the next one's
                if hasattr(self.memory, "finish_gate"):
                    self.memory.finish_gate(notify)
                raise
        system = self.session.build_system(user_message, notify=compose(notify, _gate),
                                           brain=known.context,
                                           brain_detail={"pages": known.used},
                                           tools=self.tools)
        # Working memory is a bounded window: only the last N turns (2 rows
        # each) enter the prompt, so context/cost/latency stay flat no matter
        # how long the conversation runs. Older turns live in state.db and
        # come back via the retrieval gate + episodic memory when relevant.
        # Decision 0010: tool outputs older than the last 3 turns become a
        # one-line stub. The call itself stays, so the model knows it acted.
        window = self.settings.history_turns * 2
        messages = (tool_note.clear_old(self.session.history[-window:])
                    + [{"role": "user", "content": user_message}])

        episode = self._episode
        if episode is not None:
            # the brain block as sent, after its cap (decision 0018), so the
            # corpus export finds it in the system prompt
            episode.add_context("shared_memory", next(
                (p["text"] for p in self.session.system_parts
                 if p.get("rule") == "brain.read_first"), ""))
            # Decision 0003: a remembered fact written from someone else's
            # mail is third party in every later turn that reads it
            try:
                foreign = self.memory.foreign_facts() if self.memory is not None else []
            except Exception:
                log.exception("the training record could not read the facts' origins")
                foreign = []
            for n, (origin, line) in enumerate(foreign, start=1):
                episode.add_context(f"memory:{origin}:{n}", line)

        # Dashboard v2: while a turn is recorded, the loop is handed the same
        # client and the same trim steps behind wrappers that note each
        # request and each cut. Every argument still passes through as it is
        # (evals/deterministic/test_manifest_payload_identical.py).
        client, trim_steps = self.client, (reports.shrink_read, trim.shrink_seen)
        # Decision 0016: on the API route an overloaded call is retried twice,
        # then sent one size down. Innermost, so every wrapper sees one call.
        if model_retry.applies(self.settings.provider, workshop=workshop):
            client = model_retry.Resilient(client, notify)
        if (recorder := self._recorder) is not None:
            # the brain's block is one of system_parts (decision 0018)
            recorder.begin_loop(self.session.system_parts, n_history=len(messages) - 1)
            client = recorder.wrap(client)
            trim_steps = (recorder.watch("trim.shrink_read", reports.shrink_read),
                          recorder.watch("trim.shrink_seen", trim.shrink_seen))

        # An enforced charter (docs/interchange.md) whose head matches this turn
        # stands in front of the tools. With none, the loop gets the registry
        # itself and the request is unchanged. The head mirrors what the trace
        # records: skills only when the manifest records skill_match.
        skills = ([s.name for s in self.memory.skills.match(user_message)]
                  if self.memory is not None and self.settings.context_manifest else [])
        # Decision 0005: every write waits in the approval queue. The charter
        # stands in front of the queue, so a refused call is never queued.
        # ESTATE_APPROVALS=0 hands the charter the registry itself.
        # Decision 0010: next to the registry, a result over 6000 characters
        # is saved to a file and the model reads its head.
        # Shared Memory's results stay whole: the harness reads them back.
        spill = results.Spill(self.tools, self.settings.home, self.tracer.turn_id,
                              keep=tuple(tool_name(self.mcp_bridge, t) or ""
                                         for t in (*MEMORY_READS, "memory.remember")))
        # Decision 0015, the Rule of Two: every MCP tool's result is someone
        # else's text, and every one but Shared Memory's reads can send.
        # list_events reads other people's invites once Google is connected.
        mcp_tools = [t.name for t in self.tools._tools.values()
                     if t.description.startswith("[MCP:")]
        memory_reads = {tool_name(self.mcp_bridge, t) for t in MEMORY_READS}
        from estate.tools import google_calendar  # noqa: PLC0415

        asked, shown = send_it.last_exchange(self.session.history)
        gate = (approvals.Gate(spill, self.settings.home, self.tracer.turn_id,
                               extra=(tool_name(self.mcp_bridge, "memory.remember") or "",),
                               notify=notify,
                               origin=lambda: getattr(self.memory, "origin", "") or "",
                               ladder=self.settings.ladder,   # decision 0006, off by default
                               untrusted=[*mcp_tools, *(["list_events"] if google_calendar.is_connected(
                                   self.settings.home) else [])],
                               outbound=[n for n in mcp_tools if n not in memory_reads],
                               # read_page opens the links in this message at once
                               user_message=user_message,
                               conversation=getattr(self, "_conversation", ""),
                               # decision 0263: the reply he just saw, for his "send it"
                               asked=asked, shown=shown)
                if self.settings.approvals else None)
        charter = charter_guard.guard(gate or spill, self.settings.home,
                                      charter_guard.head_of(seen.get("gate"), skills), notify)
        # Decision 0010: the loop guard counts identical calls in front of the
        # charter, and refuses the 5th.
        looped = loop_guard.LoopGuard(charter, notify)
        # Decision 0010: outermost, a call carrying something shaped like a
        # key is refused before it runs and before the approval queue.
        tools = secrets_guard.SecretsGuard(looped, notify)
        # Decision 0016: a token and a time budget, checked between steps. A
        # workshop turn has its own limits and gets none.
        spend = budgets.for_turn(workshop=workshop, notify=notify)

        if self.settings.provider == plan_route.PROVIDER:
            result = self._run_plan_turn(system, messages, tools, notify, stream, workshop, gate,
                                         charter=charter, looped=looped, spend=spend)
        else:
            # The training record keeps each request and response whole. Its
            # wrapper passes every argument on unchanged
            # (evals/deterministic/test_corpus_episode.py).
            if episode is not None:
                episode.begin(system=system, history=messages[:-1], tools=tools.schemas())
                client = episode.wrap(client)
            # The Stop button (estate/runtime/stop.py): every event the loop
            # sends first checks for a stop, and a stop unwinds the loop.
            written: list[str] = []

            def stoppable(kind, ev):
                stop.check()
                if kind == "text":
                    written.append(ev.get("delta", ""))
                elif kind == "tool":
                    written.clear()   # the text before a tool call was not the reply
                notify(kind, ev)
                if spend is not None:
                    spend.observe(kind, ev)
                    spend.check()
            try:
                result = run_loop(
                    client=stop.Guarded(client),
                    model=self.settings.model,
                    system=system,
                    messages=messages,
                    tools=tools,
                    max_iterations=self.settings.max_iterations,
                    max_tokens=self.settings.max_tokens,
                    observer=stoppable,
                    stream=stream,
                    # before each later call, a whole earlier report the model read
                    # is cut to its digest (spec 009 A), and any other long result it
                    # read is cut to its opening (estate/loop/trim.py)
                    trim=trim.chain(*trim_steps),
                )
            except stop.TurnStopped:
                result = LoopResult(reply=stop.reply("".join(written)))
                notify("stopped", {"iterations": 0, "tools": 0})
            except budgets.Spent:
                result = LoopResult(reply=spend.reply("".join(written)),
                                    tool_calls=list(spend.calls), iterations=spend.steps)
                result.budget = spend.tripped
        result.read_first, result.used = known.calls, known.used
        result.recalled = "\n".join(p for p in (self.session.retrieved, known.context) if p)
        return result

    def _run_plan_turn(self, system: str, messages: list[dict], tools, notify,
                       stream: bool, workshop: bool = False,
                       gate: approvals.Gate | None = None, *, charter=None,
                       looped: loop_guard.LoopGuard | None = None,
                       spend: budgets.TurnBudget | None = None) -> LoopResult:
        """The same turn on the Claude subscription (ESTATE_PROVIDER=claude-plan):
        the Claude Agent SDK runs it in place of run_loop, with the prompt,
        the tools, the secrets guard, the charter, the loop guard and the
        approval queue built above (estate/loop/plan_route.py). Each becomes a
        PreToolUse hook, in that order: the first to deny a call answers it."""
        queue = approvals.pre_tool_use(gate, plan_route.tool_name) if gate is not None else None
        hook = approvals.compose(
            secrets_guard.pre_tool_use(tools, plan_route.tool_name)
            if isinstance(tools, secrets_guard.SecretsGuard) else None,
            charter_guard.pre_tool_use(charter, plan_route.tool_name)
            if isinstance(charter, charter_guard.GuardedTools) else None,
            # the loop guard runs the approval queue's hook itself, after it
            # counts, so it knows whether the call will run
            loop_guard.pre_tool_use(looped, plan_route.tool_name, then=queue)
            if looped is not None else queue)
        cwd, builtin, turns, agents = self.settings.home, (), self.settings.max_iterations, None
        if workshop:
            cwd = workshop_mode.root()
            # The self card: what Alfred knows about his own code, built from
            # the workshop copy's rulebook and his confirmed lessons.
            system += (workshop_mode.system_note(cwd) + self_card.note(cwd, self.settings.home)
                       + code_map.note(cwd, self.settings.home))
            hook = workshop_mode.hook(cwd, hook)
            builtin, turns = workshop_mode.TOOLS, workshop_mode.max_turns()
            agents = workshop_mode.AGENTS   # an explorer and a reviewer that only read
        # The training record: Claude Code makes the model calls here, so the
        # episode keeps every message the SDK yields. Its client hands each
        # one on to the plan route unchanged
        # (evals/deterministic/test_corpus_plan.py).
        client = self.client
        if (episode := self._episode) is not None:
            episode.begin(system=system, history=messages[:-1], tools=tools.schemas(),
                          builtin=builtin)
            client = episode.plan_client(client)
        # Decision 0016: when the routing pick answers, its size sets Claude
        # Code's thinking and output budgets for this turn. Never a workshop turn.
        routing = getattr(self, "_routing", None)
        if not workshop and routing is not None and routing.applied:
            env = model_router.effort_env(model_router.effort_size(routing))
            if env:
                client, routing.effort_applied = model_router.EffortClient(client, env), True
        # A workshop turn holds the worktree's lock: a second one is refused.
        # Decision 0016: the budget watches the turn's events, and is polled
        # with the Stop button; a spent budget cancels the query.
        should_stop, watched = stop.requested, notify
        if spend is not None:
            def should_stop():
                return stop.requested() or spend.due()

            def watched(kind, ev):
                notify(kind, ev)
                spend.observe(kind, ev)
        with workshop_mode.claim(cwd) if workshop else nullcontext():
            result = plan_route.run_turn(
                client, model=(workshop_mode.model(self.settings.model) if workshop
                               else self.settings.model), system=system,
                history=messages[:-1], user_message=messages[-1]["content"], tools=tools,
                max_iterations=turns, notify=watched, stream=stream,
                hook=hook, cwd=cwd, builtin=builtin, should_stop=should_stop, agents=agents,
                # decision 0081: a cached system prefix; a workshop turn keeps its layout
                stable=None if workshop else getattr(self.session, "stable_chars", None),
                core=() if workshop else (*CORE_TOOLS, *hinted_tools(messages[-1]["content"])))
        # A query the budget cancelled ends as a stopped turn: say why instead.
        if (spend is not None and spend.tripped and not stop.requested()
                and result.reply.rstrip().endswith(stop.NOTE)):
            result.reply, result.budget = spend.from_stopped(result.reply), spend.tripped
        return result

    def _respond_via_graph(self, user_message: str, notify, stream: bool) -> LoopResult | None:
        """One turn through the triage graph workflow. Returns None whenever
        the graph didn't produce an answer — respond() then falls open to the
        plain loop, so this path can only ever ADD speed, never lose a reply."""
        from estate.graph import run_graph
        from estate.graph.workflows.triage import (
            QUICK_REPLY_PROMPT,
            build_triage_graph,
            classify_message,
            todays_events,
        )

        def quick_reply(state: dict) -> str:
            prompt = QUICK_REPLY_PROMPT.format(calendar=state.get("calendar", ""),
                                               message=state["message"])
            response = metered(self.client, "quick", notify, self._side).messages.create(
                model=self.settings.small_model, max_tokens=600,
                messages=[{"role": "user", "content": prompt}])
            return "".join(b.text for b in response.content if b.type == "text")

        graph = build_triage_graph(
            classify_fn=lambda m: classify_message(
                metered(self.client, "triage", notify, self._side),
                self.settings.small_model, m),
            calendar_fn=lambda: todays_events(self.settings.home),
            quick_fn=quick_reply,
            # the full path is the SAME method the flag-off default runs; the
            # engine's tagged notifier stamps its inner events with node=
            full_fn=lambda state: self._run_full_turn(
                state["message"], state.get("_notify", notify), stream),
        )
        state = run_graph(graph, {"message": user_message}, observer=notify)
        if isinstance(state.get("result"), LoopResult):
            return state["result"]
        if state.get("reply"):
            return LoopResult(reply=state["reply"], tool_calls=[], iterations=1)
        return None  # graph produced nothing → caller falls open to the loop
