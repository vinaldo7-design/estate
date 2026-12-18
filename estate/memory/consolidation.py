"""Consolidation — distilling chats into durable memory, but only sometimes.

The whiteboard's diamond: "only consolidate after N new chats". Running a
summarizer after every message is wasteful and noisy; batching N exchanges
gives the summarizer enough context to extract facts worth keeping.

A cheap model reads the unconsolidated chat log and produces:
  - facts   → semantic memory ("Alex prefers morning meetings")
  - episode → episodic memory ("2026-07-10: planned the Acme demo with Alex")

Spec 006: with Shared Memory connected, every fact it keeps is also sent there
through `remember`, a callable app.py builds from the MCP connection. This
module never sees the transport, so a fake stands in for it in the evals.

Spec 009 B: when the exchanges saved a research report, the report holds the
findings. Consolidation then keeps at most two facts, about the user or their
decisions, and drops any fact whose subject the report is about.

A fact about the assistant's own operating state is never kept: "User's treg
balance is $0.759 USD (759,000 micro)" was kept on 2026-10-05, and so was a
balance "insufficient to complete YouTube research". Balances, credits,
billing, 402s and 429s, rate limits, tool errors and token counts are
transient, and `is_ops_state` drops them whatever the summariser proposed. A fact
about what memory holds or lacks is dropped the same way (`is_memory_state`).

A turn that answered from memory it read (a recall turn) passes that memory
as `recalled`. The answer repeats it, so the summariser would extract it
again and Shared Memory would get a second copy of every finding (2026-10-05:
one "what did we find on Mem0's competitors?" kept five). A proposed fact
whose every name, number and date already appears in what the turn read is
dropped (`restates`). Something new the user says has a name or a number
the memory does not, so it is kept.

Decision 0054: the same reading lists the promises made in the exchanges
(who owes whom what, by when). They go to the `promises` table through
`memory/promises.py`, never into facts, each naming the batch's episode; one
only third-party text said waits for the owner, as such a fact does.

Decision 0087: before a proposed fact is kept, the batch's chat rows are read
again (`ground`). The summariser is asked for the sentence each fact comes
from, and the code checks that a row holds it, or finds the sentence itself.
A fact no row supports is dropped as `ungrounded`. A fact whose sentence is in
a row, but which names a number, an address or a link no row holds, is
corrected to the sentence. What is kept is stored with the sentence, when and
where it was said, who said it, the chat row, and the end date it was given.

Every drop is recorded with the name of the filter that made it (`_Trail`),
so the dashboard's memory ledger can show why a proposed fact was not kept.
The reasons are the fixed strings in `REASONS`: they name code, and no model
is asked to explain itself.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime

import anthropic

from estate.memory import promises, slot_gate, tool_note
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore

SUMMARIZER_PROMPT = """\
You distill a personal assistant's recent conversation into long-term memory.

From the exchanges below, extract:
1. durable facts about the user, their people, projects, or preferences —
   only things worth remembering in a month; skip chit-chat and one-offs.
2. research findings the user looked up or decided on: companies, products,
   markets, prices, launches. Each is a fact whose subject is the company,
   product or market it is about.
3. one episode: what happened in this conversation, in at most three short lines.

Never extract the assistant's own operating state: account balances, credits,
billing or spend, rate limits, tool errors or status codes, token counts, or
how the assistant or its tools work. It changes by the hour and says nothing
about the user.

Extract only what the person said. Never extract from the assistant's replies,
and never extract what the assistant's memory holds or lacks, such as "no
address is stored" or "it could not find X". An answer the assistant gave is
not a fact about the person.

Write each fact's content as one sentence that names its subject, so it reads
on its own. Keep the person's own wording: "I am working at X" is not "works
at X". For each fact give "quote": the exact sentence from the exchanges it
comes from, copied word for word, and "ends": the date the person said it
holds until ("in Singapore until 16 Dec") as YYYY-MM-DD, or "" when none was
said. Set "company_research" to true when these exchanges are research
about a company or market, and false when they are about the user's own life.

Reply with ONLY this JSON:
{{"facts": [{{"subject": "<who/what>", "content": "<one sentence>", "quote": "<the exact sentence it comes from>", "ends": "<YYYY-MM-DD or empty>"}}], "episode": "<at most three short lines>", "company_research": false}}

Exchanges:
{log}"""

# Spec 009 B: added to the prompt when these exchanges saved a research
# report. One research turn used to keep 10 to 19 facts that repeated the
# report saved beside them; the report is where findings live.
REPORT_RULE = """
These exchanges saved a research report, so its findings are already kept,
in the report. Do NOT extract facts about the companies, products or markets
it covers. Keep only facts about the user, their people, or a decision they
made, at most {cap}, and set "company_research" to false.
The report:
{report}"""

# Decision 0054: always added. Promises are kept in their own table
# (memory/promises.py), not as facts.
PROMISE_RULE = """
Also list the promises made in these exchanges: something a person said they
will do for someone. The user promising someone ("I'll send Sam the deck on
Friday"), or someone promising the user, in what the user said or in mail or
messages the assistant read. Never the assistant's own offers. Write "user" for
the person the assistant serves. Today is {today}: write a due date as
YYYY-MM-DD, or "" when none was said. Add them to the JSON as
"promises": [{{"owes": "<who promised>", "to": "<to whom>", "what": "<a few words>", "due": "<YYYY-MM-DD or empty>"}}],
or "promises": [] when there are none."""

# Added to the prompt when the turn answered from memory it read. The
# deterministic `restates` check below is what guarantees the drop; this only
# saves the summariser proposing what would be dropped.
RECALL_RULE = """
These exchanges answered from memory that is already kept, quoted below. Do NOT
extract a fact it already holds, even reworded. Keep only what is new: what
the user said, decided or asked to note.
Memory read this turn:
{recalled}"""

# How much of the recalled memory goes into the prompt. The `restates` check
# reads all of it.
RECALL_PROMPT_CHARS = 6000

# The most loose facts a report turn keeps (spec 009 B), whatever the model
# proposed.
REPORT_TURN_MAX_FACTS = 2


# Spec 006: the Shared Memory project company research is remembered in. The
# one place the name lives; everything else is remembered in scope "global".
COMPANY_PROJECT = "Company brain"

log = logging.getLogger(__name__)

# Why a proposed fact was dropped, by the filter that dropped it. `_Trail`
# attaches one of these to every proposal the consolidation event lists.
REASONS = {
    "shape": "not a fact: the summariser's entry had no subject or no content",
    "ops_state": ("is_ops_state: about the assistant's own operating state "
                  "(a balance, a rate limit, a tool error, a token count)"),
    "memory_state": "is_memory_state: says what memory holds or lacks, not something about the person",
    "about_report": ("_about_report: the report this turn saved names this subject, "
                     "so the finding is already in the report"),
    "restates": ("restates: every name, number and date in it is already in the "
                 "memory this turn read"),
    "ungrounded": "ground: no chat row of the batch says it, so it has no source turn",
    "slot_gate": "slot_gate.keep: scored below the keep minimum",
    "report_cap": (f"a turn that saved a report keeps at most {REPORT_TURN_MAX_FACTS} "
                   "facts (REPORT_TURN_MAX_FACTS)"),
}
PASSED = "passed every filter"


class _Trail:
    """What became of each fact the summariser proposed.

    It only watches: after each filter has run, `step` is shown the survivors
    and marks whatever is gone as dropped by that filter. The filters, their
    order and their results are the lines in `kept_if_due`, untouched."""

    def __init__(self, offered) -> None:
        self._facts = list(offered) if isinstance(offered, list) else []
        self.rows = [{
            "subject": str(f.get("subject") or "") if isinstance(f, dict) else "",
            "content": str(f.get("content") or "") if isinstance(f, dict) else str(f),
            "verdict": "kept", "filter": None, "reason": PASSED,
            "slot_score": None, "fact_id": None,
            # Decision 0020: the write decision (add, update or skip), and
            # the fact an update closed
            "write": None, "replaced": None,
            # Decision 0087: the sentence it came from, who said it, and the
            # summariser's text when the chat rows corrected it
            "quote": None, "said_by": None, "corrected_from": None,
        } for f in self._facts]
        self._live = {id(f): row for f, row in zip(self._facts, self.rows, strict=True)}
        self.ran: list[str] = []  # the filters that ran on this batch, in order

    def step(self, survivors: list, name, ran=None) -> None:
        """`name` is the filter that just ran, or a function of the dropped
        fact when one line holds two filters. `ran` names the filters to
        record as run when `name` alone does not say."""
        self.ran.extend([name] if ran is None else ran)
        alive = {id(f) for f in survivors}
        for fact in self._facts:
            row = self._live.get(id(fact))
            if row is None or id(fact) in alive:
                continue
            which = name(fact) if callable(name) else name
            row.update(verdict="dropped", filter=which, reason=REASONS[which])
            del self._live[id(fact)]

    def scores(self, proposed: list, trace: dict | None) -> None:
        """The slot gate's score for each fact it judged, when it ran."""
        scores = (trace or {}).get("scores")
        if not isinstance(scores, list) or len(scores) != len(proposed):
            return
        for fact, score in zip(proposed, scores, strict=True):
            if row := self._live.get(id(fact)):
                row["slot_score"] = round(score, 2)
                row["slot_min"] = trace.get("minimum")

    def grounded(self, fact: dict, where: dict) -> None:
        """Decision 0087: the source `ground` found for a fact, and the
        correction when the chat rows contradicted the summariser's text."""
        if row := self._live.get(id(fact)):
            row.update(quote=where["quote"], said_by=where["said_by"])
            if where["corrected"]:
                row.update(corrected_from=row["content"], content=where["corrected"])

    def stored(self, fact: dict, fact_id: int | None, write: str = "add",
               replaced: int | None = None) -> None:
        if row := self._live.get(id(fact)):
            row.update(fact_id=fact_id, write=write, replaced=replaced)

    def held(self, fact: dict, pending_id: int | None, replaced_content: str | None) -> None:
        """Decision 0021: a fact that waits for the owner (or, in a dry run,
        any fact): its pending row, and the text of the fact it would replace."""
        if row := self._live.get(id(fact)):
            row.update(pending_id=pending_id, replaced_content=replaced_content)
            if row["write"] in ("quarantine", "contradiction"):
                row["verdict"] = "waiting"


# Decision 0021: when a batch is due. Each user message gets a cheap
# importance score (rules, no model call), and a batch runs once the sum
# reaches IMPORTANCE_THRESHOLD, once the chat went idle for IDLE_MINUTES with
# something worth keeping, or at the backstop of BACKSTOP times the old batch
# size. ESTATE_CONSOLIDATE_TRIGGER=count keeps the old every-N rule.
IMPORTANCE_THRESHOLD = 1.0
IDLE_MINUTES = 30
BACKSTOP = 3
_REMEMBER = re.compile(r"\b(?:remember|note that|don'?t forget|do not forget|keep in mind|from now on)\b",
                       re.IGNORECASE)
_SELF = re.compile(r"\b(?:my|our|i'm|i am|i've|i have|i live|i work|i prefer|i like|i love|i hate|"
                   r"i'll|i will|we're|decided)\b", re.IGNORECASE)


def trigger_mode() -> str:
    return "count" if os.getenv("ESTATE_CONSOLIDATE_TRIGGER", "").strip().lower() == "count" else "importance"


def exchange_importance(text: str) -> float:
    """0 to 1: how likely a user message holds something worth keeping. An
    ask to remember 0.5, a statement about the person 0.3, a number 0.2, and
    0.15 for each name (a capitalised word not opening a sentence), to 0.45."""
    text = str(text or "")
    score = 0.5 * bool(_REMEMBER.search(text)) + 0.3 * bool(_SELF.search(text))
    score += 0.2 * any(c.isdigit() for c in text)
    names = [w for w in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][\w'-]+", text.strip())
             if w not in ("I", "I'm", "I've", "I'll")]
    score += min(0.45, 0.15 * len(names))
    return round(min(1.0, score), 2)


def _minutes_between(earlier: str, later: str) -> float:
    try:
        a, b = (datetime.fromisoformat(str(t).replace("T", " ")[:19]) for t in (earlier, later))
    except (TypeError, ValueError):
        return 0.0
    return (b - a).total_seconds() / 60


def due(rows, every_n: int, trigger: str = "count") -> str:
    """Why this batch of unconsolidated chat rows is due ("count",
    "importance", "idle" or "backstop"), or "" when it is not."""
    exchanges = len(rows) // 2
    if trigger == "now":   # the dry run: whatever is waiting
        return "now" if exchanges else ""
    if trigger == "count":
        return "count" if exchanges >= every_n else ""
    users = [r for r in rows if r["role"] == "user"]
    if not users:
        return ""
    total = sum(exchange_importance(r["content"]) for r in users)
    if total >= IMPORTANCE_THRESHOLD:
        return "importance"
    if exchanges >= every_n * BACKSTOP:
        return "backstop"
    keys = rows[0].keys() if hasattr(rows[0], "keys") else rows[0]
    # Idle: the first message after a 30-minute gap closes the batch before it.
    # Nothing runs on a timer, so a quiet chat waits for its next message.
    if (total > 0 and len(users) >= 2 and "created_at" in keys
            and _minutes_between(users[-2]["created_at"], users[-1]["created_at"]) >= IDLE_MINUTES):
        return "idle"
    return ""


# remember(body, scope) stores one fact in Shared Memory and returns its id
# there (None if the server named none). It raises when the send failed.
Remember = Callable[[str, str], "str | None"]


def consolidate_if_due(
    conn,
    client: anthropic.Anthropic,
    small_model: str,
    every_n: int,
    facts: SqliteFactStore,
    episodes: SqliteEpisodeStore,
    remember: Remember | None = None,
    report: str = "",
    recalled: str = "",
) -> int:
    """Returns how many new facts were written (0 = not due or nothing worth keeping)."""
    return len(kept_if_due(conn, client, small_model, every_n, facts, episodes, remember,
                           report, recalled))


def _send(remember: Remember, content: str, scope: str) -> tuple[bool, str | None]:
    """One fact to Shared Memory. A failure is logged and reported, never raised:
    the turn has already been answered, and the fact is safe in state.db."""
    try:
        return True, remember(content, scope)
    except Exception as exc:
        log.warning("Shared Memory did not take a kept fact (%s); "
                    "it is sent again at the next consolidation", exc)
        return False, None


def batch_origin(rows) -> str:
    """The first source of someone else's mail or messages any chat row of
    the batch lists in its `meta.tools` (decision 0003), or ""."""
    from estate.ops import corpus

    for row in rows:
        try:
            meta = json.loads(row["meta"] or "{}")
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        for call in (meta or {}).get("tools") or []:
            source = corpus.correspondence(str((call or {}).get("tool") or ""))
            if source:
                return source
    return ""


# Decision 0224: the sessions of Fox's queued jobs (fox.job_session). A
# build brief is never something the owner said, so no row of one is read.
QUEUED_JOB_SESSIONS = "fox-job-%"


def pending_rows(conn) -> list:
    """The chat rows consolidation has not read yet, oldest first, leaving
    out every row of a queued Fox job's session, whatever its flag says.
    A row with no session (NULL) is kept: NULL NOT LIKE is NULL in SQL,
    which would drop it silently, so it is let through by name."""
    return conn.execute(
        "SELECT id, role, content, meta, source, created_at FROM chat_log "
        "WHERE consolidated = 0 AND (session_id IS NULL OR session_id NOT LIKE ?) "
        "ORDER BY id", (QUEUED_JOB_SESSIONS,)).fetchall()


def kept_if_due(
    conn,
    client: anthropic.Anthropic,
    small_model: str,
    every_n: int,
    facts: SqliteFactStore,
    episodes: SqliteEpisodeStore,
    remember: Remember | None = None,
    report: str = "",
    recalled: str = "",
    detail: dict | None = None,
    trigger: str = "count",
    dry_run: bool = False,
) -> list[dict]:
    """The facts this consolidation kept, each as {subject, content, project,
    memory_id, sent}. [] when it was not due or nothing was worth keeping.
    `sent` is True when Shared Memory took the fact, False when it did not (the
    fact is kept on this agent and sent again next time), and None when no
    Shared Memory is connected. Only `sent` says whether a send worked:
    `memory_id` is also None when the server took a fact and named no id.

    `report` is the research report this turn saved. A batch whose rows saved
    one earlier (a laptop consolidates every six exchanges) is a report batch
    too, with that report's title and summary, which the chat log keeps.

    `recalled` is the memory this turn read: what the retrieval gate found,
    what research read first, and what the model's own Shared Memory searches
    and gets returned. A proposed fact that only restates it is dropped.

    With `remember`, facts an earlier send failed on go first, then each kept
    fact once. Only the SQLite store records which are still unsent; with
    another store a failed send is logged and not retried. After one failure
    the rest wait too, so a server that is down costs one timeout, not one
    per fact.

    `detail`, when the caller passes a dict, is filled with what the memory
    ledger shows: the chat rows read, every proposed fact with the filter
    that dropped it or the id it was stored under, and the episode. It is
    filled only when a batch was read and parsed, and changes nothing else.

    Decision 0021: `dry_run` runs the summariser and every filter, writes
    nothing (no fact, episode, send or chat_log flag) and returns each
    proposed fact's row with the `write` it would get: add, update, skip,
    quarantine or contradiction. `trigger="now"` runs on any backlog.
    """
    rows = pending_rows(conn)
    why = due(rows, every_n, trigger)   # decision 0021; "count" is every N exchanges
    if not why:
        return []

    if dry_run:
        remember = None
    tracked = remember is not None and isinstance(facts, SqliteFactStore)
    reachable = remember is not None
    if tracked:
        for fact in facts.unsynced():
            reachable, _ = _send(remember, fact["content"], fact["scope"])
            if not reachable:
                break
            facts.mark_synced(fact["id"])

    # tool_note.clip: a row from before tool notes were compact can carry a
    # whole tool output, which the summarizer has no use for
    log = "\n".join(f"{r['role']}: {tool_note.clip(r['content'])}" for r in rows)
    report = "\n\n".join(p for p in (report, *_saved_reports(rows)) if p)
    prompt = SUMMARIZER_PROMPT.format(log=log)
    if report:
        prompt += REPORT_RULE.format(cap=REPORT_TURN_MAX_FACTS, report=report)
    if recalled:
        prompt += RECALL_RULE.format(recalled=recalled[:RECALL_PROMPT_CHARS])
    prompt += PROMISE_RULE.format(today=date.today().isoformat())
    try:
        response = client.messages.create(
            model=small_model,
            # generous budget: reasoning models (Kimi K2.6/K3, ...) spend a
            # thinking block BEFORE the JSON, and this prompt carries the whole
            # unconsolidated log (not one short message like the retrieval
            # gate) — 600 was measured truncating kimi-k2.6 to a thinking-only
            # reply (stop_reason=max_tokens, zero text blocks) on a 40-row backlog.
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in response.content if b.type == "text")
        if "{" not in text:  # a reasoning-only / truncated reply, not a parse error
            return []
        distilled = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except Exception as exc:
        # never lose the log: it stays unconsolidated for next time. Say so,
        # or a summariser that always fails leaves a backlog nobody sees.
        # (`log` in this function is the chat text, hence the full name.)
        logging.getLogger(__name__).warning(
            "consolidation failed (%s: %s); %d chat rows wait for the next try",
            type(exc).__name__, exc, len(rows))
        return []

    trail = _Trail(distilled.get("facts", []))
    proposed = [f for f in distilled.get("facts", [])
                if isinstance(f, dict) and f.get("subject") and f.get("content")]
    trail.step(proposed, "shape")
    # Spec 005: Jev drops what no later answer would need. Off by default, and
    # it fails open, so without ESTATE_SLOT_GATE=jev every proposed fact is kept.
    proposed = [f for f in proposed if not is_ops_state(f) and not is_memory_state(f)]
    trail.step(proposed, lambda f: "ops_state" if is_ops_state(f) else "memory_state",
               ran=["ops_state", "memory_state"])
    if report:
        proposed = [f for f in proposed if not _about_report(f, report)]
        trail.step(proposed, "about_report")
    if recalled:
        proposed = [f for f in proposed if not restates(f, recalled)]
        trail.step(proposed, "restates")
    # Decision 0087: read the chat rows again before keeping anything. A fact
    # no row supports has no source turn and is dropped; one the rows
    # contradict is corrected to the sentence it was quoted from.
    sourced: dict[int, dict] = {}
    for fact in proposed:
        where = ground(fact, rows)
        if where is None:
            continue
        trail.grounded(fact, where)
        if where["corrected"]:
            fact["content"] = where["corrected"]
        sourced[id(fact)] = where
    proposed = [f for f in proposed if id(f) in sourced]
    trail.step(proposed, "ungrounded")
    slot_gate.KEEP_TRACE.clear()
    kept = slot_gate.keep(proposed)
    trail.scores(proposed, slot_gate.KEEP_TRACE)
    # The slot gate is off by default and then judges nothing: it ran only
    # when it left scores behind.
    trail.step(kept, "slot_gate", ran=["slot_gate"] if slot_gate.KEEP_TRACE.get("scores") else [])
    # A model may answer the flag as "true"; anything else, or no flag, is personal.
    research = str(distilled.get("company_research")).lower() == "true"
    if report:
        # What is left is about the person, so it is theirs, not the company's.
        kept, research = kept[:REPORT_TURN_MAX_FACTS], False
        trail.step(kept, "report_cap")
    project = COMPANY_PROJECT if research else None
    scope = f"project:{project}" if project else "global"
    # Decision 0003: a batch with a turn that read someone else's mail marks
    # every fact it keeps, since the summarizer never says which turn a fact
    # came from. Only the SQLite store has the column.
    sqlite_facts = isinstance(facts, SqliteFactStore)
    origin = batch_origin(rows) if sqlite_facts else ""
    marked = {"origin": origin} if origin else {}
    # Decision 0021: the batch's third-party text (mail, the web, GitHub), and
    # what the owner said in it, for the quarantine below
    third = third_party_source(rows) if sqlite_facts else ""
    said = owner_words(rows)
    # Decision 0054: the promises, each marked with the third-party source
    # when only someone else's text says it, as a fact would be
    found = promises.clean(distilled.get("promises"))
    promise_third = third or third_party_source(rows)
    for promise in found:
        promise["origin"] = (promise_third if promise_third
                             and not owner_said({"content": promise["what"]}, said) else "")
    # Decision 0021: the episode is written first, so every fact names it.
    # With no episode from the summariser, one line of the subjects stands in.
    summary = "\n".join(str(distilled.get("episode") or "").strip().splitlines()[:3])
    if not summary and kept:
        summary = "Noted: " + ", ".join(dict.fromkeys(str(f["subject"]) for f in kept))
    if not summary and found:
        summary = "Noted a promise: " + "; ".join(promises.line(p["owes"], p["to"], p["what"])
                                                   for p in found)
    distilled["episode"] = summary
    episode_id = None
    if summary and not dry_run:
        # Decision 0020: at most three lines, the channel and the facts kept
        if isinstance(episodes, SqliteEpisodeStore):
            episode_id = episodes.add(summary, happened_at=date.today().isoformat(),
                                      channel=_channel(rows))
        else:
            episodes.add(summary, happened_at=date.today().isoformat())
    sources = [episode_id] if episode_id is not None else []
    promised = found if dry_run else promises.record(conn, found, episode_id)
    out, episode_facts = [], []
    for fact in kept:
        record = {"subject": fact["subject"], "content": fact["content"],
                  "project": project, "memory_id": None, "sent": None}
        if sqlite_facts:
            plan = facts.decide(fact["subject"], fact["content"])
            # Decision 0087: the sentence, date, place, speaker, chat row and end
            kept_with = _provenance(fact, sourced[id(fact)])
            held = None
            if third and plan["decision"] != "skip" and not owner_said(fact, said):
                # Decision 0021 (MINJA): only someone else's words say this
                held = ("quarantine", {"reason": "third_party", "origin": third})
            elif plan["decision"] == "update" and plan["confirmed"]:
                # Decision 0021: it would replace a fact the owner confirmed
                held = ("contradiction", {"reason": "contradicts", "contradicts": plan["old"],
                                          "origin": origin})
            if held or dry_run:
                write = held[0] if held else plan["decision"]
                pending_id = None if dry_run else facts.hold(
                    fact["subject"], fact["content"], episode_ids=sources, **held[1], **kept_with)
                trail.stored(fact, None, write, plan["old"] if write in ("update", "contradiction") else None)
                trail.held(fact, pending_id, plan.get("old_content"))
                continue
            # Decision 0020: add, update (the old fact is closed) or skip a
            # repeat, which is neither counted nor sent again
            written = facts.write(fact["subject"], fact["content"], source="consolidation",
                                  synced=0 if tracked else 1,
                                  scope=scope if tracked else "global", episode_ids=sources,
                                  **marked, **kept_with)
            trail.stored(fact, written["id"], written["decision"], written["replaced"])
            episode_facts.append(written["id"])
            if written["decision"] == "skip":
                continue
            fact_id = written["id"] if tracked else None
        elif dry_run:
            trail.stored(fact, None)   # another store makes no write decision
            continue
        else:
            fact_id = None
            facts.add(fact["subject"], fact["content"], source="consolidation", **marked)
            trail.stored(fact, None)
        if reachable:
            reachable, record["memory_id"] = _send(remember, fact["content"], scope)
            if reachable and fact_id is not None:
                facts.mark_synced(fact_id)
        if remember is not None:
            # a fact never tried, because an earlier send failed, was not sent
            record["sent"] = reachable
        out.append(record)
    if dry_run:
        if detail is not None:
            detail.update(ran=True, exchanges=len(rows) // 2, trigger=why, proposed=trail.rows,
                          episode=summary, promises=promised)
        return trail.rows
    if episode_id is not None:
        episodes.set_facts(episode_id, episode_facts)

    conn.execute(
        f"UPDATE chat_log SET consolidated = 1 WHERE id IN ({','.join('?' * len(rows))})",
        [r["id"] for r in rows],
    )
    conn.commit()
    if detail is not None:
        detail.update(
            ran=True, row_ids=[r["id"] for r in rows], turn_ids=_turn_ids(rows),
            exchanges=len(rows) // 2, every_n=every_n, trigger=why, proposed=trail.rows,
            filters_run=trail.ran,
            kept_ids=[r["fact_id"] for r in trail.rows
                      if r["verdict"] == "kept" and r["fact_id"] is not None],
            episode=distilled.get("episode") or "", episode_id=episode_id, promises=promised)
    return out


# Decision 0021: the sources whose text is someone else's words, for the
# quarantine: mail and messages (decision 0003), and the spotlighted web and
# GitHub results (decision 0018).
QUARANTINE_SOURCES = ("mail", "messages", "web", "github")
_SPOTLIGHT = re.compile(r"(?:<<<BEGIN DATA from|\[data from) ([^\].>\n]+)")
# the words a spotlight tag names its source with, mapped to a source above
_TAG_SOURCE = {"mail": "mail", "gmail": "mail", "email": "mail", "inbox": "mail",
               "messages": "messages", "imessage": "messages", "whatsapp": "messages", "web": "web", "search": "web", "github": "github"}


def owner_words(rows) -> str:
    """What the owner said in the batch, for owner_said. What he shared from
    his phone is left out (decision 0063): it is someone else's text, and a
    fact lifted from it must not vouch for itself."""
    from estate.gateway import share

    return "\n".join(str(r["content"]) for r in rows
                     if r["role"] == "user" and not share.is_shared(str(r["content"] or "")))


def third_party_source(rows) -> str:
    """The first third-party source the batch read ("mail", "web",
    "github"), from its rows' tool lists or the spotlight tags in the
    assistant's text. A user row is never read for tags: what the owner
    pastes is the owner's. The one exception is what he shared from his
    phone (decision 0063): the share door marks it as someone else's."""
    from estate.gateway import share
    from estate.ops import corpus

    for row in rows:
        if row["role"] == "user" and share.is_shared(str(row["content"] or "")):
            return "shared"
        try:
            meta = json.loads(row["meta"] or "{}") or {}
        except (TypeError, ValueError, IndexError, KeyError):
            meta = {}
        for call in meta.get("tools") or []:
            source = corpus.SOURCES.get(str((call or {}).get("tool") or ""), "")
            if source in QUARANTINE_SOURCES:
                return source
        if row["role"] == "assistant":
            for tag in _SPOTLIGHT.findall(str(row["content"] or "")):
                for word in re.findall(r"[a-z]+", tag.lower()):
                    if word in _TAG_SOURCE:
                        return _TAG_SOURCE[word]
    return ""


# A value the fact names exactly: a number, an address or a link
_VALUE = re.compile(r"\S*\d\S*|\S+@\S+|https?://\S+|www\.\S+", re.IGNORECASE)


def owner_said(fact: dict, said: str) -> bool:
    """True when the owner's own messages in the batch hold every exact value
    the fact names (numbers, email addresses, links) and at least half of its
    words (stop words dropped). A fact only a web page or an email holds
    names things the owner never typed."""
    from estate.memory.semantic.store import words

    content = str(fact.get("content") or "")
    typed = said.lower()
    values = [v.strip(".,;:!?)(\"'").lower() for v in _VALUE.findall(content)]
    if any(v and v not in typed for v in values):
        return False
    key = words(content)
    if not key:
        return True
    return len(key & words(said)) * 2 >= len(key)


# ---- decision 0087: grounding a proposed fact in the chat rows of its batch

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_CALL_CHANNEL = re.compile(r"call|voice", re.IGNORECASE)


def _plain(text) -> str:
    """Text as two sentences are compared: lower case, one space between
    words, straight quote marks, no quote marks or punctuation at the ends."""
    return " ".join(str(text or "").translate(_QUOTE_MARKS).lower().split()).strip(" \"'.,;:!?")


def _sentences(text) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(str(text or "")) if s.strip()]


def _column(row, name: str):
    """One column of a chat row, or None when the row does not have it."""
    try:
        return row[name]
    except (KeyError, IndexError):
        return None


def _values(content: str) -> list[str]:
    """The exact values a fact names: numbers, email addresses and links."""
    found = (v.strip(".,;:!?)(\"'").lower() for v in _VALUE.findall(content))
    return [v for v in found if v]


def ground(fact: dict, rows) -> dict | None:
    """Where in the batch's chat rows a proposed fact comes from, or None when
    no row supports it. Returns {quote, said_at, said_where, said_by,
    source_rows, corrected}. The rules, in order:

      1. the summariser's quote is in a row, word for word, and shares a word
         with the fact. The owner said it when the row is his and the
         sentence holds half the fact's words; a looser reading of his
         sentence is inferred. If the fact names an exact value (a number, an
         address, a link) that no row holds, the rows contradict it, and
         `corrected` is the quoted sentence, to be kept in the fact's place;
      2. one sentence of the owner's says it (`owner_said`);
      3. the owner's rows say it between them: inferred, from the row that
         shares the most words;
      4. another row (the assistant's text, or what the turn read) holds its
         exact values and half its words: inferred.

    `said_where` is "call" or "chat" from the row's channel, or the batch's
    third-party source ("mail", "web") for a row that is not the owner's."""
    from estate.gateway import share
    from estate.memory.semantic.store import words

    content = str(fact.get("content") or "")
    key, values = words(content), _values(content)
    texts = [(row, str(_column(row, "content") or "")) for row in rows]
    owner = [(row, text) for row, text in texts
             if _column(row, "role") == "user" and not share.is_shared(text)]
    theirs = {id(row) for row, _ in owner}
    others = [(row, text) for row, text in texts if id(row) not in theirs]

    def source(row, sentence: str, said_by: str, corrected: str | None = None) -> dict:
        channel = "call" if _CALL_CHANNEL.search(str(_column(row, "source") or "")) else "chat"
        where = channel if id(row) in theirs else (third_party_source(rows) or channel)
        row_id = _column(row, "id")
        return {"quote": sentence, "said_at": str(_column(row, "created_at") or ""),
                "said_where": where, "said_by": said_by,
                "source_rows": [] if row_id is None else [row_id], "corrected": corrected}

    def best_sentence(text: str) -> str:
        scored = [(len(key & words(s)), s) for s in _sentences(text)]
        return max(scored, key=lambda pair: pair[0])[1] if scored else ""

    quoted = _plain(fact.get("quote"))
    if words(quoted):
        for row, text in owner + others:
            if quoted not in _plain(text):
                continue
            sentence = next((s for s in _sentences(text)
                             if quoted in _plain(s) or (words(s) and _plain(s) in quoted)),
                            str(fact.get("quote")).strip())
            # A quote that shares no word with the fact is not its source,
            # whatever the summariser says: the rules below decide instead.
            shared = len(key & (words(sentence) | words(quoted)))
            if not shared:
                continue
            everything = " ".join(t for _, t in texts).lower()
            stray = [v for v in values if v not in everything]
            # He said it when the sentence is his and holds half the fact's
            # words, or is itself what is kept; a looser reading is inferred.
            his = id(row) in theirs and (bool(stray) or shared * 2 >= len(key))
            return source(row, sentence, "owner" if his else "inferred", sentence if stray else None)
    if not key:
        return None
    said_whole = [(len(key & words(s)), row, s) for row, text in owner for s in _sentences(text)
                  if owner_said(fact, s)]
    if said_whole:
        _, row, sentence = max(said_whole, key=lambda found: found[0])
        return source(row, sentence, "owner")
    if owner and owner_said(fact, "\n".join(text for _, text in owner)):
        row, text = max(owner, key=lambda pair: len(key & words(pair[1])))
        if key & words(text):
            return source(row, best_sentence(text), "inferred")
    held = [(len(key & words(text)), row, text) for row, text in others
            if all(v in text.lower() for v in values) and len(key & words(text)) * 2 >= len(key)]
    if held:
        _, row, text = max(held, key=lambda found: found[0])
        return source(row, best_sentence(text), "inferred")
    return None


def _provenance(fact: dict, where: dict) -> dict:
    """What the fact store keeps of a grounded fact: `ground`'s answer without
    the correction, and the end date the summariser read, when it is one."""
    kept = {name: where[name] for name in ("quote", "said_at", "said_where", "said_by", "source_rows")}
    kept["ends_at"] = str(fact.get("ends") or "").strip() or None
    return kept


def _channel(rows) -> str:
    """The channel most of these chat rows came through ('' if none says)."""
    seen = Counter(r["source"] for r in rows if r["source"])
    return seen.most_common(1)[0][0] if seen else ""


def _turn_ids(rows) -> list[str]:
    """The turns these chat rows came from, oldest first. A turn's id is put
    in its assistant row's meta once its receipt is built (app.py), which is
    after consolidation, so the turn running this batch is not in the list:
    the tracer adds it when it writes the event."""
    found = []
    for row in rows:
        try:
            turn_id = (json.loads(row["meta"] or "null") or {}).get("turn_id")
        except (ValueError, TypeError, AttributeError):
            continue
        if turn_id and turn_id not in found:
            found.append(turn_id)
    return found


def _saved_reports(rows) -> list[str]:
    """The title and summary of each report these rows saved (spec 007 C keeps
    them in the assistant row's meta), one text per report."""
    found = []
    for row in rows:
        try:
            saved = (json.loads(row["meta"] or "null") or {}).get("report")
        except (ValueError, TypeError, AttributeError):
            continue
        if isinstance(saved, dict) and saved.get("title"):
            found.append("\n".join([f"# {saved['title']}",
                                     *(f"- {b}" for b in saved.get("summary") or [])]))
    return found


def _about_report(fact: dict, report: str) -> bool:
    """A fact whose subject the report names is a finding, and the report
    already holds it: "Mem0" in a report on mem0's competitors."""
    subject = " ".join(str(fact.get("subject", "")).split())
    if len(subject) < 2:
        return False
    whole_word = r"(?<!\w)" + re.escape(subject) + r"(?!\w)"
    return re.search(whole_word, " ".join(report.split()), re.IGNORECASE) is not None


def _words(text: str) -> set[str]:
    """The words of a text, lowercased, as `restates` compares them: "$10M,"
    is "10m", "Mem0's" is "mem0", and a date like 2026-10-05 stays one word,
    so it never matches a bare 2026. A tool's answer is often JSON, so its
    escaped line breaks and apostrophes are read as the characters they are."""
    text = re.sub(r"\\[nrt]", " ", text).replace("\\u2019", "'").replace("\u2019", "'")
    found = set()
    for word in re.findall(r"[\w$'.,%-]+", text):
        word = word.strip("'.,-").lstrip("$").lower()
        word = word.removesuffix("'s")
        if word:
            found.add(word)
    return found


def restates(fact: dict, recalled: str) -> bool:
    """True when the fact only repeats memory the turn read: it has a number
    or a date, and every name, number and date in it (each word with a
    capital letter or a digit) is already in `recalled`.

    "Zep raised a $2.3M pre-seed round on 2023-12-27." restates a report that
    has Zep, $2.3M and 2023-12-27. "Zep raised again in 2026" does not: 2026
    is new. A fact with no number is never dropped here, however familiar its
    names ("Sean decided to price below Mem0" names two things memory already
    knows), so something new the user says is never lost; RECALL_RULE asks
    the summariser to leave those out instead."""
    content = str(fact.get("content", "")).replace("\u2019", "'")
    key = _words(" ".join(w for w in content.split()
                          if any(c.isupper() or c.isdigit() for c in w)))
    has_number = any(w[0].isdigit() for w in key)   # "10m", "2023-12-27"; not "mem0"
    return has_number and key <= _words(recalled)


# The assistant's own operating state, in a proposed fact. Each pattern is
# narrow on purpose: "work-life balance" and "pays by credit card" are about
# the person and are kept; "balance" counts only beside money or an account.
_MONEYISH = re.compile(r"\$|\busd\b|\bcredits?\b|\bmicro\b|\baccount\b|\bwallet\b|"
                       r"\btop(?:ped)?[- ]?up\b|\binsufficient\b|\btreg\b|\bapi\b", re.IGNORECASE)
_OPS_STATE = re.compile(
    r"\binsufficient\b|"
    r"\b(?:out of|no|remaining|left in)\s+(?:\w+\s+)?credits?\b|\bcredits?\s+(?:left|remaining|balance)\b|"
    r"\d[\d,.]*\s*micro(?:-?usd)?\b|"
    r"\b(?:http|status(?: code)?|error(?: code)?)\s*[45]\d\d\b|"
    r"\b(?:returned|got|hit|with|at)\s+(?:an?\s+)?(?:http\s+)?(?:402|429)\b|"
    r"\brate[- ]limit|\btoo many requests\b|\bquota (?:exceeded|hit|reached|used)\b|"
    r"\b\d[\d,.]*\s*k?\s*(?:input |output |prompt |completion )?tokens\b|"
    r"\b(?:timed out|returned an error|failed with|tool error)\b|"
    r"\b(?:billing|billed|charged|spend|spent)\b.*\b(?:treg|api|platform|alfred|per call|account)\b|"
    r"\b(?:treg|api|platform|alfred)\b.*\b(?:billing|billed|charged)\b|"
    r"\b(?:system prompt|context window|tool calls?)\b",
    re.IGNORECASE)


def is_ops_state(fact: dict) -> bool:
    """True when a proposed fact is about the assistant's own operating state
    (a balance, credits, billing, a 402 or 429, a rate limit, a tool error, a
    token count, how the harness works) rather than about the user. Such a
    fact is stale within the hour, so it is never kept."""
    text = f"{fact.get('subject', '')} {fact.get('content', '')}"
    if re.search(r"\bbalance\b", text, re.IGNORECASE) and _MONEYISH.search(text):
        return True
    return _OPS_STATE.search(text) is not None


# Spec 018: what memory holds or lacks is the assistant's own knowledge state, the
# same kind of sentence as a balance or an error. 2026-10-07: asked for the
# company's address, the agent said it had none, and the summariser kept "The user
# does not have the company's business address stored in memory ...". Each pattern
# needs the word memory beside the storing verb, so "Sean has no passport" and "Sean
# keeps passwords in a notes app" are about the person and stay.
_MEMORY_STATE = re.compile(
    r"\b(?:stored|saved|recorded|kept|held|found|listed)\s+in\s+(?:the\s+)?(?:alfred\s+)?memory\b|"
    r"\b(?:find|locate|located)\b.*\bin\s+(?:the\s+)?(?:alfred\s+)?memory\b|"
    r"\bno\s+(?:record|trace|mention)\s+of\b.*\bmemory\b|"
    r"\bmemory\b.*\bno\s+(?:record|trace|mention)\s+of\b|"
    r"\b(?:alfred\s+)?memory\s+(?:has|holds|contains|lacks)\s+(?:no|nothing)\b",
    re.IGNORECASE)


def render_preview(rows: list[dict], detail: dict, waiting: int, why: str) -> str:
    """The dry run as text: what the next batch would add, change, close,
    skip, hold for the owner, and drop. `why` is what would trigger it."""
    if not waiting:
        return "Nothing is waiting: every exchange is consolidated."
    when = f"due now ({why})" if why else "not due yet"
    lines = [f"Next consolidation: {waiting} exchange(s) waiting, {when}. Nothing below is written.",
             f"Episode: {detail.get('episode') or '(none)'}"]
    for r in rows:
        text = f"[{r['subject']}] {r['content']}"
        write = r.get("write")
        if r["verdict"] == "dropped":
            lines.append(f"  drop ({r['filter']}): {text}")
        elif write == "update":
            lines.append(f"  update: {text}\n    closes fact {r['replaced']}: {r.get('replaced_content')}")
        elif write == "skip":
            lines.append(f"  skip, already said: {text}")
        elif write == "quarantine":
            lines.append(f"  hold for the owner, only third-party text says it: {text}")
        elif write == "contradiction":
            lines.append(f"  ask the owner, it contradicts confirmed fact {r['replaced']} "
                         f"({r.get('replaced_content')}): {text}")
        else:
            lines.append(f"  add: {text}")
        if r["verdict"] != "dropped" and r.get("corrected_from"):
            # Decision 0087: the chat rows did not hold what the summariser wrote
            lines.append(f"    correct: the chat rows say otherwise; the summariser wrote: {r['corrected_from']}")
    if not rows:
        lines.append("  The summariser proposed no facts.")
    return "\n".join(lines)


def main() -> None:
    """`make consolidate-preview`: the next batch, without writing (decision 0021)."""
    from estate.config import load_settings
    from estate.db import connect
    from estate.loop.models import get_client

    settings = load_settings()
    conn = connect(settings.home)
    pending = pending_rows(conn)
    why = due(pending, settings.consolidate_every, trigger_mode())
    detail: dict = {}
    rows = kept_if_due(conn, get_client(settings), settings.small_model, settings.consolidate_every,
                       SqliteFactStore(conn), SqliteEpisodeStore(conn), detail=detail,
                       trigger="now", dry_run=True) if pending else []
    print(render_preview(rows, detail, len(pending) // 2, why))


def is_memory_state(fact: dict) -> bool:
    """True when a proposed fact only describes what memory holds or lacks, such
    as "no address is stored in memory". The assistant said it, not the person,
    and it is stale as soon as the thing is saved."""
    text = f"{fact.get('subject', '')} {fact.get('content', '')}"
    return _MEMORY_STATE.search(text) is not None


if __name__ == "__main__":
    main()
