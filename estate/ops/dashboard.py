"""Dashboard — every pillar on one local page. Zero new dependencies.

    make dashboard        # → http://localhost:7777

One stdlib HTTP server reading the files Alfred already writes:
  loop + harness   traces/*.jsonl   (turns, gate decisions, tool calls, tokens)
  memory           state.db         (facts, episodes, chat log, consolidation)
  tools            state.db + calendar.ics + outbox/
  eval             eval_report.json (written by `make gate`)

The overview mirrors the architecture diagram — every box is clickable and
opens that section's live data. The chat dock is a real gateway: type (or speak)
a message and watch the same harness (gate, loop, tools, memory) that the CLI/
voice/Discord gateways drive light up in the browser as it runs.

The frontend is plain static files (static/index.html + style.css + app.js)
served as-is — no build step, no framework. This file is just the server + API.
Bound to 127.0.0.1 unless ESTATE_DASHBOARD_HOST says otherwise, which warns.
"""

from __future__ import annotations

import functools
import html
import json
import logging
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from estate import services
from estate.config import load_settings
from estate.db import connect
from estate.db import sizes as db_sizes
from estate.gateway import door, share
from estate.integrations import (
    apply_integration,
    apply_provider,
    apply_provider_disabled,
    current_route,
    list_connections,
    list_providers,
    switch_model,
    switch_route,
    test_integration,
)
from estate.key_locations import model_key_locations
from estate.loop import plan_route
from estate.loop.agent import error_text
from estate.loop.models import models_for
from estate.memory import tool_note
from estate.memory.consolidation import IMPORTANCE_THRESHOLD, trigger_mode
from estate.ops import browser_agent, commands, phone
from estate.ops.browser_agent import (
    agent_lock,
    dash_session,
    fox_lock,
    get_agent,
    maybe_rotate_session,
)
from estate.ops.catalog import list_models
from estate.ops.pricing import daily_tokens, price_for, usage_summary
from estate.ops.settings_api import apply_settings, pin_action, settings_info
from estate.ops.tracing import TraceEncodingError, iter_trace_lines
from estate.runtime import (
    agents,
    brief,
    busy,
    fox,
    greeting,
    job_spend,
    jobs,
    peers,
    recipes,
    ship,
    ship_word,
    stop,
    talk_models,
    workshop_offer,
    yard,
)
from estate.runtime import workshop as workshop_mode
from estate.runtime.style import no_em_dashes
from estate.tools import treg

PORT = 7777
# The frontend lives in its own files (static/index.html + style.css + app.js),
# served as-is by this stdlib server — no build step, no framework. Edit those
# to change the UI; edit this file to change the server/API.
STATIC = Path(__file__).resolve().parent / "static"


def chat(message: str) -> dict:
    """One turn, one JSON result — the non-streaming door to the same room.

    The dashboard itself uses /api/chat/stream; this exists for scripts and for
    `curl`. It deliberately does NOT reimplement the turn: it drives chat_stream
    and keeps the final "done" payload, because the two used to be separate
    copies of the same 25 lines and had already drifted (the streaming one
    reported which model answered, this one didn't). One implementation means
    they cannot disagree again.
    """
    final: dict = {}

    def collect_done(kind: str, ev: dict) -> None:
        if kind == "done":
            final.update(ev)

    chat_stream(message, collect_done)
    return final


RESUME_LOST = ("This reply stopped reaching the page, and the server no longer has it "
               "to send again. Reload the page to see it in the conversation.")


def chat_stream(message: str, emit, source: str = "dashboard", key: str = "",
                handle: str = "", spoken: bool = False, resume: bool = False,
                plain: bool = False, agent: str = "", to: str = "") -> None:
    """Run one turn, calling emit(kind, event) for every harness event AS it
    happens — gate decision, tool calls, and the reply text token by token —
    so the browser can show thinking stream in (like the CLI/voice do). Ends
    with a 'done' event carrying the final structured result.

    A leading slash calls a graph workflow BY NAME instead of running a turn.
    Both doors end in the same 'done' event, so the chat renders the answer the
    same way whether the harness routed it or you named the shape yourself.

    Decision 0017: a turn is answered once per message (the same `key`, or the
    same text within 10 seconds, gets the first copy's answer), and a second
    message while a turn runs waits in line and is told its place.

    `spoken=True` is a call turn: the prompt asks for a reply made to be heard
    (decision 0032).

    `resume=True` runs nothing: it waits for the turn `key` started and sends
    that turn's `done`. Safari once stopped passing a live stream on partway
    through a reply (2026-12-08), and the card waited until a reload; the
    chat asks again this way when its stream goes quiet or ends early.

    A typed dashboard message that asks for code work is answered with a
    one-line offer to pass it to Fox (decision 0072), and runs nothing (decision
    0035, estate/runtime/workshop_offer.py). `plain=True` is the offer's No
    button: the message runs as an ordinary turn, not checked again.

    `agent` is who the owner picked: "fox" from Fox's page or a call with
    him (decision 0074). The message's own words can still name Fox or ask to
    be put through, by agents.route.

    `to="all"` is "All four" picked: a greeting sent that way (or one that
    names the team) is answered by Alfred, Fox, Donna and Gordon in turn, each
    `done` carrying its `agent` (decision 0216, estate/runtime/greeting.py)."""
    if resume:
        entry = door.ONCE.find(key)
        if entry is None:
            emit("done", {"error": RESUME_LOST, "resumed": True})
        elif entry["ready"].wait(timeout=900) and entry["done"]:
            emit("done", {**entry["done"], "resumed": True})
        else:
            emit("done", {"error": RESUME_LOST, "resumed": True})
        return
    raw_emit = emit
    final: dict = {}

    def emit(kind, ev):
        # House style on every reply the chat shows, commands included.
        if kind == "done" and isinstance(ev.get("reply"), str):
            ev = {**ev, "reply": no_em_dashes(ev["reply"])}
        if kind == "done":
            final["done"] = ev
        raw_emit(kind, ev)

    # Decisions 0076 and 0248: "ship" ("ship 34", "ship 198 and 197, fox"), or the
    # old "mr", typed or said on a call, approves the PRs it names, or the
    # newest merge card. The whole-message match keeps a call's sentences out.
    if source in ("dashboard", "phone", "voice") and ship.MR.match(message):
        emit("done", {"reply": mr_reply(message), "tools": [], "iterations": 0, "latency_ms": 0,
                      "gate": None})
        return
    # Decisions 0070 and 0074: who answers is a rule in code, the same on every
    # door (estate/runtime/agents.py). A call or a shared text to Fox is a talk
    # turn, with no tools, except that a call's build request or go is filed by
    # code (decision 0153); a typed message to him is a build turn only when it
    # asks for one (fox.is_build_request), else it is talk too (2026-12-11).
    to_fox = talk = False
    everyone = to
    to, text, handover = agents.route(message, picked=agent)
    if handover and not spoken:
        # Only a call is handed over; typed, it is an ordinary message.
        to, text, handover = agents.ALFRED, message, False
    if handover:
        from estate.gateway import call  # noqa: PLC0415

        emit("done", {"reply": call.HANDOVER[to], "transfer": to, "agent": to,
                      "greeting": call.greeting(datetime.now().hour, agent=to),
                      "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if (to == agents.ALFRED and not spoken and greeting.to_team(message, everyone)
            and greeting.can_run(load_settings().provider)):
        _team_greeting(message, emit, source)
        return
    go_job = None
    call_job = False
    if to == agents.FOX and spoken and not share.is_shared(text) and (
            brief.GO.match(text) or fox.is_build_request(message)
            or fox.is_build_request(text)):
        # Decision 0153: filed and answered at once; the build runs from the
        # queue, never on the call. The checks are the typed path's, less the
        # busy bench, since a filed job only waits in line.
        problem = fox.file_problem(text, load_settings().provider)
        if problem is not None:
            emit("done", {"reply": problem, "tools": [], "iterations": 0,
                          "latency_ms": 0, "gate": None, "agent": agents.FOX})
            return
        message, to_fox, call_job = text, True, True
    elif to == agents.FOX:
        talk = (spoken or share.is_shared(text)
                or not (brief.GO.match(text) or fox.is_build_request(message)
                        or fox.is_build_request(text)
                        or (fox_lock.locked() and STATUS_ASK.search(text))))
        if not talk and brief.GO.match(text):
            # Decision 0078: his go confirms the drafted brief, or sends a job
            # whose Done was refused back to the bench.
            # Nothing changes on the board here unless his lane is busy: the
            # job is confirmed in its place in line (`_fox_go_turn`), so a
            # refused start leaves it drafted and no other turn can take it.
            said, text, go_job = fox_go(queue=fox_lock.full())
            if go_job is None or fox_lock.full():
                emit("done", {"reply": said, "tools": [], "iterations": 0,
                              "latency_ms": 0, "gate": None, "agent": agents.FOX})
                return
        if not talk and (fox_lock.full() or (fox_lock.locked() and STATUS_ASK.search(text))):
            # Decision 0075: his build lanes are all busy (0211), so the talk
            # lane answers from the job board, or queues the message as a job.
            emit("done", {"reply": fox_talk(text), "tools": [], "iterations": 0,
                          "latency_ms": 0, "gate": None, "agent": agents.FOX})
            return
        provider = load_settings().provider
        problem = fox.talk_problem(text, provider) if talk else fox.problem(text, provider)
        if problem is not None:
            emit("done", {"reply": problem, "tools": [], "iterations": 0,
                          "latency_ms": 0, "gate": None, "agent": agents.FOX})
            return
        message, to_fox = text, True
    # Decision 0119: Donna and Gordon are talked to by name, like Fox. A few
    # requests are decided by code (peers.act); the rest is a talk turn.
    to_peer = ""
    if to in agents.PEERS:
        problem = (None if peers.act_matches(to, text)
                   else peers.talk_problem(to, text, load_settings().provider))
        if problem is not None:
            emit("done", {"reply": problem, "tools": [], "iterations": 0,
                          "latency_ms": 0, "gate": None, "agent": to})
            return
        message, to_peer = text, to
    # "/pair <code>" is a turn (Alfred.respond answers it), not a command.
    command = (None if to_fox or to_peer or door.PAIR.match(message.strip())
               else commands.parse(message))
    if command is not None and command[0] == RETIRED_COMMAND:
        # Decision 0073: /workshop is retired; Fox is the only builder.
        emit("done", {"reply": RETIRED_WORKSHOP, "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    if command is not None:
        _run_command(command, emit)
        return
    if (source == "dashboard" and not spoken and not plain and not to_fox and not to_peer
          and workshop_offer.asks(message)):
        emit("done", workshop_offer.offer(message))
        return

    live = browser_agent.current()
    session = getattr(getattr(live, "session", None), "session_id", "") or "dashboard"
    first, entry = door.ONCE.claim(session, message, key)
    if not first:
        entry["ready"].wait(timeout=900)
        emit("done", {**(entry["done"] or {"error": "The first copy of this message did not finish."}),
                      "duplicate": True})
        return
    try:
        if call_job:
            # Claimed above, so a repeated call turn files no second job; and
            # out of Fox's line, so filing never waits on a build (0153).
            said, job_id = fox_call(message)
            emit("done", {"reply": said, "tools": [], "iterations": 0, "latency_ms": 0,
                          "gate": None, "agent": agents.FOX,
                          **({"job": job_id} if job_id else {})})
            _fox_next()
            return
        # Fox has his own line, so his turn never waits behind Alfred's (0075).
        with door.LINE.place(f"{session}:fox" if to_fox else f"{session}:{to_peer}" if to_peer
                             else session) as ahead:
            if ahead:
                emit("queued", {"position": ahead, "note": door.queued_note(ahead)})
            if to_fox and go_job is not None:
                _fox_go_turn(go_job, message, emit, source)
            elif to_fox:
                (_fox_talk_turn if talk else _fox_turn)(message, emit, source)
            elif to_peer:
                _peer_turn(to_peer, message, emit, source, spoken)
            else:
                _chat_turn(message, emit, source, handle, spoken)
    finally:
        door.ONCE.finish(entry, final.get("done"))
        if not door.answered(final.get("done")):
            door.ONCE.discard(session, message, key)


RETIRED_COMMAND = "workshop"   # answered, never run (decision 0073)
RETIRED_WORKSHOP = ("The workshop command is retired (decision 0073). Fox builds now: write `/fox` and the job, "
                    "or start a message with \"Fox\".")


STATUS_ASK = re.compile(r"\b(how(?:'s| is| are)? (?:it|things|the build|that) going|status|progress|"
                        r"done yet|finished yet|where are you|how far|how long)\b", re.IGNORECASE)


def fox_talk(text: str) -> str:
    """Fox's talk lane while his build lane is busy (decision 0075): a status
    question is answered from the job board, anything else becomes the next
    job. No model call, so it answers at once and cannot be wrong."""
    conn = connect(load_settings().home)
    try:
        running = jobs.running(conn)
        if STATUS_ASK.search(text) or not text.strip():
            return jobs.status_line(running)
        job_id = jobs.create(conn, text)
        ahead = len(jobs.queued(conn)) - 1
        where = f"after job {running['id']}" if running else "next"
        more = f", with {ahead} ahead of it" if ahead > 0 else ""
        return f"Noted, Mr Nair. That's job {job_id}, queued {where}{more}."
    finally:
        conn.close()


NO_GO = "Nothing is waiting for your go, Mr Nair."


def fox_go(queue: bool = False) -> tuple[str, str, dict | None]:
    """Mr Nair said go to Fox (decision 0078): (what to say when no turn
    starts, the message Fox builds from, the job). The job is the newest
    drafted brief, or failing that the newest job whose Done was refused.
    Nothing is changed unless `queue` is set (his lane is busy): then a
    drafted brief is confirmed and queued, to start when the lane frees."""
    conn = connect(load_settings().home)
    try:
        job = brief.waiting(conn)
        if job is None:
            return NO_GO, "", None
        if job["status"] == jobs.DRAFTED:
            if queue:
                brief.confirm(conn, job["id"])
            return (f"Confirmed, Mr Nair. Job {job['id']} is queued behind the one on the bench.",
                    job["brief"], job)
    finally:
        conn.close()
    return (f"Job {job['id']} waits for the bench, Mr Nair. Say go again when it is free.",
            f"{job['brief']}\n\nYou reported this done and it was refused. {job['reason']}", job)


def fox_call(text: str) -> tuple[str, int | None]:
    """A build request or a go said to Fox on a call (decision 0153): file the
    job, or confirm the drafted brief, and return (the line to speak, the job's
    number). No model call. A job whose Done was refused is left as it is."""
    conn = connect(load_settings().home)
    try:
        confirmed = ""
        if brief.GO.match(text):
            job = brief.waiting(conn)
            if job is None:
                return NO_GO, None
            job_id = job["id"]
            if job["status"] != jobs.DRAFTED:
                refused = (f"Job {job_id} was refused at Done, Mr Nair. Send it back from the chat, "
                           "where you can read why.")
                return refused, job_id
            brief.confirm(conn, job_id)
            confirmed = "Confirmed. "
        else:
            job_id = jobs.create(conn, text)
        running = jobs.running(conn)
        ahead = sum(1 for j in jobs.queued(conn) if j["id"] < job_id)
        if restart_pending():
            when = "after the restart"
        elif running is None and ahead == 0:
            when = "now"
        elif running:
            more = f", with {ahead} ahead of it" if ahead else ""
            when = f"after job {running['id']}{more}"
        else:
            when = f"after the {ahead} ahead of it"
        return f"{confirmed}Job {job_id}, Mr Nair. It starts {when}.", job_id
    finally:
        conn.close()


def _done_refusal(conn, job_id: int, home, repo: Path | None = None) -> str | None:
    """brief.done, and a refusal when the gate itself breaks: a job whose
    checks could not be run is not done. `repo` is the job's own worktree."""
    try:
        return brief.done(conn, job_id, home, repo)
    except Exception as exc:
        log.exception("the Done gate failed on job %s", job_id)
        return f"Done refused: the checks could not be run ({type(exc).__name__})."


def _fox_go_turn(job: dict, message: str, emit, source: str) -> None:
    """Start the job a go named, in its place in line. A drafted brief is
    confirmed here, and Fox builds from the confirmed text. A job another
    turn already took is left alone."""
    conn = connect(load_settings().home)
    try:
        now = jobs.get(conn, job["id"])
        if now["status"] == jobs.DRAFTED:
            message = brief.confirm(conn, job["id"])["brief"]
        elif now["status"] != jobs.NEEDS_YOU:
            emit("done", {"reply": f"Job {job['id']} is already {now['status']}, Mr Nair.",
                          "tools": [], "iterations": 0, "latency_ms": 0, "gate": None,
                          "agent": agents.FOX})
            return
    finally:
        conn.close()
    _fox_turn(message, emit, source, job["id"])


def _gordon_gate(home: Path, job_id: int, repo: Path | None = None) -> None:
    """Gordon checks the PR a Fox turn left in review, on a thread of his own
    so the turn's reply is not held (review_gate.py). Fox's own copy is the
    repository his diff is read from (the job's own worktree, decision 0211).
    A check that sends the job back to Fox starts his next turn at once
    (decision 0247); a failure is logged, and the watchdog tries again."""
    from estate.runtime import review_gate, workshop  # noqa: PLC0415

    def run() -> None:
        try:
            found = review_gate.review_card(home, job_id, repo or workshop.root())
            if found and found.get("sent_back"):
                _fox_next()
        except Exception as exc:   # noqa: BLE001 -- the gate must never take the dashboard down
            logging.getLogger(__name__).warning("Gordon's gate on job %s failed: %s: %s",
                                                job_id, type(exc).__name__, exc)
    threading.Thread(target=run, name=f"gordon-gate-{job_id}", daemon=True).start()


_claim_lock = threading.Lock()   # one claim at a time, so two starts never share a file


def _fox_claim(conn, job_id: int) -> str | None:
    """Take a lane for the job and move it to building (decision 0211), or
    say why it waits. The checks and the move happen under one lock, so two
    jobs started at the same moment never both take the same files."""
    with _claim_lock:
        job = jobs.get(conn, job_id)
        if job["status"] not in (jobs.QUEUED, jobs.NEEDS_YOU):
            return f"Job {job_id} is already {job['status']}."
        why = None
        if restart_pending():
            why = "a restart is pending"
        elif (hit := yard.clash(conn, job)) is not None:
            why = f"job {hit[0]} is changing {hit[1]}"
        elif (spent := yard.day_spent(conn)) >= yard.DAY_TOKENS:
            why = f"today's jobs have spent {spent:,} fresh tokens, the day's ceiling"
        elif not fox_lock.take(job_id):
            why = "every lane is busy"
        if why is not None:
            if job["status"] == jobs.QUEUED:
                jobs.update(conn, job_id, reason=f"{WAITING}{why}")
            return f"Job {job_id} is queued, waiting: {why}."
        if fox_lock.held() == [job_id]:
            stop.clear(stop.FOX)   # a Fox-wide Stop is spent once nothing else runs
        stop.clear_job(job_id)
        jobs.move(conn, job_id, jobs.BUILDING, attempts=1, reason="")
        return None


WAITING = "waiting: "   # the start of a queued job's reason, which the Builds page shows


def _fox_shared_copy(conn, job_id: int, exc: Exception) -> str | None:
    """A job whose own worktree could not be made builds in the shared
    workshop copy, as before decision 0211, but only while no other job runs
    there; otherwise it goes back in the queue. None when it may build."""
    log.warning("job %s has no worktree of its own (%s); it uses the workshop copy", job_id, exc)
    if fox_lock.held() == [job_id]:
        try:
            from estate.runtime import workshop  # noqa: PLC0415

            ship.start_job(workshop.root(), job_id)   # decision 0144, as before
        except Exception as err:   # noqa: BLE001 -- no workshop copy: the job runs as before
            log.warning("job %s stays on its branch: %s", job_id, err)
        return None
    why = "it has no worktree of its own, so it waits for the shared copy"
    jobs.move(conn, job_id, jobs.INTERRUPTED, reason=why)
    jobs.move(conn, job_id, jobs.QUEUED, reason=f"{WAITING}{why}")
    return f"Job {job_id} is queued, waiting: {why}."


def _fox_desk(conn, settings, job_id: int) -> Path:
    """The job's own worktree and branch (decisions 0144 and 0211)."""
    from estate.runtime import workshop  # noqa: PLC0415

    return yard.worktree(conn, workshop.root(), job_id, ship.job_branch(job_id))


def _fox_turn(message: str, emit, source: str, job_id: int | None = None,
              session_id: str = "") -> dict:
    """One Fox build in a lane of his own (decisions 0075 and 0211): a lane
    of the yard, his own worktree, tracer, Stop and budget, and a row on the
    job board that moves from queued to building to in_review (or failed, or
    cancelled). A job that cannot start now stays queued with the reason.
    A failed build is tried once more one model tier up. Returns the job.

    Decision 0224: `session_id` is the chat_log session the turn logs to;
    empty means the dashboard thread, for a message the owner typed."""
    settings = load_settings()
    conn, took = connect(settings.home, check_same_thread=False), False
    try:
        if job_id is None:
            job_id = jobs.create(conn, message)
        if (waits := _fox_claim(conn, job_id)) is not None:
            emit("done", {"reply": waits, "tools": [], "iterations": 0, "latency_ms": 0,
                          "gate": None, "agent": agents.FOX, "job": job_id})
            return jobs.get(conn, job_id)
        took = True
        try:
            return _fox_build(conn, settings, job_id, message, emit, source, session_id)
        finally:
            fox_lock.give_back(job_id)
    finally:
        if took:   # decision 0151: only the turn that ran the job fills its row
            job_spend.store(conn, settings.home, job_id)
        conn.close()
        _fox_next()


def _fox_build(conn, settings, job_id: int, message: str, emit, source: str,
               session_id: str = "") -> dict:
    """The build itself, once the job holds a lane."""
    session_id = session_id or dash_session()
    try:
        root = _fox_desk(conn, settings, job_id)
    except Exception as exc:   # noqa: BLE001 -- no worktree of its own: the shared copy, alone
        if (waits := _fox_shared_copy(conn, job_id, exc)) is not None:
            emit("done", {"reply": waits, "tools": [], "gate": None, "iterations": 0,
                          "latency_ms": 0, "agent": agents.FOX, "job": job_id})
            return jobs.get(conn, job_id)
        root = None
    job = jobs.get(conn, job_id)
    # Decision 0084: at most one recipe that worked before, as guidance
    message += recipes.for_job(settings.home, conn, job)
    if root is not None:
        message += yard.note(conn, job_id, root)
    emit("turn_start", {**door.channel(source), "agent": agents.FOX,
                        "job": job_id, "model": job["model"]})
    budget = yard.Budget()

    def observer(kind, ev):
        if kind == "tool":
            jobs.note_step(conn, job_id)
        budget.add(kind, ev)
        emit(kind, ev)

    def should_stop() -> bool:
        return stop.job_requested(job_id) or budget.spent() is not None

    agent, tracer = get_agent(), browser_agent.fox_tracer(fresh=True)
    model, start, result = job["model"], datetime.now(UTC), None
    while True:
        try:
            result = fox.respond(agent, message, observer=observer, stream=True, tracer=tracer,
                                 model=model, conn=conn, session_id=session_id, job=job_id,
                                 root=root, should_stop=should_stop,
                                 workers=yard.workers_for(len(fox_lock.held())))
            failed = bool(getattr(result, "limit_reached", False))
            why = "it hit the step limit"
        except stop.TurnStopped:
            raise
        except Exception as exc:   # an error, not a stop
            failed, why = True, f"{type(exc).__name__}: {exc}"
        job, again = _fox_verdict(conn, settings, job_id, root, model, result, failed, why,
                                  budget, emit)
        if again is None:
            break
        model = again
    for path in yard.changed(root) if root is not None else ():   # his until it ships
        yard.note_wrote(conn, job_id, path)
    _fox_done(settings, job, result, emit, start)
    return job


def _fox_verdict(conn, settings, job_id, root, model, result, failed, why, budget, emit):
    """Where one attempt leaves the job: (the job, the model to try again on,
    or None when the job has its verdict)."""
    reply = result.reply if result else ""
    spent = budget.spent()
    if spent is not None:   # decision 0211: a budget ends a job, and it is not tried again
        return jobs.move(conn, job_id, jobs.FAILED, reason=f"stopped: {spent}", reply=reply), None
    if stop.job_requested(job_id) or (result is not None and stop.NOTE in result.reply):
        return jobs.move(conn, job_id, jobs.CANCELLED, reason="stopped by Mr Nair", reply=reply), None
    job = jobs.get(conn, job_id)
    up = jobs.step_up(model) if failed else None
    if failed and up and job["attempts"] < 2:
        emit("route", {"note": f"Job {job_id} failed on {model} ({why}); trying once on {up}."})
        conn.execute("UPDATE jobs SET model = ?, attempts = attempts + 1 WHERE id = ?", (up, job_id))
        conn.commit()
        return jobs.get(conn, job_id), up
    if failed:
        return jobs.move(conn, job_id, jobs.FAILED, reason=why, reply=reply), None
    if (refused := _done_refusal(conn, job_id, settings.home, root)) is not None:
        # Decision 0078: a brief's checks must pass before Done
        return jobs.move(conn, job_id, jobs.NEEDS_YOU, reason=refused, reply=reply), None
    jobs.move(conn, job_id, jobs.IN_REVIEW, reply=reply)
    ship.after_turn(settings.home, job_id)
    _gordon_gate(settings.home, job_id, **({"repo": root} if root is not None else {}))
    return jobs.get(conn, job_id), None


def _fox_done(settings, job: dict, result, emit, start) -> None:
    """The job's last word: its retro if it closed, and the reply."""
    job_id = job["id"]
    latency_ms = int((datetime.now(UTC) - start).total_seconds() * 1000)
    if job["status"] in jobs.CLOSED:
        ship.retrospect(settings.home, job_id)
    reply = result.reply if result else f"Job {job_id} failed: {job['reason']}"
    if job["status"] == jobs.NEEDS_YOU:
        reply += f"\n\n{job['reason']} Job {job_id} is not in review. Say go to send it back to the bench."
    elif job["status"] == jobs.FAILED and job["reason"].startswith("stopped: "):
        reply += f"\n\nJob {job_id} {job['reason']}."
    emit("done", {
        "reply": reply, "gate": None, "graph": None, "agent": agents.FOX, "job": job_id,
        "tools": [{"tool": c.get("tool", ""), "args": c.get("args", {}),
                   "output": c.get("output", ""), "status": _tool_status(c.get("output", "")),
                   "summary": (c.get("output") or "").split(". ")[0][:120]}
                  for c in (result.tool_calls if result else [])],
        "iterations": result.iterations if result else 0, "latency_ms": latency_ms,
    })


def restart_pending(home: Path | None = None) -> bool:
    """True while a restart request waits for the supervisor."""
    home = home or load_settings().home
    return (Path(home) / "run" / "restart-request").exists()


def _fox_next() -> list[int]:
    """Start every queued job that may start now, each in the background,
    up to the free lanes (decision 0211). Its events go to the trace and the
    board; nobody is streaming. A job that clashes with a running one on a
    file stays queued with the reason, and a later job that clashes with
    nothing may start first. Returns the ids started.

    A pending restart request holds the queue: the supervisor restarts only
    when no job is running, so starting jobs the moment one ends would put
    the restart off for as long as the queue lasts. After the restart,
    fox_resume() starts the queue again.

    Decision 0224: each job logs to its own session, fox-job-<id>, never to
    the dashboard thread the owner is typing in to Alfred."""
    if fox_lock.full() or restart_pending():
        return []
    try:
        conn = connect(load_settings().home)
        try:
            go, why = yard.startable(conn, fox_lock.free())
            for job_id, said in why.items():
                jobs.update(conn, job_id, reason=f"{WAITING}{said}")
        finally:
            conn.close()
    except Exception:
        log.exception("Fox's queue could not be read")
        return []
    from estate.runtime import review_gate  # noqa: PLC0415

    for job in go:   # a job Gordon sent back starts with his fix brief (decision 0247)
        threading.Thread(target=_fox_turn, args=(review_gate.turn_message(job), lambda kind, ev: None, "dashboard",
                                                 job["id"], fox.job_session(job["id"])),
                         name=f"fox-job-{job['id']}",
                         daemon=True).start()
    return [job["id"] for job in go]


def _settle_ships(tries: int = 40, every: float = 5.0) -> None:
    import time as _time

    for _ in range(tries):
        try:
            ship.settle(load_settings().home, live_repo())
        except Exception:
            log.exception("settling shipped jobs failed")
            return
        _time.sleep(every)


WATCH_EVERY = 60          # seconds between looks at Fox's queue (decision 0193)
STALL_AFTER = 300         # a queue left waiting this long with a lane free is started again


def fox_stalled(conn, lane_busy: bool, restart: bool) -> bool:
    """Whether a queued job could start now and has not: a lane is free
    (`lane_busy` is whether every lane is taken), no restart is pending, and
    the job clashes with no running job on a file and is under the day's
    ceiling (decision 0211). That is the state a dead start thread leaves.
    A job waiting behind another job's files is not a stall."""
    if lane_busy or restart or not jobs.queued(conn):
        return False
    go, _ = yard.startable(conn, max(1, fox_lock.free()))
    return bool(go)


def _gordon_restart(conn) -> list[int]:
    """Start again every Gordon check a restart cut short (decision 0247):
    the card would otherwise sit as checking, out of the owner's sight."""
    from estate.runtime import review_gate  # noqa: PLC0415

    home = load_settings().home
    waiting = review_gate.waiting_checks(home)
    for job_id in waiting:
        _gordon_gate(home, job_id, yard.root_of(conn, job_id))
    return waiting


def _fox_watchdog(every: float = WATCH_EVERY, after: float = STALL_AFTER) -> None:
    """Decision 0193: on 2026-12-11 the thread starting job 30 died on 'Too many
    open files' and nothing tried again for 50 minutes. Look every minute; a
    queue stalled for five is started again, with a line in the log. Since
    decision 0211 it also clears away the worktrees of jobs that closed."""
    since = None
    while True:
        time.sleep(every)
        try:
            conn = connect(load_settings().home)
            try:
                stalled = fox_stalled(conn, fox_lock.full(), restart_pending())
                _fox_sweep(conn)
                _gordon_restart(conn)
            finally:
                conn.close()
        except Exception:   # noqa: BLE001 -- the watchdog itself must not die
            log.exception("fox watchdog could not read the queue")
            continue
        now = time.monotonic()
        if not stalled:
            since = None
        elif since is None:
            since = now
        elif now - since >= after:
            log.warning("Fox's queue sat idle for %d s with a lane free; starting it again",
                        int(now - since))
            since = None
            _fox_next()


def _fox_sweep(conn) -> None:
    """Remove closed jobs' worktrees (decision 0211); never fatal."""
    try:
        gone = yard.sweep(conn, workshop_mode.root())
    except Exception as exc:   # noqa: BLE001 -- no workshop copy, or git refused: try next minute
        log.debug("job worktrees not swept: %s", exc)
        return
    if gone:
        log.info("removed the worktrees of closed jobs %s", gone)


def fox_resume() -> list[int]:
    """At startup: jobs a restart caught mid-build go back on the queue, and
    the queue starts (decision 0075), as many jobs as may run (0211). A job
    caught mid-build finds its own worktree as it was left."""
    conn = connect(load_settings().home)
    try:
        ids = jobs.recover(conn)
        try:   # decision 0224: job rows once written into his thread, moved once
            fox.refile_misfiled(conn)
        except Exception:   # noqa: BLE001 -- a refile must never stop the queue starting
            log.exception("queued-job chat rows could not be refiled")
    finally:
        conn.close()
    _fox_next()
    return ids


def _fox_talk_turn(message: str, emit, source: str) -> None:
    """A talk turn with Fox (decision 0074): a call or a shared text, no
    tools. It is conversation, so it takes Alfred's lane (agent_lock) and
    never waits on a build in Fox's (decision 0075)."""
    with agent_lock:
        stop.clear()
        agent = get_agent()
        start = datetime.now(UTC)
        emit("turn_start", {**door.channel(source), "agent": agents.FOX})
        result = fox.talk(agent, message, observer=emit, stream=True)
        latency_ms = int((datetime.now(UTC) - start).total_seconds() * 1000)
    emit("done", {"reply": result.reply, "gate": None, "graph": None, "agent": agents.FOX,
                  "tools": [], "iterations": result.iterations, "latency_ms": latency_ms})


def _team_greeting(message: str, emit, source: str) -> None:
    """A hello to all four (decision 0216): each agent answers in turn, no tools."""
    def alfred(emit_):
        with agent_lock:
            stop.clear()
            app = get_agent()
            start = datetime.now(UTC)
            emit_("turn_start", {**door.channel(source), "agent": agents.ALFRED})
            result = greeting.alfred_reply(app, message, observer=emit_, stream=True, source=source)
            ms = int((datetime.now(UTC) - start).total_seconds() * 1000)
        emit_("done", {"reply": result.reply, "gate": None, "graph": None, "agent": agents.ALFRED,
                       "tools": [], "iterations": result.iterations, "latency_ms": ms})

    greeting.run(emit, {
        agents.ALFRED: alfred,
        agents.FOX: lambda emit_: _fox_talk_turn(message, emit_, source),
        agents.ORACLE: lambda emit_: _peer_turn(agents.ORACLE, message, emit_, source),
        agents.GORDON: lambda emit_: _peer_turn(agents.GORDON, message, emit_, source)})


def _peer_turn(who: str, message: str, emit, source: str, spoken: bool = False) -> None:
    """One message to Donna or Gordon (decision 0119): an act decided by
    code, else a talk turn with no tools. Conversation, so it takes Alfred's
    lane like a talk with Fox, and never waits on her night run or his checks."""
    with agent_lock:
        stop.clear()
        agent = get_agent()
        start = datetime.now(UTC)
        emit("turn_start", {**door.channel(source), "agent": who})
        result = peers.respond(agent, who, message, observer=emit, stream=True, spoken=spoken)
        latency_ms = int((datetime.now(UTC) - start).total_seconds() * 1000)
    emit("done", {"reply": result.reply, "gate": None, "graph": None, "agent": who,
                  "tools": [], "iterations": result.iterations, "latency_ms": latency_ms})


@contextmanager
def _talk_pick(agent):
    """Alfred's saved talk model for one turn, on the plan route only
    (decision 0158). model_router may still pick per step inside respond."""
    settings = getattr(agent, "settings", None)
    on_plan = getattr(settings, "provider", "") == plan_route.PROVIDER
    home = getattr(settings, "home", None) if on_plan else None
    pick = talk_models.model_for(home, agents.ALFRED, "") if home else ""
    if pick:
        own, settings.model = settings.model, pick
    try:
        yield
    finally:
        if pick:
            settings.model = own


def _chat_turn(message: str, emit, source: str, handle: str = "",
               spoken: bool = False) -> None:
    """One turn of chat_stream, run once its place in line comes up."""
    events: list[dict] = []

    def observer(kind, ev):
        if kind in ("gate", "consolidation", "route", "triage", "slot", "report", "stopped"):
            events.append({"kind": kind, **ev})
        emit(kind, ev)

    with agent_lock:
        # A Stop pressed for an earlier turn must not stop this one.
        stop.clear()
        agent = get_agent()
        maybe_rotate_session(agent)
        start = datetime.now(UTC)
        emit("turn_start", door.channel(source))
        with _talk_pick(agent):
            result = agent.respond(message, observer=observer, stream=True, source=source,
                                   **({"handle": handle} if handle else {}),
                                   **({"spoken": True} if spoken else {}))
            answered_on = getattr(getattr(agent, "settings", None), "model", "")
        latency_ms = int((datetime.now(UTC) - start).total_seconds() * 1000)
    # Alfred may have switched route this turn (switch_route). The next
    # message should run on the new one, so rebuild once the turn is done.
    if _switched(agent):
        _apply_switch(True)

    gate = next((e for e in events if e["kind"] == "gate"), None)
    cons = next((e for e in events if e["kind"] == "consolidation"), None)
    route = next((e for e in events if e["kind"] == "route"), None)
    triage = next((e for e in events if e["kind"] == "triage"), None)
    slot = next((e for e in events if e["kind"] == "slot"), None)
    report = next((e for e in events if e["kind"] == "report"), None)
    quick = bool(route) and route.get("target") == "quick_reply"
    emit("done", {
        "reply": result.reply,
        "gate": {"decision": gate["decision"], "reason": gate.get("reason")} if gate else None,
        "graph": ({"workflow": route.get("workflow", "triage"),
                   "route": "quick" if quick else "full",
                   "reason": (triage or {}).get("reason", "")} if route else None),
        # Spec 009 A: the Shared Memory searches run before a research turn come
        # first, as the cards they were while the turn streamed.
        "tools": [{"tool": c["tool"], "args": c["args"], "output": c["output"],
                   "status": _tool_status(c["output"]),
                   "summary": (c["output"] or "").split(". ")[0][:120],
                   **({"read_first": True} if c.get("read_first") else {})}
                  for c in [*getattr(result, "read_first", []), *result.tool_calls]],
        # ... and what they found: the turn's Used list
        "used": getattr(result, "used", []),
        # decision 0019: the memory facts the prompt held, for the sources line
        "sources": getattr(result, "sources", []),
        "consolidation": ({"new_facts": cons["new_facts"], "kept": cons.get("kept", [])}
                          if cons else None),
        # Spec 005: how many retrieved memories Jev let into the prompt.
        "slot": ({"kept": sum(1 for v in slot["verdicts"] if v["kept"]),
                  "total": len(slot["verdicts"])} if slot else None),
        # Spec 007: the research report this turn saved to Shared Memory, for
        # the chat's card. Also sent as its own `report` event, before this one.
        "report": ({k: v for k, v in report.items() if k != "kind"} if report else None),
        "iterations": result.iterations,
        "latency_ms": latency_ms,
        # which brain answered — shown per card; a quick graph turn was the small model
        "model": agent.settings.small_model if quick else answered_on,
        # Spec 011: the turn's receipt, the same object the chat log keeps in
        # meta.receipt, so a reopened thread draws the same line
        "receipt": getattr(result, "receipt", None),
        # the Stop button ended this turn (estate/runtime/stop.py)
        "stopped": any(e["kind"] == "stopped" for e in events),
    })


# A NAME -> runner table, never a dynamic import of whatever the browser sent.
# "run the workflow the client named" is one careless refactor away from "import
# and call whatever string arrives", so the indirection is a dict on purpose.
def WORKFLOW_RUNNERS() -> dict[str, str]:  # noqa: N802 — reads as a table
    """Discovered, not hand-listed. A hardcoded table and a slash-command list
    are two registries of the same fact, and they drift."""
    return commands.discover()


def graph_stream(payload: dict, emit) -> None:
    """Run a graph workflow, streaming its node events as SSE.

    Only the engine's own events go out — graph_start / node_start / node_end /
    route / graph_end. They already carry `workflow` and `node`, which is all a
    card needs, and they carry no node OUTPUT, so a digest can never leak into
    a frame. It needs no lock of its own: run_graph already
    serialises notify() behind one (engine.py), so events arrive whole.
    """
    name = (payload.get("workflow") or "").strip()
    target = WORKFLOW_RUNNERS().get(name)
    if target is None:
        emit("done", {"error": f"unknown workflow '{name}'"})
        return
    module_name, _, fn_name = target.partition(":")
    try:
        import importlib

        run = getattr(importlib.import_module(module_name), fn_name)
        state = run(observer=lambda kind, ev: emit(kind, ev))
        emit("done", {
            "workflow": name,
            "digest": (state.get("digest") or "")[:4000],
            "draft_path": state.get("draft_path", ""),
            "errors": state.get("errors") or {},
        })
    except Exception as exc:
        # Includes GraphStateCollision, which run_graph raises OUT (unlike node
        # errors) — better shown in the card than dropped on the floor.
        emit("done", {"error": error_text(exc)})


def _run_command(command: tuple[str, str], emit) -> None:
    """Handle `/name` from the chat box.

    The node events go out exactly as the engine emits them, so the topology
    chart animates from the same trace poll that animates a normal turn — a
    named workflow lights the picture as readily as a routed one.
    """
    name, arg = command
    start = datetime.now(UTC)
    if name == "model":
        # /model lists what this route can run; /model <name> switches to it.
        switched, reply = switch_model(arg)
        if error := _apply_switch(switched):
            reply += f" The dashboard could not reload: {error}"
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name == "route":
        # Typing /route api is Vinay's own instruction, so it needs no second yes.
        if not arg:
            reply = (f"You are on the {'Claude plan' if current_route() == 'plan' else 'API'}. "
                     "Type `/route plan` or `/route api` to switch.")
        else:
            switched, reply = switch_route(arg, confirmed=True)
            if error := _apply_switch(switched):
                reply += f" The dashboard could not reload: {error}"
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name == "record":
        # /record off, /record on: the training record's off switch
        # (decision 0003). Written to .env, and to the live agent's settings
        # so the next turn follows it.
        from estate.ops import record_switch

        on, reply = record_switch.switch(arg)
        if on is not None and (live := browser_agent.current()) is not None:
            live.settings.record = on
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name == "connect":
        # Signing in opens YOUR browser and waits for you to click Allow. The
        # dashboard runs on your machine, so it does that in-process: no shell,
        # no terminal. ThreadingHTTPServer keeps the wait to this one request.
        from estate.config import load_settings
        from estate.connect import connect as connect_integration
        from estate.connect import usage as connect_usage

        reply = connect_integration(arg, load_settings().home) if arg else connect_usage()
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name == "spend":
        # Decision 0126: today's tokens by agent and what the newest builds
        # cost, added up from the ledger and the trace. Reads only, no model.
        from estate.config import load_settings
        from estate.runtime import job_spend

        emit("done", {"reply": job_spend.reply(load_settings().home), "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    if name == "inbox":
        # Decision 0007: fetch recent mail read-only, sort it by rules, keep
        # ids and categories in <home>/inbox.db, and reply with the counts.
        from estate.config import load_settings
        from estate.runtime import inbox_sorter

        reply = inbox_sorter.run(load_settings().home)
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name == "nudges":
        # Decision 0008: the unseen nudges the scheduled checks left, then
        # marked seen. Reads <home>/nudges.db only; nothing is sent.
        from estate.config import load_settings
        from estate.runtime import scheduler

        emit("done", {"reply": scheduler.reply(load_settings().home), "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    if name in ("brief", "wrap"):
        # Decision 0122: the morning brief or the evening wrap, made now from
        # the stores. Code writes it, so it costs no tokens. Reads only.
        from estate.config import load_settings
        from estate.runtime import daily

        emit("done", {"reply": daily.reply(name, load_settings().home), "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    if name == "owed":
        # Decision 0061: who is waiting on the owner, oldest first, and the
        # mail he sent with no answer. Reads only; nothing is stored or sent.
        from estate.config import load_settings
        from estate.runtime import owed

        emit("done", {"reply": owed.reply(load_settings().home), "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    if name == "promises":
        # Decision 0054: the open promises, and done, drop or keep one. Reads
        # and changes only Alfred's own state.db; nothing is sent.
        from estate.config import load_settings
        from estate.db import connect
        from estate.memory import promises

        conn = connect(load_settings().home)
        try:
            reply = promises.reply(conn, arg)
        finally:
            conn.close()
        emit("done", {"reply": reply, "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if name in ("graphs", "help", "?"):
        emit("done", {"reply": commands.describe(), "tools": [], "iterations": 0,
                      "latency_ms": 0, "gate": None})
        return
    try:
        state = commands.run(name, emit, arg)
    except Exception as exc:
        emit("done", {"reply": f"`/{name}` failed: {type(exc).__name__}: {exc}",
                      "tools": [], "iterations": 0, "latency_ms": 0, "gate": None})
        return
    if state is None:
        emit("done", {"reply": commands.unknown_reply(name), "tools": [],
                      "iterations": 0, "latency_ms": 0, "gate": None})
        return
    reply = state.get("digest") or "(the workflow produced no text)"
    if state.get("ignored_argument"):
        reply = (f"*`/{name}` takes no input, so \u201c{state['ignored_argument']}\u201d "
                 f"was not used — a fixed shape always fetches the same sources. "
                 f"Ask a normal question to use the loop instead.*\n\n") + reply
    if state.get("draft_path"):
        reply += f"\n\n*saved to `{state['draft_path']}`*"
    for node, err in (state.get("errors") or {}).items():
        reply += f"\n\n*{node}: {err}*"
    emit("done", {
        "reply": reply, "tools": [], "gate": None, "consolidation": None,
        "iterations": 0,
        "latency_ms": int((datetime.now(UTC) - start).total_seconds() * 1000),
        "workflow": name,
    })


def _parse_ts(ts: str):
    try:
        return datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return None


def _tool_status(output: str) -> str:
    """Classify a tool result for the UI: ok / warn / error — from the output
    string alone (tools already report honestly, so trust their words)."""
    low = (output or "").lower()
    if "failed" in low or "timed out" in low or low.startswith("error"):
        return "error"
    if "already exists" in low or "not synced" in low or "skipped" in low:
        return "warn"
    return "ok"


# Notion-backed episodes live across the network, so the client AND the result
# are cached with a short TTL — collect() runs on every dashboard auto-refresh
# and must not round-trip to Notion every few seconds (rate limits + latency).
# The sqlite path is a local query and doesn't need this.
_NOTION_EPISODES_TTL = 30.0   # seconds; the page polls ~every 5s
_notion_lock = threading.Lock()
_notion_store = None                       # built once (its constructor calls Notion)
_notion_episodes: tuple[float, list] | None = None   # (fetched_at, items)


def invalidate_notion_cache() -> None:
    """Forget cached Notion clients/results after connection settings change."""
    global _notion_store, _notion_episodes
    with _notion_lock:
        _notion_store = None
        _notion_episodes = None


def _get_notion_store():
    """The ONE NotionEpisodeStore for the whole dashboard process. Its
    constructor round-trips to Notion (data-source resolution), so it's built
    lazily and cached. Callers must hold _notion_lock."""
    global _notion_store
    if _notion_store is None:
        from estate.memory.episodic.notion_store import NotionEpisodeStore

        _notion_store = NotionEpisodeStore()
    return _notion_store


def _your_file(conn) -> list[dict]:
    """The Memory page's "Your file" tab (decision 0056): read only."""
    from estate.memory.semantic.store import SqliteFactStore
    return SqliteFactStore(conn).file()


def _on_closed_conn(fn):
    """Call `fn(conn)` on a state.db connection that is closed on the way out
    (decision 0246): the page polls collect(), and a WAL connection holds three
    file descriptors until it is closed."""
    @functools.wraps(fn)
    def wrapper() -> dict:
        settings = load_settings()
        settings.ensure_home()
        conn = connect(settings.home)
        try:
            return fn(conn)
        finally:
            conn.close()
    return wrapper


@_on_closed_conn
def collect(conn) -> dict:
    """Everything the page shows, in one JSON blob, on a connection the
    decorator opens and closes."""
    settings = load_settings()
    info = settings_info()
    settings.ensure_home()
    home = settings.home

    def rows(sql: str) -> list[dict]:
        return [dict(r) for r in conn.execute(sql).fetchall()]

    def episodes_payload() -> dict:
        """Episodes from the active backend: sqlite (default) or notion.
        A Notion outage must not take down the whole dashboard payload."""
        if settings.episodic_store != "notion":
            return {
                "source": "sqlite",
                "error": "",
                "items": rows(
                    "SELECT id, happened_at, summary FROM episodes ORDER BY happened_at DESC"
                ),
            }
        try:
            global _notion_episodes
            with _notion_lock:
                store = _get_notion_store()
                if _notion_episodes and time.time() - _notion_episodes[0] < _NOTION_EPISODES_TTL:
                    return {"source": "notion", "error": "", "items": _notion_episodes[1]}
                items = store.list()
                _notion_episodes = (time.time(), items)
                return {"source": "notion", "error": "", "items": items}
        except Exception as exc:
            # Degrade gracefully: never take the payload down, and serve the
            # last good fetch if we have one (an outage shouldn't blank the tab).
            stale = _notion_episodes[1] if _notion_episodes else []
            return {"source": "notion", "error": str(exc), "items": stale}

    episodes_data = episodes_payload()

    # --- traces → turns (group events between turn_start and turn_end)
    # the shared reader, which parses only what was appended since last time
    from estate.ops import observability  # noqa: PLC0415 -- as observability_data imports it
    events, trace_errors, trace_files = observability.read_events(home)
    turns, current, wake_scans = [], None, []
    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            current = {"user_message": ev.get("user_message"), "ts": ev.get("ts"),
                       "gate": None, "llm_calls": [], "tools": [], "reply": None}
        elif kind == "wake_scan":
            wake_scans.append(ev)
        elif current is not None:
            if kind == "gate":
                current["gate"] = ev
            elif kind == "route":
                current["graph"] = {"workflow": ev.get("workflow"),
                                    "route": "quick" if ev.get("target") == "quick_reply" else "full",
                                    "reason": (current.get("graph") or {}).get("reason", "")}
            elif kind == "triage":
                current.setdefault("graph", {})["reason"] = ev.get("reason", "")
            elif kind == "llm":
                current["llm_calls"].append(ev)
            elif kind == "tool":
                current["tools"].append(ev)
            elif kind == "consolidation":
                current["consolidation"] = ev
            elif kind == "turn_end":
                current["reply"] = ev.get("reply")
                current["iterations"] = ev.get("iterations")
                turns.append(current)
                current = None
    if current is not None:  # a turn that never ended = the smoking gun for hangs
        current["reply"] = "TURN NEVER FINISHED — check for a hang after this point"
        current["unfinished"] = True
        turns.append(current)

    # --- derive per-turn latency + dollar cost (the ops numbers humans feel)
    if settings.base_url or settings.provider == "openrouter":
        list_models()  # warm the per-model price cache (5-min cached fetch)
    price_in, price_out = price_for(settings.provider, settings.model or "")
    for t in turns:
        start, end = _parse_ts(t["ts"]), None
        last = t["llm_calls"][-1]["ts"] if t["llm_calls"] else None
        end = _parse_ts(last)
        t["latency_ms"] = int((end - start).total_seconds() * 1000) if start and end else None
        tin = sum(c.get("usage", {}).get("in", 0) for c in t["llm_calls"])
        tout = sum(c.get("usage", {}).get("out", 0) for c in t["llm_calls"])
        t["cost"] = tin / 1e6 * price_in + tout / 1e6 * price_out
        for x in t["tools"]:
            x["status"] = _tool_status(x.get("output", ""))
            x["summary"] = (x.get("output", "") or "").split(". ")[0][:120]

    latencies = sorted(t["latency_ms"] for t in turns if t["latency_ms"] is not None)
    total_cost = sum(t["cost"] for t in turns)

    def pct(p: float) -> int:
        return latencies[min(len(latencies) - 1, int(len(latencies) * p))] if latencies else 0

    from estate.memory import bundled_skill_dirs
    from estate.memory.procedural.loader import SkillLoader

    skills = [{"name": s.name, "description": s.description, "body": s.body,
               "path": str(s.path),
               # relative path (for reveal) + whether it lives in the editable home dir
               "rel": _rel_to_home(s.path, home),
               "editable": str((home / "skills").resolve()) in str(s.path.resolve())}
              for s in SkillLoader([*bundled_skill_dirs(), home / "skills"]).skills]

    eval_report = None
    report_path = home / "eval_report.json"
    if report_path.exists():
        eval_report = json.loads(report_path.read_text(encoding="utf-8"))

    eval_history = []
    hist_path = home / "eval_runs.jsonl"
    if hist_path.exists():
        for line in hist_path.read_text(encoding="utf-8").splitlines()[-20:]:
            try:
                eval_history.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    eval_history.reverse()

    outbox = [{"name": p.name, "text": p.read_text(encoding="utf-8")[:400]}
              for p in sorted((home / "outbox").glob("*.txt"), reverse=True)[:20]]

    # --- state.db introspection: the actual SQLite tables, so the persistence
    # layer is visible (not just its contents). Table names are hard-coded, so
    # the f-string SQL is safe.
    def table_info(name):
        info = conn.execute(f"PRAGMA table_info({name})").fetchall()
        cols = [r["name"] for r in info]
        types = {r["name"]: r["type"] for r in info}
        count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        # up to 200 newest rows so each table has its own scrollable tab
        sample = [dict(r) for r in conn.execute(f"SELECT * FROM {name} ORDER BY rowid DESC LIMIT 200").fetchall()]
        return {"name": name, "columns": cols, "types": types, "count": count, "sample": sample}

    db_path = home / "state.db"
    all_tables = [r["name"] for r in
                  conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
    db_info = {
        "path": str(db_path.resolve()),
        "size": db_path.stat().st_size if db_path.exists() else 0,
        "tables": [table_info(n) for n in ("calendar_events", "facts", "episodes", "chat_log")],
        "fts": [t for t in all_tables if t.endswith("_fts")],
        "all_tables": all_tables,
    }

    # Peek at the shared agent WITHOUT building one — a page load should never
    # pay for an agent nobody has chatted with yet.
    live = browser_agent.current()

    # --- graph workflows: topology straight from the engine (never hand-drawn,
    # so the picture can't drift) + quick/full split from the trace events
    from estate.graph.workflows.gather import gather_topology
    from estate.graph.workflows.triage import triage_topology
    graph_routes = [e.get("target") for e in events if e.get("type") == "route"]
    # The last few completed runs, newest first. Overview needs this because the
    # two workflows are two different JOBS with different triggers — triage runs
    # itself on every message, gather runs when you ask — so "which chart is
    # relevant right now" is a question only the trace can answer. Rendering a
    # fixed workflow there showed triage forever, seconds after a gather ran.
    graph_runs = [{"workflow": e.get("workflow"), "ms": e.get("ms"),
                   "at": e.get("ts"), "steps": e.get("steps"),
                   "path": e.get("path") or [], "error": e.get("error")}
                  for e in events if e.get("type") == "graph_end"][-8:][::-1]

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "home": str(home.resolve()),
        "working": working_now(),   # decision 0027: the overview's loops run only then
        "provider": settings.provider,
        "model": info["model"],
        "stats": {
            "turns": len(turns),
            "tool_calls": sum(len(t["tools"]) for t in turns),
            "tool_errors": sum(1 for t in turns for x in t["tools"] if x["status"] == "error"),
            "gate_skips": sum(1 for t in turns if t["gate"] and t["gate"].get("decision") == "skip"),
            "gate_retrieves": sum(1 for t in turns if t["gate"] and t["gate"].get("decision") == "retrieve"),
            "tokens_in": sum(c.get("usage", {}).get("in", 0) for t in turns for c in t["llm_calls"]),
            "tokens_out": sum(c.get("usage", {}).get("out", 0) for t in turns for c in t["llm_calls"]),
            "cost": round(total_cost, 4),
            "latency_avg": int(sum(latencies) / len(latencies)) if latencies else 0,
            "latency_p95": pct(0.95),
            "trace_files": len(trace_files),
        },
        "turns": turns[::-1][:50],
        "wake_scans": wake_scans[::-1][:25],
        # last raw trace lines, so Ops shows traces inline (no folder needed)
        "trace_tail": [{"type": e.get("type"), "ts": e.get("ts"),
                        "detail": (e.get("user_message") or e.get("decision") or e.get("tool")
                                   or e.get("reply") or "")}
                       for e in events[-18:]][::-1],
        "trace_file": (trace_files[-1] if trace_files else None),
        "trace_errors": trace_errors,
        # Decision 0020: open facts, and the closed ones as their history
        "facts": rows("SELECT id, subject, content, source, created_at FROM facts "
                      "WHERE valid_to IS NULL ORDER BY id DESC"),
        # Decision 0056: the same open facts by topic, with where each came from
        "your_file": _your_file(conn),
        "fact_history": rows("SELECT id, subject, content, COALESCE(valid_from, created_at) "
                             "AS valid_from, valid_to, superseded_by FROM facts "
                             "WHERE valid_to IS NOT NULL ORDER BY id DESC LIMIT 200"),
        "episodes": episodes_data["items"],
        "memory_sizes": db_sizes(conn),   # decision 0020: read only
        # decision 0021: facts that wait for the owner's confirm
        "pending_facts": _pending_facts(conn),
        "episodes_source": episodes_data["source"],
        "episodes_error": episodes_data["error"],
        "soul": (home / "SOUL.md").read_text(encoding="utf-8") if (home / "SOUL.md").exists() else "",
        "you": (home / "YOU.md").read_text(encoding="utf-8") if (home / "YOU.md").exists() else "",
        "chat_pending": conn.execute("SELECT COUNT(*) FROM chat_log WHERE consolidated=0").fetchone()[0],
        "chat_log": rows("SELECT role, content, consolidated, source, session_id, created_at FROM chat_log ORDER BY id DESC LIMIT 80")[::-1],
        "sessions": session_list(conn),
        "current_session": (live.session.session_id if live is not None else dash_session()),
        "consolidate_every": settings.consolidate_every,
        "consolidate_trigger": trigger_mode(),   # decision 0021: "importance" or "count"
        "importance_threshold": IMPORTANCE_THRESHOLD,   # the sum due() waits for
        "calendar": rows('SELECT title, start, "end", attendees, created_at FROM calendar_events ORDER BY start'),
        "outbox": outbox,
        "skills": skills,
        "eval_report": eval_report,
        "eval_history": eval_history,
        "graph": {
            # NOTE: `enabled` gates TRIAGE ONLY — the per-message front door.
            # `estate gather` is a routine you run yourself and ignores this flag
            # entirely, so the UI must not say "off = no graphs run".
            "enabled": settings.graph_workflows,
            "workflows": [triage_topology(), gather_topology()],
            "runs": graph_runs,
            "stats": {"quick": sum(1 for t in graph_routes if t == "quick_reply"),
                      "full": sum(1 for t in graph_routes if t == "full_agent")},
        },
        "db": db_info,
        "settings": info,
        "providers": [asdict(view) for view in list_providers()],
        # Where a model key was looked for, for the setup page (spec 013).
        # Paths and yes-or-no only: no value ever enters this payload.
        "key_locations": model_key_locations(),
        "connections": [asdict(view) for view in list_connections()],
        # MCP servers that sign in on their own page rather than through an
        # .env field (spec 007 E). Files only: no browser, no network.
        "mcp_connections": [treg.card(home)],
        "tools": tools_info(),
        "usage": usage_summary(home),
        # Decision 0022: today's tokens against ESTATE_DAILY_TOKENS, for the
        # overview's stat band.
        "plan_usage": _plan_usage(home),
    }


def _plan_usage(home) -> dict:
    """Decision 0022: today's tokens, or zero when the record cannot be read,
    so a bad line never takes the whole payload down."""
    try:
        return daily_tokens(home)
    except Exception as exc:  # noqa: BLE001 - the overview must still draw
        return {"used": 0, "limit": None, "over": False, "error": str(exc)[:200]}


def observability_data(window: str = "7d") -> dict:
    """The Observability page's data (spec 012, `estate/ops/observability.py`).
    A hosted container runs the `alfred-platform` provider and ships no
    `evals/`, so the Evals page explains where evals run instead, and shows
    the release record its image was built with when ESTATE_RELEASE_FILE names
    one (upstream's hosted tenant image sets it)."""
    from estate.ops import observability

    settings = load_settings()
    settings.ensure_home()
    if settings.base_url or settings.provider == "openrouter":
        list_models()  # warm the per-model price cache, as collect() does
    try:   # the model "Judge this turn" would call: the provider's small model
        judge_model = models_for(settings.provider, settings.model or "", settings.small_model or "")[1]
    except Exception:
        judge_model = ""
    return observability.payload(settings.home, provider=settings.provider,
                                 model=settings.model or "", window=window, judge_model=judge_model,
                                 hosted=settings.provider == "alfred-platform",
                                 release_file=Path(os.environ["ESTATE_RELEASE_FILE"])
                                 if os.environ.get("ESTATE_RELEASE_FILE") else None)


def judge_turn(payload: dict) -> dict:
    """POST /api/turn-evals/judge {turn_id} (spec 015): ask the small model of
    the provider in use whether one stored turn's reply answers its question
    and stays grounded in its tool outputs. The turn is read from this home's
    own traces, so a request cannot supply text to judge. On the hosted free
    tier the call goes through the metering proxy and is charged in credits.
    Answers {"score": <the score event>} or {"error": <sentence>}."""
    from estate.ops import turn_evals

    settings = load_settings()
    settings.ensure_home()
    turn_id = payload.get("turn_id") if isinstance(payload, dict) else None
    try:
        client, model, provider = turn_evals.judge_client(settings)
        return {"score": turn_evals.judge_turn(settings.home, turn_id, client, model, provider)}
    except turn_evals.JudgeRefused as exc:
        return {"error": str(exc)}
    except SystemExit as exc:   # get_client's "no key" and "unknown provider" sentences
        return {"error": str(exc)}


def ledger_data(view: str, query: dict) -> dict:
    """The dashboard v2 read routes (docs/observability-v2.md). Each answers
    from this home's traces, manifests, blobs and memory tables through
    `estate/ops/ledger.py`, and none of them calls a model.

    `view` is the route's last path segment: turn-context, turns, blob,
    memory-ledger, gate-audit, search-audit, cost-blocks or skill-misses."""
    from estate.ops import blobs, ledger

    settings = load_settings()
    settings.ensure_home()
    home, provider, model = settings.home, settings.provider, settings.model or ""

    def arg(name: str, default: str = "") -> str:
        return (query.get(name) or [default])[0]

    if view == "turn-context":
        return ledger.turn_context(home, arg("turn"), provider=provider, model=model)
    if view == "turns":
        return ledger.turn_list(home, provider=provider, model=model)
    if view == "blob":
        body = blobs.get(home, arg("id"))
        if body is None:
            return {"id": arg("id"), "found": False,
                    "error": "This block's text is not in the blob store. It was swept after "
                             "ESTATE_BLOB_RETENTION_DAYS, or the id is not one."}
        return {"id": arg("id"), "found": True, "chars": len(body), "text": body}
    if view == "memory-ledger":
        return ledger.memory_ledger(home, settings.consolidate_every)
    if view == "gate-audit":
        return ledger.gate_audit(home, window=arg("window", "all"))
    if view == "search-audit":
        return ledger.search_audit(home, window=arg("window", "all"))
    if view == "cost-blocks":
        if settings.base_url or provider == "openrouter":
            list_models()  # warm the per-model price cache, as collect() does
        return ledger.cost_blocks(home, provider=provider, window=arg("window", "all"))
    if view == "skill-usage":
        return ledger.skill_usage(home)
    return ledger.skill_misses(home)


def _pending_facts(conn) -> list[dict]:
    """Decision 0021: the facts waiting for the owner, for the Memory page."""
    from estate.memory.semantic.store import SqliteFactStore

    return SqliteFactStore(conn).pending()


def skill_miss_action(payload: dict) -> dict:
    """POST /api/skill-miss {turn_id, skill, flagged}: set or clear one "this
    skill should have fired" flag. The message, score and matched words are
    read from the turn's own skill_match event, never from the request."""
    from estate.ops import ledger

    settings = load_settings()
    settings.ensure_home()
    return ledger.set_skill_miss(settings.home, payload)


def ablation_action(payload: dict) -> dict:
    """POST /api/ablation {turn_id, call_index, block, confirm}: the estimate
    for rerunning one recorded call without one block, and, only with
    `confirm: true`, the rerun itself (`estate/ops/ablation.py`). This is the
    one v2 route that can spend tokens."""
    from estate.ops import ablation

    settings = load_settings()
    settings.ensure_home()
    return ablation.ablate(settings, payload)


def interchange_data(window: str = "7d", compare: bool = False) -> dict:
    """GET /api/interchange: the map of the harness as used (docs/interchange.md,
    `estate/ops/interchange.py`). Stations, lines, fares, charters and the audit
    are derived from this home's traces on every read. It writes nothing, so
    it does not create the home either."""
    from estate.ops import interchange

    settings = load_settings()
    return interchange.payload(settings.home, window=window, flags=interchange.flags_from(settings),
                               provider=settings.provider, model=settings.model or "",
                               compare=compare)


def self_data() -> dict:
    """GET /api/self: the Alfred page (`estate/ops/self_view.py`). The self
    card, lessons, eval runs, build journal, decisions and self-skills, read
    from <home>/self/self.db and docs/decisions/. The card is built from the
    workshop copy when one is set up, as a workshop turn's card is."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    try:
        card_root = workshop_mode.root()
    except workshop_mode.WorkshopError:
        card_root = None
    return self_view.payload(settings.home, card_root=card_root)


def self_news_data() -> dict:
    """GET /api/self/news: the What's new page, the build journal newest first
    (`estate/ops/self_view.py`, decision 0014)."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.whats_new(settings.home)


def self_graph_data() -> dict:
    """GET /api/self/graph: the self-memory cluster on the Graph page. Nodes
    and edges for decisions, lessons, self-skills, the files they name and the
    tests that import those files (`estate/ops/self_view.py`)."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.graph(settings.home)


def self_lesson_confirm(payload: dict) -> dict:
    """POST /api/self/lesson/confirm {id}: a candidate lesson becomes confirmed.
    A click on the page is the owner's own yes."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.lesson_action(settings.home, "confirm", payload)


def self_lesson_retire(payload: dict) -> dict:
    """POST /api/self/lesson/retire {id}: a lesson is retired, and stays so."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.lesson_action(settings.home, "retire", payload)


def self_recipe_confirm(payload: dict) -> dict:
    """POST /api/self/recipe/confirm {id}: a trial recipe becomes proven on
    the owner's word (decision 0084)."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.recipe_action(settings.home, "confirm", payload)


def self_recipe_retire(payload: dict) -> dict:
    """POST /api/self/recipe/retire {id}: a recipe is retired, stays so, and
    is never offered again."""
    from estate.ops import self_view

    settings = load_settings()
    settings.ensure_home()
    return self_view.recipe_action(settings.home, "retire", payload)


def corpus_label(payload: dict) -> dict:
    """POST /api/corpus/label {turn_id, verdict, target?, before?, after?, note?}:
    the owner's verdict on a turn, kept as a label on its episode in the
    training record (`estate/ops/corpus.py`). The chat's two thumb buttons
    send `thumbs_up` and `thumbs_down`; the route takes all six verdicts."""
    from estate.ops import corpus

    settings = load_settings()
    settings.ensure_home()
    try:
        written = corpus.label(
            settings.home, payload.get("turn_id") or "", payload.get("verdict") or "",
            target=payload.get("target") or corpus.REPLY, before=payload.get("before"),
            after=payload.get("after"), note=payload.get("note") or "")
    except corpus.Refused as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "label": written}


def corpus_thumbs() -> dict:
    """GET /api/corpus/thumbs: the latest thumb per turn id, so a reopened
    chat shows which button was pressed. It returns no episode text."""
    from estate.ops import corpus

    return {"thumbs": corpus.thumbs(load_settings().home)}


def promote_turn(turn_id: str) -> dict:
    """POST /api/turns/<id>/promote (decision 0013): keep one traced turn as a
    golden fixture candidate in evals/deterministic/golden/pending/, for the
    owner to keep (move it up one folder) or delete. The same refusals as
    `estate golden save`; a refusal is an answer, never a 500."""
    from estate.ops import golden

    settings = load_settings()
    try:
        path = golden.save(settings.home, turn_id, golden.PENDING_DIR,
                           approvals=bool(getattr(settings, "approvals", True)), candidate=True)
    except golden.Refused as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": str(path)}


def _with_gordon(home, listing: dict) -> dict:
    """Decision 0213: each merge card Gordon blocked carries his plain reason and lines."""
    from estate.runtime import gate_card

    gate_card.annotate(home, listing.get("requests") or [])
    return listing


def approvals_data() -> dict:
    """GET /api/approvals: the queued writes, newest first, and how many wait
    for the owner (decision 0005, `estate/runtime/approvals.py`)."""
    from estate.runtime import approvals, ladder

    settings = load_settings()
    # The ladder acts inside the approval gate, so with approvals off it has
    # nothing to act on and is shown as off.
    return {**_with_gordon(settings.home, approvals.listing(settings.home)), "enabled": settings.approvals,
            "rules": approvals.Store(settings.home).rules(),   # decision 0015; not on the phone
            "ladder": ladder.panel(settings.home, settings.ladder and settings.approvals)}


def inbox_data() -> dict:
    """GET /api/inbox: the sorted copy in <home>/inbox.db, by category, and
    whether Gmail is connected (decision 0007). No mail text is in it."""
    from estate.runtime import inbox_sorter
    from estate.tools import gmail

    home = load_settings().home
    return {**inbox_sorter.listing(home), "connected": gmail.is_connected(home)}


def nudges_data() -> dict:
    """GET /api/nudges: what the scheduled checks found, newest first, and how
    the scheduler is set (decision 0008, `estate/runtime/scheduler.py`)."""
    from estate.runtime import scheduler

    return scheduler.listing(load_settings().home)


FOX_HISTORY_ROWS = 40


def fox_data() -> dict:
    """GET /api/fox and /phone/api/fox: Fox's page (decision 0074). His own
    chats with the owner (chat_log rows with source `fox`, nobody else's),
    newest last, and the state of his voice. state.db is opened read-only."""
    import sqlite3

    from estate.runtime import fox_voice

    home = load_settings().home
    rows, board, db_path = [], [], home / "state.db"
    if db_path.is_file():
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        try:
            rows = conn.execute("SELECT role, content, created_at FROM chat_log WHERE source = ? "
                                "ORDER BY id DESC LIMIT ?", (fox.SOURCE, FOX_HISTORY_ROWS)).fetchall()
            try:   # the job board (decision 0075); absent until his first job
                board = [dict(zip(("id", "brief", "status", "model", "steps", "pr", "updated_at"), r))
                         for r in conn.execute("SELECT id, brief, status, model, steps, pr, updated_at "
                                               "FROM jobs ORDER BY id DESC LIMIT 6")]
            except sqlite3.OperationalError:
                board = []
        finally:
            conn.close()
    try:   # decision 0084: his recipes, each with the joined graph of its runs
        bank = recipes.view(home)
    except Exception:
        log.exception("Fox's recipes could not be read")
        bank = []
    return {"agent": agents.FOX, "recipes": bank,
            "history": [{"role": r[0], "text": tool_note.strip(r[1]) if r[0] == "assistant" else r[1],
                         "at": r[2]} for r in reversed(rows)],
            "jobs": [{**j, "brief": " ".join(j["brief"].split())[:140]} for j in board],
            "voice": fox_voice.status(home)}


def builds_data() -> dict:
    """GET /api/builds: the job board for the Builds page (decision 0079):
    every job, newest first, the count in each status, and the merge cards
    still waiting. state.db is opened read-only."""
    import sqlite3

    from estate.runtime import approvals

    home = load_settings().home
    rows, db_path = [], home / "state.db"
    if db_path.is_file():
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 200")]
        except sqlite3.OperationalError:   # no job yet, so no table yet
            rows = []
        try:                               # decision 0085: each job's slices, under it
            cut = [dict(r) for r in conn.execute("SELECT * FROM slices ORDER BY id")]
        except sqlite3.OperationalError:   # a board made before the build tree
            cut = []
        finally:
            conn.close()
    counts = {status: 0 for status in jobs.WORDS}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        r["slices"] = [s for s in cut if s["job_id"] == r["id"]]
    cards = []
    if (home / "approvals.db").is_file():
        cards = [{"id": r["id"], "pr": r["args"].get("pr"), "title": r["args"].get("title", ""),
                  "review": r["args"].get("review", "pending"), "tests": r["args"].get("tests", {}),
                  "url": r["args"].get("url", "")}
                 for r in approvals.Store(home).all()
                 if r["tool"] == ship.MERGE_TOOL and r["status"] == approvals.PENDING]
    audits = sorted((home / "agents" / "fox" / "audits").glob("*.md"))
    audit = {"name": audits[-1].name, "text": audits[-1].read_text(encoding="utf-8")[:20000]} if audits else None
    return {"jobs": rows, "counts": counts, "words": jobs.WORDS, "cards": cards, "audit": audit}


def estate_data() -> dict:
    """GET /api/estate: the Estate's top bar (decision 0086): each agent's
    state and the model that really served his newest call, from the trace
    and the job board. Read-only."""
    from estate.ops import housekeeping
    from estate.tools import apple

    out = housekeeping.agents_state(load_settings().home, fox_busy=fox_lock.locked())
    out["notices"] = apple.known_prompts()   # decision 0276: a waiting permission prompt
    return out


# When this server process started: the Studio panel's uptime counts from here.
STARTED = datetime.now(UTC)


def command_data() -> dict:
    """GET /api/command: everything the Command page shows (decision 0088):
    the Estate's rooms and where each agent is, what waits for the owner,
    tokens and cost, the channel, and the right column. Read-only; a panel
    whose source cannot be read is null, and the page hides it."""
    from estate.gateway import hearing
    from estate.ops import command

    home = load_settings().home
    stt = None   # decision 0159: name speech to text only while it is loaded; never load it here
    if _parakeet is not None:
        stt = os.getenv("ESTATE_PARAKEET_MODEL", "").strip() or hearing.PARAKEET_MODEL
    data = command.payload(home, fox_busy=fox_lock.locked(), started=STARTED, stt=stt)
    try:   # decision 0158: who talks on what
        data["talk"] = talk_models.payload(home)
    except Exception:
        log.exception("the talk models could not be read")
        data["talk"] = None
    return data


def logbook_data(turn_id: str = "") -> dict:
    """GET /api/logbook[?turn=<id>]: everything the Traces page shows (decision
    0089): today's logbook, the loops and the context of one turn (the newest
    of today when no id is given), and the day's numbers. Read-only; a panel
    whose source cannot be read is null, and the page hides it."""
    from estate.ops import logbook

    return logbook.payload(load_settings().home, turn_id=turn_id)


def estate_log_data(agent: str = "", kind: str = "") -> dict:
    """GET /api/estate-log[?agent=<a>&kind=<k>]: the Estate log page (decision
    0215), the owner's view, newest first. A filter value that is not a known
    agent or kind is ignored. It first pulls any new Gordon verdicts into the
    log (idempotent, local); otherwise it only reads."""
    from estate.runtime import estate_log

    home = load_settings().home
    try:
        estate_log.import_checks(home)
    except Exception:  # noqa: BLE001 -- a failed pull never hides the page
        pass
    return estate_log.rows_for_view(
        home,
        agent=agent if agent in estate_log.AGENTS else None,
        kind=kind if kind in estate_log.KINDS else None)


def buildboard_data(job_id: str = "") -> dict:
    """GET /api/buildboard[?job=<id>]: everything the Estate's Builds page
    shows (decision 0090): the job board by group, the week, the builders and
    one job (the one that most needs a look when no id is given). Read-only; a
    panel whose source cannot be read is null, and the page hides it."""
    from estate.ops import buildboard

    return buildboard.payload(load_settings().home, job_id=job_id or None)


def wiring_data() -> dict:
    """GET /api/wiring: everything the Estate's Graph page shows (decision
    0091): today's flow, the memory check's split, the counts on the lines,
    each store's count and memory health. Read-only; a panel whose source
    cannot be read is null, and the page hides it."""
    from estate.ops import wiring

    return wiring.payload(load_settings().home)


def rooms_data() -> dict:
    """GET /api/rooms: everything the Estate's Overview page shows (decision
    0091): the 13 rooms with who is in each, their visits and time today, the
    estate the large canvas draws and the day's figures. Read-only; a panel
    whose source cannot be read is null, and the page hides it."""
    from estate.ops import rooms

    return rooms.payload(load_settings().home, fox_busy=fox_lock.locked(), started=STARTED)


def centre_data(room: str, query: dict | None = None) -> dict:
    """GET /api/centre/<room>: a room's command centre (decision 0200)."""
    from estate.ops import centre

    return centre.payload(load_settings().home, room, query or {})


def indepth_data(room: str, pick: str = "") -> dict:
    """GET /api/indepth/<room>: the frame of one room's in-depth page (decision
    0145): its seven sections, the picker and the list of what is not
    recorded. The Precinct's and the Wing's sections are read from what the
    Estate keeps, read-only, and `pick` chooses the review or inspection
    (decision 0146) or the job (decision 0154) it describes. The other rooms
    hold null throughout, and the page says "not recorded". An unknown room
    raises KeyError."""
    from estate.ops import indepth

    return indepth.payload(load_settings().home, room, pick)


def memorybook_data(store: str = "", q: str = "", entry: str = "") -> dict:
    """GET /api/memorybook[?store=<key>&q=<text>&entry=<id>]: everything the
    Estate's Memory page shows (decision 0092): the strongroom and Fox's reference
    room store by store, the entries of the picked store, one entry with its
    original words, the newest sorting and what waits for the owner's word.
    Read-only; a panel whose source cannot be read is null, and the page hides
    it."""
    from estate.ops import memorybook

    return memorybook.payload(load_settings().home, store=store or None, q=q, entry=entry or None)


def switchboard_data() -> dict:
    """GET /api/switchboard: everything the Estate's Settings page shows
    (decision 0093): recent changes, records, the models table, paid by, what
    they may do, voices, services, phone and who is running now. Read-only; a
    panel whose source cannot be read is null, and the page hides it."""
    from estate.ops import switchboard

    return switchboard.payload(load_settings().home, fox_busy=fox_lock.locked(),
                               alfred_busy=agent_lock.locked())


# Decision 0093: the routes whose successful write is a settings change, each
# with the sentence the Settings page lists for it. The sentence is built from
# the route's own arguments, never from message text.
BEHAVIOUR_SWITCHES = (("experimental", "experimental tools"), ("graph_workflows", "graph workflows"))


def setting_change(path: str, payload: dict) -> str | None:
    """One line for the change list, or None when `path` changes no setting."""
    if path == "/api/ladder":
        return f"What they may do: {payload.get('klass')} moved to {payload.get('rung')}"
    if path == "/api/route":
        return f"Paid by: switched to {payload.get('route')}"
    if path == "/api/pin":
        return f"Models: {payload.get('action')} {payload.get('provider')}:{payload.get('model')}"
    if path == "/api/settings":
        turned = [f"{label} turned {'on' if str(payload[field]).strip() else 'off'}"
                  for field, label in BEHAVIOUR_SWITCHES if payload.get(field) is not None]
        return "Behaviour: " + ", ".join(turned) if turned else None
    if path == "/api/talk-model":
        who = agents.DISPLAY.get(payload.get("agent"), payload.get("agent"))
        return f"Models: {who} talks on {payload.get('model') or 'the default'}"
    return None


def note_setting(path: str, payload: dict, out) -> None:
    """After a POST: when it changed a setting and the route said ok, add the
    change to the home's list. Never raises: the write it records has already
    happened, and a list that cannot be written must not turn it into an error."""
    try:
        what = setting_change(path, payload)
        if what is None or not (isinstance(out, dict) and out.get("ok")):
            return
        from estate.ops import switchboard

        switchboard.note_change(load_settings().home, what)
    except Exception:
        pass


def noting(path: str, action):
    """`action`, the handler of the POST route `path`, with its successful
    change added to the change list. The path is given as a literal where the
    routes are listed, so the route pins still see every route."""
    def run(payload: dict):
        out = action(payload)
        note_setting(path, payload, out)
        return out
    return run


def talk_model_action(payload: dict) -> dict:
    """POST /api/talk-model {agent, model}: the model one agent talks on; an
    empty model clears the pick (decision 0158). A saved pick is listed as a
    change; a refusal comes back as {ok: false, error}."""
    home = load_settings().home
    try:
        talk_models.save(home, payload.get("agent"), payload.get("model"))
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    out = {"ok": True, "talk": talk_models.payload(home)}
    note_setting("/api/talk-model", payload, out)
    return out


def fox_voice_action(payload: dict) -> dict:
    """POST /api/fox/voice {do: variants | ab | pick, pick: A | B}: make the
    two reference variants, make the blind A/B, or keep the one the owner
    picked by ear (decision 0074). A refusal comes back as {ok: false, error}."""
    import subprocess

    from estate.runtime import fox_voice

    home, do = load_settings().home, str(payload.get("do") or "")
    try:
        if do == "variants":
            words = fox_voice.make_variants(home, lambda wav: transcribe_audio(wav).get("text", ""))
            return {"ok": True, "variants": words}
        if do == "ab":
            return {"ok": True, "made": fox_voice.make_ab(home, os.environ)}
        if do == "pick":
            return {"ok": True, "variant": fox_voice.pick(home, str(payload.get("pick") or ""))}
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "Say variants, ab or pick."}


def fox_ab_audio(letter: str) -> bytes | None:
    """GET /api/fox/voice/a or /b: one side of the blind A/B, or None."""
    from estate.runtime import fox_voice

    path = fox_voice.ab_folder(load_settings().home) / f"{letter}.wav"
    return path.read_bytes() if letter in fox_voice.LETTERS and path.is_file() else None


def peer_voice_status(agent: str) -> dict:
    """GET /api/voice/oracle or /gordon: what the voice block shows (decision 0157)."""
    from estate.runtime import fox_voice

    return fox_voice.peer_status(load_settings().home, agent)


def peer_voice_ref(agent: str) -> bytes | None:
    """GET /api/voice/oracle/ref or /gordon/ref: the reference clip, or None."""
    from estate.runtime import fox_voice

    if agent not in fox_voice.SPEAKERS:
        return None
    path = fox_voice.folder(load_settings().home, agent) / "ref.wav"
    return path.read_bytes() if path.is_file() else None


def peer_voice_consent(payload: dict) -> dict:
    """POST /api/voice/consent {agent}: the owner's click on his own dashboard,
    which alone writes the consent marker (decision 0157). A refusal comes back
    as {ok: false, error}."""
    from estate.runtime import fox_voice

    home, agent = load_settings().home, str(payload.get("agent") or "")
    try:
        fox_voice.consent(home, agent, by_owner=True)
        return {"ok": True, **fox_voice.peer_status(home, agent)}
    except (ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}


def people_data() -> dict:
    """GET /api/people: one card per person from the facts and the promises
    ledger (decision 0055, `estate/memory/people.py`). state.db is opened
    read-only, and a missing one is not created."""
    import sqlite3

    from estate.memory import people
    from estate.runtime import selfmem

    db_path = load_settings().home / "state.db"
    if not db_path.is_file():
        return {"people": [], "counts": {"people": 0, "facts": 0, "open_promises": 0}}
    global _OWNER_NAMES
    if _OWNER_NAMES is None:        # git's user.name, read once, not on every poll
        _OWNER_NAMES = selfmem._git_owner()
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            return people.book(conn, owner=_OWNER_NAMES)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"error": f"state.db could not be read: {exc}"}


_OWNER_NAMES: tuple[str, ...] | None = None


def workshop_stats_data() -> dict:
    """GET /api/workshop-stats: each workshop turn's steps, minutes and eval
    runs, read from the trace (decision 0022, `estate/ops/workshop_stats.py`)."""
    from estate.ops import workshop_stats

    return workshop_stats.payload(load_settings().home)


def nudges_seen(payload: dict) -> dict:
    """POST /api/nudges/seen {ids}: mark the nudges the page showed as seen, so
    the rail count clears. One added since the page drew stays unseen."""
    from estate.runtime import scheduler

    ids = payload.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return {"ok": False, "error": "Send the ids to mark, as a list of numbers."}
    return {"ok": True, "marked": scheduler.Nudges(load_settings().home).mark_seen(ids)}


def scheduler_respond(message: str) -> str:
    """An ask check's turn (decision 0008). The scheduler calls this only while
    it holds agent_lock. It runs in its own `scheduler` chat thread, and the
    owner's thread is switched back afterwards, even when the turn fails. The
    reply is a nudge, so it gets the house style a chat reply gets."""
    from estate.runtime import style

    agent = get_agent()
    before = agent.session.session_id
    agent.session.switch("scheduler")
    try:
        return style.no_em_dashes(agent.respond(message, source="scheduler").reply)
    finally:
        agent.session.switch(before)


def ladder_action(payload: dict) -> dict:
    """POST /api/ladder {klass, rung}: the owner moves one class of write
    (decision 0006). Earned only once proposed, never for a capped class."""
    from estate.runtime import approvals, ladder

    settings = load_settings()
    if not settings.ladder:
        return {"ok": False, "error": "The permission ladder is off. Set ESTATE_LADDER=1 to use it."}
    if not settings.approvals:
        return {"ok": False, "error": "Approvals are off (ESTATE_APPROVALS=0), so writes run at once "
                                      "and the ladder has nothing to act on."}
    try:
        ladder.set_rung(settings.home, str(payload.get("klass") or ""), str(payload.get("rung") or ""))
    except approvals.Refused as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "ladder": ladder.panel(settings.home, True)}


def approval_rules_action(payload: dict) -> dict:
    """POST /api/approval-rules {op: add, tool, pattern, action} or {op:
    remove, id}: the owner's policy rules in front of the queue (decision
    0015). Returns the rules as they now stand."""
    from estate.runtime import approvals

    store = approvals.Store(load_settings().home)
    try:
        if payload.get("op") == "remove":
            if not store.remove_rule(int(payload.get("id") or 0)):
                return {"ok": False, "error": "There is no such rule."}
        elif payload.get("op") == "add":
            store.add_rule(payload.get("tool"), payload.get("pattern"), payload.get("action"))
        else:
            return {"ok": False, "error": "Use op add or remove."}
    except (approvals.Refused, ValueError, TypeError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "rules": store.rules()}


def live_repo() -> Path:
    """The checkout the dashboard runs from, which a merge fast-forwards."""
    return Path(os.getenv("ESTATE_LIVE_REPO") or Path(__file__).resolve().parents[2]).expanduser()


def mr_reply(message: str = "ship") -> str:
    """Mr Nair typed "ship": approve the PRs it names (or the newest merge
    card), with his override when he wrote one, and say in one line what
    merged and what was refused (decision 0248)."""
    return ship_word.answer(load_settings().home, message,
                            lambda rid, override: approval_verdict(
                                rid, "approve", {"override": True} if override else {}))


def approval_verdict(request_id: int, verb: str, payload: dict) -> dict:
    """POST /api/approvals/<id>/<approve|decline|edit> {args?, reason?}: the
    owner's verdict on one queued write. Approve and edit run the call on the
    agent's own registry, without the queue in front, with the turn's origin
    restored (decision 0003). A second verdict is refused.

    Decision 0226: the verdict never waits for a turn. A decline, a merge card
    and Donna's standing brief need no lane and are settled at once. Any other
    approve or edit given while a turn runs is held: recorded now, and run in
    a background thread once agent_lock frees. The note to Alfred's
    conversation (decision 0208) always waits for the lane."""
    from estate.runtime import approvals

    home = load_settings().home
    # decision 0213: only an explicit true counts, and only on a card Gordon blocked
    override = payload.get("override") is True and verb == "approve" and ship.overridable(home, request_id)
    if (wait := ship.not_ready(home, request_id, verb, override)) is not None:
        return {"ok": False, "error": wait}
    agent = get_agent()
    free = verb == "decline" or _lane_free(agent.settings.home, request_id)
    locked = not free and agent_lock.acquire(blocking=False)
    held = not free and not locked
    try:
        if override:
            from estate.runtime import gate_card
            ship.set_override(home, request_id)
            payload = {**payload, "reason": payload.get("reason") or (
                gate_card.OVERRIDE_REASON if ship.blocked(home, request_id) else gate_card.EARLY_REASON)}
        if held:
            row = approvals.hold(agent.settings.home, request_id, verb,
                                 args=payload.get("args"), reason=payload.get("reason") or "")
        else:
            row = approvals.decide(agent.settings.home, request_id, verb,
                                   ship.runner(agent.settings.home, request_id, live=live_repo(),
                                               fallback=approvals.runner(agent.tools, agent.memory)),
                                   args=payload.get("args"), reason=payload.get("reason") or "")
        if locked:
            _verdict_in_window(agent, row)
    except approvals.Refused as exc:
        if override:
            ship.set_override(home, request_id, False)    # a refused verdict leaves no override behind
        return {"ok": False, "error": str(exc)}
    finally:
        if locked:
            agent_lock.release()
    # the agent is fetched when the run happens, since a turn may rebuild it
    # meanwhile; the getter is the one in force now
    fetch = get_agent
    if held:
        _when_lane_frees(lambda: _run_held(fetch(), row["id"]))
    elif free:
        _when_lane_frees(lambda: _verdict_in_window(fetch(), row))
    return {"ok": True, "request": row}


def _lane_free(home: Path, request_id: int) -> bool:
    """Decision 0226: a merge card or Donna's standing-brief card runs without
    agent_lock, because ship.runner sends both to code that never touches
    agent.session or memory."""
    from estate.runtime import approvals
    from estate.runtime.oracle import standing

    row = approvals.Store(home).get(int(request_id))
    return row is not None and row["tool"] in (ship.MERGE_TOOL, standing.EDIT_TOOL)


def _when_lane_frees(fn) -> None:
    """Run `fn` holding agent_lock: now when it is free, else in a background
    thread that waits for the turn to end. The caller never blocks: the lock
    taken without waiting is kept for `fn`, never let go and taken again, so a
    turn cannot slip in between and make the request wait for it."""
    def run() -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001 -- a thread has no caller to tell
            log.exception("a held verdict failed")

    def locked() -> None:
        with agent_lock:
            run()

    if agent_lock.acquire(blocking=False):
        try:
            run()
        finally:
            agent_lock.release()
        return
    threading.Thread(target=locked, name="verdict-held", daemon=True).start()


def _run_held(agent, request_id: int) -> None:
    """Run one held verdict, with agent_lock held by the caller, and tell
    Alfred's conversation what it did."""
    from estate.runtime import approvals

    home = agent.settings.home
    row = approvals.run_held(home, request_id,
                             ship.runner(home, request_id, live=live_repo(),
                                         fallback=approvals.runner(agent.tools, agent.memory)))
    if row is not None:
        _verdict_in_window(agent, row)


def resume_held() -> int:
    """At startup: run every verdict held when the dashboard last stopped
    (decision 0226). Returns how many there were."""
    from estate.runtime import approvals

    try:
        home = load_settings().home
        if not (Path(home) / approvals.FILE).exists():
            return 0
        ids = approvals.Store(home).held_ids()
    except Exception:  # noqa: BLE001 -- a startup thread has no caller to tell
        log.exception("could not read the held verdicts")
        return 0
    fetch = get_agent
    for rid in ids:
        _when_lane_frees(lambda rid=rid: _run_held(fetch(), rid))
    return len(ids)


def _verdict_in_window(agent, row: dict) -> None:
    """Decision 0208: the verdict and what it did join Alfred's conversation,
    so his next turn knows a draft he called unsent has gone. Without it he
    asked again on the call whether to send a text already sent. Never
    consolidated into the owner's memory (source "verdict")."""
    status = row.get("status") or ""
    said = (f"[Request {row.get('id')}, {row.get('tool')}: {status}"
            + (f", with the reason: {row['reason']}" if row.get("reason") else "") + "]")
    done = str(row.get("result") or "")[:300] if status != "declined" else "Not run."
    try:
        agent.session.add_exchange(said, done, source=VERDICT_SOURCE)
    except Exception:  # noqa: BLE001 -- the verdict stands even if the window cannot take it
        log.exception("request %s: the verdict did not join the conversation", row.get("id"))


VERDICT_SOURCE = "verdict"


def route_action(payload: dict) -> dict:
    """POST /api/route {route}: the Models page's plan card and the Anthropic
    card's way back. A click is Vinay's own choice, so it counts as confirmed."""
    switched, message = switch_route(payload.get("route", ""), confirmed=True)
    return {"ok": switched, "message": message, "error": _apply_switch(switched)}


def _switched(agent) -> bool:
    """Whether the route or model in .env no longer matches the running agent,
    because Alfred switched one this turn (switch_route, choose_model)."""
    now = load_settings()
    if now.provider != agent.settings.provider:
        return True
    family = "anthropic" if now.provider == plan_route.PROVIDER else now.provider
    return models_for(family, now.model, now.small_model) != (agent.settings.model,
                                                              agent.settings.small_model)


def _apply_switch(switched: bool) -> str | None:
    """Rebuild the shared agent after a route switch, so the next message runs
    on the new route without a restart. Returns an error, or None."""
    return browser_agent.rebuild() if switched and browser_agent.current() is not None else None


def charter_action(payload: dict) -> dict:
    """POST /api/charter {action, ...}: propose a charter for a route (no
    write), and write, rename, enforce or delete one file under
    <home>/charters/. A write, a delete or turning enforcement on acts only
    with `confirm: true`. The route's tools and
    turns are read from the trace, never from the request."""
    from estate.ops import interchange

    settings = load_settings()
    return interchange.charter_action(settings.home, payload, interchange.flags_from(settings))


def _rel_to_home(path, home) -> str:
    """Path relative to ESTATE_HOME if it lives there, else the repo-relative
    'skills/...' path — either way something reveal_path can open."""
    try:
        return str(path.resolve().relative_to(home.resolve()))
    except ValueError:
        return str(path)


def session_list(conn) -> list[dict]:
    """One row per conversation for the chat-history picker: id, its first user
    message (the title), message count, newest first. Sessions are just a
    session_id label on chat_log rows — the same table, no new storage. A queued
    Fox job's own session is not a conversation of his (decision 0224)."""
    groups = conn.execute(
        """SELECT session_id, COUNT(*) AS messages, MAX(created_at) AS last_at
           FROM chat_log WHERE session_id IS NULL OR session_id NOT LIKE ?
           GROUP BY session_id ORDER BY last_at DESC""",
        (fox.job_session("%"),),
    ).fetchall()
    out = []
    for g in groups:
        sid = g["session_id"]
        # IS, not =, so a NULL session finds its own rows (decision 0256)
        first = conn.execute(
            "SELECT content FROM chat_log WHERE session_id IS ? AND role='user' ORDER BY id LIMIT 1",
            (sid,),
        ).fetchone()
        last = conn.execute(
            "SELECT role, content FROM chat_log WHERE session_id IS ? ORDER BY id DESC LIMIT 1", (sid,)
        ).fetchone()
        sources = [r["source"] for r in conn.execute(
            "SELECT DISTINCT source FROM chat_log WHERE session_id IS ?", (sid,)).fetchall()]
        preview = ""
        if last:
            preview = ("you: " if last["role"] == "user" else "alfred: ") + \
                tool_note.strip(last["content"])[:80]
        out.append({"id": sid,
                    "title": (first["content"][:60] if first else "(empty)"),
                    "last": preview,
                    "sources": sources,
                    "messages": g["messages"],
                    "last_at": g["last_at"]})
    return out


# A tool's origin, for grouping in the Tools tab (name → category).
_FLAGSHIP = {"create_event", "list_events", "save_note", "send_message"}
_SELFMGMT = {"manage_memory", "update_soul", "create_skill", "edit_skill"}
_APPLE = {"read_apple_calendar", "read_apple_mail", "create_reminder", "create_note"}
_WEB = {"search_web", "get_weather", "read_page"}


def _tool_source(name: str, mcp_servers: list[str]) -> str:
    if name in _FLAGSHIP:
        return "flagship"
    if name in _WEB:
        return "web"
    if name in _SELFMGMT:
        return "self-management"
    if name in _APPLE:
        return "apple"
    if any(name.startswith(f"{s}_") for s in mcp_servers):
        return "mcp"
    return "other"


def _catalog_row(t, servers: list) -> dict:
    """One tool's row on the Tools tab."""
    return {"name": t.name, "description": t.description,
            "source": _tool_source(t.name, servers),
            **t.cost()}   # decision 0015: schema tokens, description length


def tools_info() -> dict:
    """The agent's available tools + any configured MCP servers — so the Tools
    tab shows CAPABILITIES, not just the artifacts tool calls produced. Reflects
    the live agent's registry when one exists (exact), else builds a display-only
    catalog (no MCP subprocess is spawned just to render the page)."""
    settings = load_settings()
    settings.ensure_home()
    mcp = {"configured": False, "servers": [], "live": False}
    mcp_path = settings.home / "mcp.json"
    if mcp_path.exists():
        mcp["configured"] = True
        try:
            mcp["servers"] = [s.get("name", "?") for s in json.loads(mcp_path.read_text(encoding="utf-8")).get("servers", [])]
        except (json.JSONDecodeError, OSError):
            pass

    conn = None   # opened only for the display-only catalog, closed below
    live = browser_agent.current()
    if live is not None:
        mcp["live"] = getattr(live, "mcp_bridge", None) is not None
        tools = list(live.tools._tools.values())
    else:
        # Display-only: same tools minus MCP (building the real registry would
        # start MCP servers, which we don't want on a 5-second poll).
        from estate.memory import Memory
        from estate.tools import calendar, memory_admin, messages, notes, search

        conn = connect(settings.home)
        try:
            # Notion mode: reuse the dashboard's one cached client instead of
            # letting Memory() build a fresh one per poll (issue #20).
            episode_store = None
            if settings.episodic_store == "notion":
                with _notion_lock:
                    episode_store = _get_notion_store()
            mem = Memory(conn, settings, None, episode_store=episode_store)
        except Exception:
            # A misconfigured optional backend (Notion) must not take
            # the dashboard down — drop the memory-admin tools from the
            # display-only catalog instead.
            mem = None
        tools = [calendar.make_tool(
                     conn,
                     settings.home,
                     apple_calendar=settings.apple_calendar,
                     google_calendar=settings.google_calendar,
                     google_calendar_id=settings.google_calendar_id,
                 ),
                 calendar.make_list_tool(conn),
                 notes.make_tool(conn), messages.make_tool(settings.home),
                 search.make_tool(settings.home),
                 memory_admin.make_update_soul_tool(settings)]
        if mem is not None:
            tools += [memory_admin.make_manage_memory_tool(mem),
                      memory_admin.make_create_skill_tool(settings, mem),
                      memory_admin.make_edit_skill_tool(settings, mem)]
        if settings.apple_tools:
            from estate.tools import apple

            tools += apple.make_tools()
        if settings.experimental:
            # Mirror build_registry: without this the catalog LIES after you
            # flip the experimental toggle — run_command is missing until the
            # first chat turn builds the real agent, so it looks like the
            # switch did nothing.
            from estate.tools import experimental as experimental_tools

            tools += experimental_tools.make_tools(settings)
    try:
        catalog = [_catalog_row(t, mcp["servers"]) for t in tools]
    finally:
        if conn is not None:
            conn.close()   # decision 0246: this runs on a 5-second poll
    catalog.sort(key=lambda c: (c["source"], c["name"]))
    from estate.tools.experimental import PLANNED

    return {"catalog": catalog, "mcp": mcp, "apple_on": settings.apple_tools,
            "planned": PLANNED}   # whiteboard boxes not wired in yet (coming soon)


def run_query(payload: dict) -> dict:
    """A tiny read-only SQL console (the Supabase-editor idea, scoped down).
    Opens state.db in read-only mode so a write can't slip through, and only
    accepts a single SELECT/WITH statement. Caps at 200 rows."""
    sql = (payload.get("sql") or "").strip().rstrip(";").strip()
    if not sql:
        return {"error": "Type a SELECT query."}
    low = sql.lower()
    if not (low.startswith(("select", "with"))):
        return {"error": "Only SELECT (or WITH … SELECT) queries are allowed."}
    if ";" in sql:
        return {"error": "One statement at a time (no semicolons)."}
    import sqlite3

    settings = load_settings()
    settings.ensure_home()
    db = (settings.home / "state.db").resolve()
    from contextlib import closing

    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as c:
            c.row_factory = sqlite3.Row
            cur = c.execute(sql)
            cols = [d[0] for d in cur.description] if cur.description else []
            data = [[str(r[i]) if r[i] is not None else "" for i in range(len(cols))]
                    for r in cur.fetchmany(200)]
        return {"columns": cols, "rows": data}
    except sqlite3.Error as exc:
        return {"error": str(exc)}


def speak_reply(text: str, voice: str = "") -> tuple[int, object, str]:
    """The dashboard's half of voice out: Alfred's reply spoken in the cloned
    voice by the local MLX-Audio server (estate/gateway/voice.py). Only when
    ESTATE_TTS=mlx; otherwise 409, and the page stays silent. Returns
    (status, WAV bytes or an error dict, content type).

    `voice` names whose voice it is (decision 0074): "" or "alfred" is his
    own clip; "fox" is Fox's picked clip, refused (409) unless the owner's
    marker is beside it."""
    from estate.gateway.voice import VoiceRefused, _speakable, cloned_speech, reply_only, voice_on
    from estate.runtime import fox_voice

    if not voice_on(os.environ):
        return 409, {"ok": False, "error": "Voice is off. Set ESTATE_TTS=mlx."}, ""
    line = _speakable(reply_only(text))[:SPEAK_MAX_CHARS]   # decision 0250
    if not line:
        return 400, {"ok": False, "error": "Nothing to say."}, ""
    try:
        env = (os.environ if voice in ("", agents.ALFRED)
               else fox_voice.env_for(voice, load_settings().home, os.environ))
        return 200, cloned_speech(line, env), "audio/wav"
    except ValueError as exc:
        return 409, {"ok": False, "error": str(exc)}, ""
    except VoiceRefused as exc:   # decision 0152: before OSError, its parent
        # Decision 0270: `refused` tells a caller this line failed, not the voice.
        return 503, {"ok": False, "refused": True,
                     "error": f"The voice failed on this line, so here is the text ({exc})"}, ""
    except OSError as exc:
        return 503, {"ok": False, "error": f"The voice server is not answering: {exc}"}, ""


def _apple_prompt_probe() -> None:
    """Decision 0276: look for a permission prompt nobody is there to answer,
    at start and again each new day while the dashboard runs. What it finds
    leads each Reminders or Notes card, is said on a call at the ask, and
    shows in the top bar (estate_data)."""
    from estate.tools import apple

    apple.watch_prompts()


def call_verdict(payload: dict) -> dict:
    """POST /api/call/verdict {id, text}: what you said on a call to waiting
    write `id`. A plain yes approves it and a plain no declines it, through the
    same verdict as the Approvals page. Anything else is left for Alfred, and
    verb is null. Decision 0069: {ids, text} settles several at once (an
    interview's answers, asked for with one question), each through the same
    verdict, and the line counts them. A batch carries memory writes only: any
    id in it that is not a pending save_note, manage_memory or update_soul is
    skipped, left for its own yes, and listed under `skipped`."""
    from estate.gateway import call

    verb = call.heard_verdict(str(payload.get("text") or ""))
    many = payload.get("ids")
    try:
        rids = [int(i) for i in many] if isinstance(many, list) else [int(payload.get("id"))]
    except (TypeError, ValueError):
        return {"verb": None, "ok": False, "error": "Which request? Send its id."}
    if verb is None:
        return {"verb": None, "ok": True}
    skipped = [rid for rid in rids if not _pending_memory_write(rid)] if isinstance(many, list) else []
    rids = [rid for rid in rids if rid not in skipped]
    aside = (f" {len(skipped)} other {'request is' if len(skipped) == 1 else 'requests are'} not an "
             "interview answer, so I'll ask about it on its own." if skipped else "")
    if not rids:   # a batch whose requests were all settled on the Approvals page meanwhile
        line = aside.strip() if skipped else "Those are all settled already."
        return {"verb": verb, "ok": True, "line": line, "results": [], "skipped": skipped}
    reason = {"reason": "said on a call" if verb == "decline" else ""}
    results = [approval_verdict(rid, verb, dict(reason)) for rid in rids]
    failed = [out for out in results if not out.get("ok")]
    if len(rids) == 1:
        out = results[0]
        ran = out.get("request") or {}
        # decision 0208: the line is said once the run has returned, and
        # "Sent, sir." only when the send says it went
        done = call.done_line(str(ran.get("tool") or ""), str(ran.get("result") or "")) if ran else "Done."
        if ran.get("status") == "held":   # decision 0226: it has not run yet
            done = "It goes as soon as I've finished, sir."
        line = (done if verb == "approve" else "Very well, I won't.") if out.get("ok") else \
            f"That didn't go through: {out.get('error') or 'unknown error'}."
        return {"verb": verb, "ok": bool(out.get("ok")), "line": line + aside, "result": out,
                "skipped": skipped}
    line = call.settled_line(verb, len(rids), len(failed)) + aside
    if any((out.get("request") or {}).get("status") == "held" for out in results):
        line += " They go as soon as I've finished, sir."   # decision 0226
    return {"verb": verb, "ok": not failed, "line": line, "results": results, "skipped": skipped}


def _pending_memory_write(request_id: int) -> bool:
    """True when the request is still pending and is a memory write
    (approvals.MEMORY_TOOLS): the only kind one spoken yes may settle in a
    batch (decision 0069)."""
    from estate.runtime import approvals

    row = approvals.Store(get_agent().settings.home).get(request_id)
    return bool(row) and row.get("status") == approvals.PENDING and row.get("tool") in approvals.MEMORY_TOOLS


# A reply longer than this is cut before it is spoken: a long report is for
# reading, and one request should finish in seconds, not minutes.
SPEAK_MAX_CHARS = 1200

# Decision 0048: one speech model, Parakeet, and Smart Turn for the end of a
# turn (estate/gateway/hearing.py). Each loads once, on first use; the first
# load downloads it into the Hugging Face cache.
_parakeet = None
_smart_turn = None          # the model, False when it would not load, None before trying
_hear_lock = threading.Lock()
_model_lock = threading.Lock()   # MLX is run from one request thread at a time
_hearings: dict = {}        # call turn id -> Hearing, while he is talking
HEARINGS_MAX = 8            # turns left open by a hang-up are dropped, oldest first
log = logging.getLogger(__name__)


def _parakeet_model():
    """Parakeet, loaded once. Raises hearing.SpeechOff without the [voice] extra."""
    from estate.gateway import hearing

    global _parakeet
    with _hear_lock:
        if _parakeet is None:
            _parakeet = hearing.load_parakeet()
        return _parakeet


def _turn_model():
    """Smart Turn, loaded once, or None when it will not load: the call then
    ends a turn on the old fixed quiet (hearing.end_of_turn)."""
    from estate.gateway import hearing

    global _smart_turn
    with _hear_lock:
        if _smart_turn is None:
            try:
                _smart_turn = hearing.SmartTurn()
            except Exception as exc:   # noqa: BLE001 -- no file, no network, a bad file
                log.warning("Smart Turn could not be loaded, using the fixed wait: %s", exc)
                _smart_turn = False
        return _smart_turn or None


def warm_hearing() -> threading.Thread | None:
    """Load Parakeet and Smart Turn in the background when a call starts, so
    the first thing said on it does not wait for them (decisions 0046, 0048).
    None when both are loaded already."""
    if _parakeet is not None and _smart_turn is not None:
        return None

    def _load():
        try:
            _parakeet_model()
            _turn_model()
        except Exception as exc:   # no [voice] extra, or a failed download
            log.warning("Speech could not be warmed for the call: %s", exc)
    t = threading.Thread(target=_load, name="hearing-warm", daemon=True)
    t.start()
    return t


def _call_memory():
    """The dashboard agent's memory, for the gate started while he talks, or
    None when there is no agent to start it on."""
    try:
        from estate.ops.browser_agent import get_agent

        return get_agent().memory
    except Exception:   # noqa: BLE001 -- no gate early is only slower
        return None


def _new_hearing():
    """One turn's ears: Parakeet streaming, Smart Turn, and the memory gate."""
    from estate.gateway import hearing

    memory = _call_memory()
    return hearing.Hearing(hearing.ParakeetStream(_parakeet_model()), _turn_model(),
                           start_gate=getattr(memory, "start_gate", None),
                           keep_gate=getattr(memory, "keep_gate", None))


def _trace_turn(out: dict, silence_ms: float, door: str) -> None:
    """Smart Turn's score and the quiet, for each decision, to today's trace
    (decision 0049). A trace that cannot be written never costs the call."""
    from estate.gateway import hearing
    from estate.ops import tracing

    record = hearing.turn_record(out, silence_ms, door)
    if record is None:
        return
    try:
        tracing.append(load_settings().home, "end_of_turn", record)
    except Exception as exc:   # noqa: BLE001 -- a full disk, a read-only home
        log.warning("The end-of-turn decision was not traced: %s", exc)


def voice_stream(payload: dict, door: str = "dashboard") -> dict:
    """POST /api/voice/stream {call, audio, silence_ms, busy}: one piece of a
    call turn (a base64 16-bit WAV of 200 to 500 ms) and the page's quiet so
    far. Returns the transcript so far and the decision, "listen", "hold" or
    "end" (decision 0048). {warm: true} only loads the models. Without the
    [voice] extra: {error, off: true}, and the call says speech is off.
    The phone's /phone/api/voice/stream is this too, with door "phone"; each
    decision is traced with its score and quiet (decision 0049)."""
    import base64

    from estate.gateway import hearing

    if not hearing.available():
        return {"error": hearing.SPEECH_OFF, "off": True}
    if payload.get("warm"):          # loads in the background; the call starts at once
        warm_hearing()
        return {"ok": True}
    try:
        _parakeet_model()
    except hearing.SpeechOff:
        return {"error": hearing.SPEECH_OFF, "off": True}
    except Exception as exc:         # noqa: BLE001 -- a failed download, a bad build
        return {"error": f"Speech could not load: {exc}"}
    call = str(payload.get("call") or "")
    if not call:
        return {"error": "Which call? Send its id."}
    # A call is on: the restart supervisor holds any restart (decision 0072).
    busy.touch_call(load_settings().home)
    try:
        raw = base64.b64decode(str(payload.get("audio") or ""))
    except ValueError:
        raw = b""
    samples = pcm_wav_16k(raw)
    if samples is None:
        return {"error": "Send each piece as a 16-bit WAV."}
    try:
        silence = float(payload.get("silence_ms") or 0)
    except (TypeError, ValueError):
        silence = 0.0
    with _hear_lock:
        ears = _hearings.pop(call, None)
    try:
        with _model_lock:            # one thread at a time on the MLX model
            ears = ears or _new_hearing()
            out = ears.feed(samples, silence, busy=bool(payload.get("busy")))
    except Exception as exc:         # noqa: BLE001 -- the turn is lost, the call goes on
        if ears is not None:
            ears.close()
        return {"error": f"transcription failed: {exc}"}
    _trace_turn(out, silence, door)
    if out["decision"] != "end":
        with _hear_lock:
            _hearings[call] = ears
            while len(_hearings) > HEARINGS_MAX:
                _hearings.pop(next(iter(_hearings))).close()
    return out


def pcm_wav_16k(raw: bytes):
    """A 16-bit PCM WAV as float32 samples at 16 kHz, mono, for Parakeet;
    None for anything else. Linear resampling is plenty for speech."""
    import io
    import wave

    import numpy as np

    try:
        with wave.open(io.BytesIO(raw)) as w:
            if w.getsampwidth() != 2:
                return None
            rate, channels = w.getframerate(), w.getnchannels()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    except (wave.Error, EOFError):
        return None
    audio = pcm.reshape(-1, channels).mean(axis=1).astype("float32") / 32768
    if rate != 16000 and len(audio):
        audio = np.interp(np.arange(0, len(audio), rate / 16000), np.arange(len(audio)),
                          audio).astype("float32")
    return audio


def transcribe_audio(raw: bytes) -> dict:
    """Server-side speech-to-text for the dashboard mic button and the phone:
    the SAME local Parakeet as `make voice` and the call (decision 0048), so
    voice works in the browser without any cloud. Needs the [voice] extra.
    Returns {text}, a friendly {error}, or {error, off: true} without it."""
    from estate.gateway import hearing

    if not raw:
        return {"error": "no audio received"}
    # Speech follows hearing: start a stopped voice server now, so its cold
    # start overlaps the transcription and the turn (decision 0034).
    if os.getenv("ESTATE_TTS", "").strip().lower() == "mlx":
        services.warm_in_background("voice")
    try:
        model = _parakeet_model()
    except hearing.SpeechOff:
        return {"error": hearing.SPEECH_OFF, "off": True}
    except Exception as exc:   # noqa: BLE001 -- a failed download, a bad build
        return {"error": f"Speech could not load: {exc}"}
    # The browser sends 16-bit PCM WAV, read here with the stdlib and numpy.
    audio = pcm_wav_16k(raw)
    if audio is None:
        return {"error": "Send the audio as a 16-bit WAV."}
    try:
        with _model_lock:
            return {"text": hearing.transcribe_clip(model, audio)}
    except Exception as exc:
        return {"error": f"transcription failed: {exc}"}


def _thread_history(conn, sid: str) -> list[dict]:
    """The ONE way to load a thread for the chat dock: role + content + the
    per-turn meta (gate/stats/tools/model) so every card renders in full.
    id '__all__' returns the whole cross-thread timeline (like the Loop tab,
    but as chat). Every history-loading path goes through here so they can't
    drift apart (they used to: 'switch' dropped meta and showed only text)."""
    if sid == "__all__":
        rows = conn.execute(
            "SELECT role, content, meta FROM chat_log ORDER BY id DESC LIMIT 200"
        ).fetchall()[::-1]
    else:
        rows = conn.execute(
            "SELECT role, content, meta FROM chat_log WHERE session_id=? ORDER BY id",
            (sid,),
        ).fetchall()
    # An assistant row's content is the model's record, which ends in a
    # "[tools used: ...]" note (estate/memory/tool_note.py). People read the
    # reply, so the note comes off here, for the dock and for the front door's
    # GET /v1/conversations/<id> alike; render.js's histItem strips it again.
    return [{"role": r["role"],
             "content": tool_note.strip(r["content"]) if r["role"] == "assistant" else r["content"],
             "meta": json.loads(r["meta"]) if r["meta"] else None} for r in rows]


def conversation_list(conn) -> list[dict]:
    """session_list in the shape the front door's GET /v1/conversations
    answers (spec 007 D): id, title, last_at, count. The title is the first
    user message with its whitespace folded, so a multi-line opener reads as
    one line in a list."""
    return [{"id": s["id"], "title": " ".join(s["title"].split()),
             "last_at": s["last_at"], "count": s["messages"]}
            for s in session_list(conn)]


def chat_state() -> dict:
    """What the chat column draws besides the conversation, and nothing else
    (spec 008). The embedded chat reads this instead of /api/data, which
    carries the memory, the traces, the spend and the database: the chat's
    header needs the conversations for History, the current one to restore,
    and the model and pinned models for the picker."""
    settings = load_settings()
    settings.ensure_home()
    conn = connect(settings.home)
    try:
        sessions = session_list(conn)
    finally:
        conn.close()
    live = browser_agent.current()
    info = settings_info()
    return {"ok": True, "sessions": sessions,
            "current_session": live.session.session_id if live is not None else dash_session(),
            "settings": {k: info.get(k) for k in
                         ("provider", "model", "small_model", "pinned", "disabled_providers")}}


def session_action(payload: dict) -> dict:
    """Chat history control: start a new conversation, switch to a past one, or
    read a conversation's history (read-only, for the live inbox). Sessions live
    in chat_log. "list", "history" and "state" never touch the agent, which is
    why they are also served on GET (the hosted front door's two reads, and
    the embedded chat's header)."""
    action = payload.get("action")
    if action == "state":
        return chat_state()
    if action == "list":
        settings = load_settings()
        settings.ensure_home()
        conn = connect(settings.home)
        try:
            conversations = conversation_list(conn)
        finally:
            conn.close()
        live = browser_agent.current()
        return {"ok": True, "conversations": conversations,
                "current": live.session.session_id if live is not None else dash_session()}
    if action == "history":
        # read-only view of a conversation — never touches the agent, so the
        # dashboard can poll it live (e.g. to show new Discord messages arrive).
        settings = load_settings()
        settings.ensure_home()
        conn = connect(settings.home)
        sid = payload.get("id") or "default"
        try:
            return {"ok": True, "session_id": sid, "history": _thread_history(conn, sid)}
        finally:
            conn.close()
    with agent_lock:
        agent = get_agent()
        if action == "new":
            sid = datetime.now().strftime("s-%Y%m%d-%H%M%S")
            agent.session.start_new(sid)
            return {"ok": True, "session_id": sid, "history": []}
        if action == "switch":
            sid = payload.get("id") or "default"
            agent.session.switch(sid)
            # Same meta-rich rows as the read-only "history" action, so a
            # switched thread renders its full turn cards (gate/stats/tools/
            # model) — not just the text. (These two paths used to disagree.)
            return {"ok": True, "session_id": sid, "history": _thread_history(agent.conn, sid)}
    return {"error": f"unknown action {action}"}


def _editor_cmd() -> list[str] | None:
    """The user's code editor CLI: $ESTATE_EDITOR, then cursor, then code."""

    custom = os.getenv("ESTATE_EDITOR")
    if custom and shutil.which(custom):
        return [custom]
    for cli in ("cursor", "code"):
        if shutil.which(cli):
            return [cli]
    return None


def reveal_path(rel: str) -> dict:
    """Open a file/folder under ESTATE_HOME — in the user's code editor if one
    is on PATH (cursor/code/$ESTATE_EDITOR), otherwise reveal in Finder.
    Restricted to paths inside ESTATE_HOME."""
    import subprocess
    import sys

    settings = load_settings()
    settings.ensure_home()
    home = settings.home.resolve()
    target = (home / (rel or ".")).resolve()
    if target != home and home not in target.parents:
        return {"error": "path is outside the .estate home"}
    if not target.exists():
        return {"error": f"not found: {target}"}

    editor = _editor_cmd()
    if editor and target.is_file() and target.suffix != ".db":  # editors choke on sqlite
        subprocess.run([*editor, str(target)], check=False)
        return {"ok": True, "opened_in": editor[0], "path": str(target)}
    if sys.platform != "darwin":
        return {"error": f"no editor found and reveal is macOS-only — the path is {target}"}
    subprocess.run(
        ["open", "-R", str(target)] if target.is_file() else ["open", str(target)],
        check=False,
    )
    return {"ok": True, "revealed": str(target)}


def memory_action(payload: dict) -> dict:
    """Human CRUD on memory from the dashboard: update/delete facts & episodes,
    rewrite SOUL.md. Writes the same sqlite file the agent uses (busy_timeout
    covers contention); changes are live for the next agent turn."""
    settings = load_settings()
    settings.ensure_home()
    action = payload.get("action")
    if action == "save_soul":
        text = (payload.get("content") or "").strip()
        if not text:
            return {"error": "SOUL cannot be empty"}
        (settings.home / "SOUL.md").write_text(text + "\n", encoding="utf-8")
        return {"ok": True}
    if action == "save_skill":
        # Edit any loaded SKILL.md by hand (same file the agent's create_skill
        # writes) — repo skills and home skills alike. Sandboxed to the two
        # skills folders; validates the frontmatter before writing.
        from pathlib import Path

        from estate.memory import bundled_skill_dirs
        from estate.memory.procedural.loader import _parse_text

        text = (payload.get("content") or "").strip()
        dest = Path(payload.get("path") or "").resolve()
        allowed = [d.resolve() for d in bundled_skill_dirs()] + [(settings.home / "skills").resolve()]
        if dest.name != "SKILL.md" or not any(a in dest.parents for a in allowed):
            return {"error": "can only edit SKILL.md files inside the skills folders"}
        if _parse_text(text, dest) is None:
            return {"error": "invalid SKILL.md — needs a name and description in the frontmatter"}
        dest.write_text(text.rstrip() + "\n", encoding="utf-8")
        return {"ok": True}

    conn = connect(settings.home)
    try:
        return _memory_write(settings, action, payload, conn)
    finally:
        conn.close()   # decision 0246


def _memory_write(settings, action, payload: dict, conn) -> dict:
    """memory_action's fact and episode writes, on a connection the caller closes."""
    from estate.memory.episodic.store import SqliteEpisodeStore
    from estate.memory.semantic.store import SqliteFactStore

    facts, episodes = SqliteFactStore(conn), SqliteEpisodeStore(conn)
    if action == "delete_episode" and settings.episodic_store == "notion":
        global _notion_episodes
        with _notion_lock:
            ok = _get_notion_store().delete(str(payload.get("id", "")))
            # bust the TTL cache so the next collect() refetches — otherwise a
            # deleted episode would linger on the page for up to 30s
            _notion_episodes = None
        return {"ok": ok}
    try:
        rid = int(payload.get("id", 0))
    except (TypeError, ValueError):
        return {"error": "bad id"}
    # decision 0056: the "Your file" buttons. Correct supersedes, forget
    # closes; neither edits nor deletes a row.
    if action == "confirm_fact":
        return {"ok": facts.confirm(rid)}
    if action == "correct_fact":
        return facts.correct(rid, payload.get("content", ""), payload.get("subject") or None)
    if action == "forget_fact":
        return {"ok": facts.forget(rid)}
    if action in ("confirm_pending", "reject_pending"):
        # decision 0021: the owner's verdict on a fact that waited
        return facts.decide_pending(rid, action.split("_")[0])
    if action == "delete_episode":
        return {"ok": episodes.delete(rid)}
    return {"error": f"unknown action {action}"}




# Decision 0027: a turn_start this old with no turn_end after it is a turn
# that crashed, not one still running, so it no longer lights the overview.
WORKING_STALE_S = 600


def _today_trace() -> Path:
    settings = load_settings()
    settings.ensure_home()
    return settings.home / "traces" / (datetime.now().strftime("%Y-%m-%d") + ".jsonl")


def _open_turn(lines) -> bool:
    """True when the last turn marker in `lines` is a turn_start younger than
    WORKING_STALE_S: a turn from a gateway that does not take agent_lock."""
    last = None
    for ln in lines:
        if '"turn_start"' in ln or '"turn_end"' in ln:
            try:
                ev = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if ev.get("type") in ("turn_start", "turn_end"):
                last = ev
    if not last or last.get("type") != "turn_start":
        return False
    try:
        started = datetime.fromisoformat(str(last.get("ts")))
    except ValueError:
        return False
    if started.tzinfo is None:
        started = started.astimezone()
    return (datetime.now(UTC) - started).total_seconds() < WORKING_STALE_S


def working_now(lines=None) -> bool:
    """Decision 0027: is a turn in progress, on any channel? True while
    agent_lock is held (dashboard chat, workshop, scheduler, triage) or while
    today's trace has a fresh open turn. The overview's loops run only then."""
    if agent_lock.locked():
        return True
    if lines is None:
        path = _today_trace()
        try:
            lines = list(iter_trace_lines(path)) if path.exists() else []
        except TraceEncodingError:
            lines = []
    return _open_turn(lines)


def events_since(cursor):
    """New trace events past `cursor` (a line count in today's trace file).
    Any gateway — browser, CLI, voice, Discord — appends to this same file,
    so the live diagram lights up for all of them. cursor=None returns just
    the current tail so the browser starts fresh instead of replaying history.
    `working` says whether a turn is in progress (decision 0027)."""
    path = _today_trace()
    if not path.exists():
        return {"events": [], "cursor": 0, "working": working_now([])}
    try:
        lines = list(iter_trace_lines(path))
    except TraceEncodingError as exc:
        return {"events": [], "cursor": 0, "error": str(exc), "working": working_now([])}
    working = working_now(lines)
    if cursor is None or cursor < 0 or cursor > len(lines):
        return {"events": [], "cursor": len(lines), "working": working}
    out = []
    for ln in lines[cursor:]:
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    return {"events": out, "cursor": len(lines), "working": working}


# --- the embedded chat (spec 008) ------------------------------------------
#
# GET /embed/chat serves the chat column alone (static/embed.html) for
# shared-memory.example to put in an iframe. The page posts to the page around it only when
# that page's origin is on this list. Hosted, the gateway sends the list it
# lets frame the page (X-Alfred-Embed-Origins, set by the gateway alone);
# locally nothing sends it and the default is shared-memory.example's three hosts, the same
# three the gateway defaults to (upstream's hosted gateway config, not
# included here).
EMBED_ORIGINS = ("https://www.shared-memory.example", "https://shared-memory.example", "https://dev.shared-memory.example")
EMBED_ORIGINS_HEADER = "X-Alfred-Embed-Origins"
_ORIGIN = re.compile(r"https?://[a-z0-9.-]+(?::[0-9]{1,5})?")


def embed_origins(header: str | None) -> tuple[str, ...]:
    """The header's origins, or the default. Anything that is not exactly an
    origin is dropped: these land in the page and in postMessage's target."""
    given = tuple(v for v in (header or "").split() if _ORIGIN.fullmatch(v))
    return given or EMBED_ORIGINS


# The theme of the page around the frame (shared-memory spec 040 T): shared-memory.example
# adds ?theme=light|dark to the embed address, the gateway carries it to
# /embed/chat, and the page is served with data-theme already on <html>, so
# its first paint is the console's and there is no light flash in a dark
# console. Exactly these two values; anything else is no attribute at all.
EMBED_THEMES = ("light", "dark")


def embed_theme(query: str) -> str | None:
    """The one `theme` in the request's query string, when it is light or dark."""
    from urllib.parse import parse_qs

    given = parse_qs(query).get("theme", [])
    return given[0] if len(given) == 1 and given[0] in EMBED_THEMES else None


def post_refusal(origin: str | None, ctype: str | None, port: int,
                 embed_header: str | None, api: bool) -> str:
    """Why a POST is refused, or "" to let it through (decision 0006). A web
    page open in the owner's browser can POST here; its Origin gives it away.
    No Origin (curl, a script) is allowed. A POST to /api/ must also be JSON,
    which a cross-site page cannot send without a preflight this server never
    answers."""
    if origin is not None:
        own = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}",
               *embed_origins(embed_header)}
        if origin.strip().rstrip("/") not in own:
            return (f"Refused: this request came from {origin.strip()[:100] or 'an unnamed page'}, "
                    "not from the dashboard, so it was not run.")
    if api and (ctype or "").split(";", 1)[0].strip().lower() != "application/json":
        return "Refused: the dashboard's API takes only Content-Type application/json."
    return ""


def embed_page(header: str | None, theme: str | None = None) -> bytes:
    page = (STATIC / "embed.html").read_text(encoding="utf-8")
    attr = f' data-theme="{theme}"' if theme in EMBED_THEMES else ""
    return (page.replace("@@EMBED_ORIGINS@@", html.escape(" ".join(embed_origins(header))))
                .replace("<html@@THEME@@>", f"<html{attr}>")).encode("utf-8")


# Decision 0009: the phone app's files, by URL. Each value is a name in
# estate/ops/phone.py's FILES. No key is needed: they hold no data. Matched
# exactly, so a query string is a 404; the manifest's start_url has none.
PHONE_FILES = {"/phone/": "index.html", "/phone/index.html": "index.html",
               "/phone/phone.js": "phone.js", "/phone/phone.css": "phone.css",
               "/phone/manifest.webmanifest": "manifest.webmanifest",
               "/phone/icon.svg": "icon.svg", "/phone/tokens.css": "tokens.css",
               "/phone/icon-32.png": "icon-32.png", "/phone/icon-180.png": "icon-180.png",
               "/phone/icon-192.png": "icon-192.png", "/phone/icon-512.png": "icon-512.png",
               "/phone/type.css": "type.css",
               # decision 0028: the app's fonts, from static/design/fonts/
               "/phone/fonts/barlow-condensed-600.woff2": "fonts/barlow-condensed-600.woff2",
               "/phone/fonts/barlow-condensed-700.woff2": "fonts/barlow-condensed-700.woff2",
               "/phone/fonts/ibm-plex-mono-400.woff2": "fonts/ibm-plex-mono-400.woff2",
               "/phone/fonts/ibm-plex-mono-500.woff2": "fonts/ibm-plex-mono-500.woff2",
               "/phone/fonts/ibm-plex-sans.woff2": "fonts/ibm-plex-sans.woff2",
               # Decision 0083: the two cores' drawing code, and the round-3 faces.
               "/phone/core.js": "core.js",
               "/phone/donna.js": "donna.js", "/phone/donna.css": "donna.css",   # decision 0121
               "/phone/peers.js": "peers.js", "/phone/gordon.js": "gordon.js",   # decision 0124
               "/phone/gordon.css": "gordon.css",
               "/phone/builds.js": "builds.js", "/phone/builds.css": "builds.css",   # decision 0232
               "/phone/holo.js": "holo.js", "/phone/estate.js": "estate.js", "/phone/estate_chat.js": "estate_chat.js",   # decision 0161
               "/phone/fonts/michroma-400.woff2": "fonts/michroma-400.woff2",
               "/phone/fonts/chakra-petch-300.woff2": "fonts/chakra-petch-300.woff2",
               "/phone/fonts/chakra-petch-400.woff2": "fonts/chakra-petch-400.woff2",
               "/phone/fonts/chakra-petch-600.woff2": "fonts/chakra-petch-600.woff2",
               "/phone/fonts/share-tech-mono-400.woff2": "fonts/share-tech-mono-400.woff2"}

# Content types for /static/. .woff2 is here because the dashboard serves its
# own fonts (static/design/fonts.css) instead of fetching them.
STATIC_TYPES = {".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml",
                ".html": "text/html; charset=utf-8", ".woff2": "font/woff2"}


class Server(ThreadingHTTPServer):
    """The stdlib server, with room for a page load. Its listen backlog is 5,
    and index.html asks for about 40 files at once, so a busy moment reset some
    of them (ERR_CONNECTION_RESET, found by the e2e suite, decision 0023)."""
    request_queue_size = 128

    def handle_error(self, request, client_address) -> None:
        """A browser that closes a tab or drops a poll mid-reply is normal:
        skip the stdlib's full traceback for that, keep it for anything else."""
        import sys

        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str, *, no_cache: bool = False) -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # The frontend files (app.js/style.css) change as we develop; without
        # this the browser serves a stale cached copy and edits look "missing".
        if no_cache:
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def _send_ledger(self, view: str, query: str) -> None:
        from urllib.parse import parse_qs

        out = ledger_data(view, parse_qs(query))
        self._send(json.dumps(out, default=str).encode(), "application/json")

    def _approval_verdict(self, path: str, length: int) -> None:
        """POST /api/approvals/<id>/<verb>, reached only after do_POST matched
        the /api/approvals/ prefix. The id and the verb are read from the rest
        of the path; anything else is answered with an error, never run."""
        parts = path.split("?", 1)[0].strip("/").split("/")   # api, approvals, id, verb
        try:
            payload = json.loads(self.rfile.read(length) or "{}")
            if not isinstance(payload, dict):
                raise TypeError("the body must be a JSON object")
            if len(parts) != 4 or not parts[2].isdigit():
                out = {"ok": False, "error": "Use /api/approvals/<id>/approve, decline or edit."}
            else:
                out = approval_verdict(int(parts[2]), parts[3], payload)
        except Exception as exc:  # surface, don't 500
            out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self._send(json.dumps(out, default=str).encode(), "application/json")

    def _turn_route(self, path: str, length: int | None = None) -> None:
        """/api/turns/<id>/<verb>, reached only after a route matched the
        /api/turns/ prefix (decision 0013). GET answers `time`; POST (with a
        `length`) answers `promote`. The id is read from the path."""
        from urllib.parse import unquote

        from estate.ops import observability

        parts = path.split("?", 1)[0].strip("/").split("/")   # api, turns, id, verb
        verb = parts[3] if len(parts) == 4 else ""
        if length is None and verb == "time":
            out = observability.turn_time(load_settings().home, unquote(parts[2]))
        elif length is not None and verb == "promote":
            self.rfile.read(length)
            out = promote_turn(unquote(parts[2]))
        else:
            out = {"ok": False, "error": "Use GET /api/turns/<id>/time or POST /api/turns/<id>/promote."}
        self._send(json.dumps(out, default=str).encode(), "application/json")

    def _status_json(self, status: int, body: dict) -> None:
        """A JSON answer with a status other than 200, and the connection closed."""
        raw = json.dumps(body, default=str).encode()
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _centre_get(self) -> None:
        """Decision 0200: a room's command centre. /api/centre/<room> answers
        with its data (the query is the room's own: the Manor's thread and
        search, the Wing's job), and /estate/<room> sends the browser to
        /#centre/<room>. Every path is a literal, so the route eval can pin
        it; any other room is a JSON 404."""
        room, api = "", False
        if self.path == "/api/centre/manor" or self.path.startswith("/api/centre/manor?"):
            room, api = "manor", True
        elif self.path == "/api/centre/wing" or self.path.startswith("/api/centre/wing?"):
            room, api = "wing", True
        elif self.path == "/api/centre/library" or self.path.startswith("/api/centre/library?"):
            room, api = "library", True
        elif self.path == "/api/centre/precinct" or self.path.startswith("/api/centre/precinct?"):
            room, api = "precinct", True
        elif self.path == "/estate/manor":
            room = "manor"
        elif self.path == "/estate/wing":
            room = "wing"
        elif self.path == "/estate/library":
            room = "library"
        elif self.path == "/estate/precinct":
            room = "precinct"
        if not room:
            self._status_json(404, {"ok": False, "error": "No such room. The rooms are manor, wing, library and precinct."})
        elif api:
            from urllib.parse import parse_qs, urlparse

            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            self._send(json.dumps(centre_data(room, query), default=str).encode(), "application/json")
        else:
            self.send_response(302)
            self.send_header("Location", "/#centre/" + room)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def _indepth_get(self) -> None:
        """Decision 0145: a room's in-depth page. /api/indepth/<room> answers
        with the page's frame, and /estate/<room>/in-depth sends the browser
        to the page itself, /#indepth/<room>. Every path is a literal, so the
        route eval can pin it; any other room is a JSON 404. The Precinct's
        data route also takes ?pick=<id>, the review or inspection its page
        describes (decision 0146), the Wing's the job (decision 0154), the
        Manor's the turn (decision 0155) and the Library's the night run
        (decision 0156)."""
        room = pick = ""
        if self.path.startswith(("/api/indepth/precinct?", "/api/indepth/wing?", "/api/indepth/manor?",
                                 "/api/indepth/library?")):
            from urllib.parse import parse_qs, urlparse

            if self.path.startswith("/api/indepth/precinct?"):
                room = "precinct"
            elif self.path.startswith("/api/indepth/wing?"):
                room = "wing"
            elif self.path.startswith("/api/indepth/library?"):
                room = "library"
            else:
                room = "manor"
            pick = parse_qs(urlparse(self.path).query).get("pick", [""])[0]
        elif self.path in ("/api/indepth/manor", "/estate/manor/in-depth"):
            room = "manor"
        elif self.path in ("/api/indepth/wing", "/estate/wing/in-depth"):
            room = "wing"
        elif self.path in ("/api/indepth/library", "/estate/library/in-depth"):
            room = "library"
        elif self.path in ("/api/indepth/precinct", "/estate/precinct/in-depth"):
            room = "precinct"
        if not room:
            self._status_json(404, {"ok": False, "error": "No such room. The rooms are manor, wing, library and precinct."})
        elif self.path.startswith("/api/indepth/"):
            self._send(json.dumps(indepth_data(room, pick), default=str).encode(), "application/json")
        else:
            self.send_response(302)
            self.send_header("Location", "/#indepth/" + room)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def _phone_get(self) -> bool:
        """Decision 0009, the GET side of the phone door. True when this
        request was answered here: a /phone/ path, or a phone key sent to any
        other path, which is refused before a dashboard route can run."""
        if self.path.startswith("/phone/api/"):
            refused = phone.refusal(self.headers.get(phone.HEADER))
            if refused:
                self._status_json(refused[0], {"ok": False, "error": refused[1]})
            elif self.path == "/phone/api/approvals":
                self._send(json.dumps(phone.approvals_listing(), default=str).encode(), "application/json")
            elif self.path == "/phone/api/history":
                self._send(json.dumps(phone.history(), default=str).encode(), "application/json")
            elif self.path == "/phone/api/fox":
                # Decision 0074: Fox's tab, the same data as his dashboard page.
                self._send(json.dumps(fox_data(), default=str).encode(), "application/json")
            elif self.path == "/phone/api/home":
                # Decision 0083: what the home screen draws, for both agents. Read only.
                self._send(json.dumps(phone.home(), default=str).encode(), "application/json")
            elif self.path == "/phone/api/donna":
                # Decision 0121: Donna's page. Read only.
                from estate.runtime.oracle import page as donna_page

                self._send(json.dumps(donna_page.data(load_settings().home), default=str).encode(),
                           "application/json")
            elif self.path == "/phone/api/gordon":
                # Decision 0124: Gordon's page. Read only.
                from estate.runtime.gordon import page as gordon_page

                self._send(json.dumps(gordon_page.data(load_settings().home), default=str).encode(),
                           "application/json")
            elif self.path == "/phone/api/estate":
                # Decision 0161: the Estate page's data. Read only.
                from estate.ops import phone_estate

                self._send(json.dumps(phone_estate.estate(load_settings().home), default=str).encode(),
                           "application/json")
            elif self.path == "/phone/api/gordon/report":
                from estate.runtime.gordon import page as gordon_page

                self._status_json(*gordon_page.report(load_settings().home))
            elif self.path == "/phone/api/gordon/chat":
                self._send(json.dumps(phone.peer_history(agents.GORDON), default=str).encode(), "application/json")
            elif self.path == "/phone/api/donna/chat":
                self._send(json.dumps(phone.peer_history(agents.ORACLE), default=str).encode(), "application/json")
            elif self.path.startswith("/phone/api/donna/report/"):
                self._status_json(*self._donna_report(self.path))
            else:
                self._status_json(404, {"ok": False, "error": "The phone door has no such route."})
            return True
        if self.path in PHONE_FILES:
            if self.path in ("/phone/", "/phone/index.html") and \
                    os.getenv("ESTATE_TTS", "").strip().lower() == "mlx":
                services.warm_in_background("voice")   # a call's greeting comes first
            body, ctype = phone.app_file(PHONE_FILES[self.path])
            self._send(body, ctype, no_cache=True)
            return True
        if self.path.startswith("/phone"):
            self._status_json(404, {"ok": False, "error": "No such file in the phone app."})
            return True
        if self.headers.get(phone.HEADER) is not None:
            self._status_json(403, {"ok": False, "error": "A phone key reaches /phone/ only."})
            return True
        return False

    def _phone_post(self, length: int) -> bool:
        """Decision 0009, the POST side. The phone's key is a header a page in
        another site cannot send without a preflight this server never
        answers, so these are matched before the Origin check: a phone behind
        a tunnel sends the tunnel's origin."""
        if self.path.startswith("/phone/"):
            refused = phone.refusal(self.headers.get(phone.HEADER), self.headers.get("Content-Type"),
                                    post=True)
            if refused:
                self._status_json(refused[0], {"ok": False, "error": refused[1]})
                return True
            # Decision 0063: a share or a Siri message over the cap is refused
            # before its body is read. A negative length would read to the end.
            if length < 0:
                self._status_json(400, {"ok": False, "error": "Content-Length must not be negative."})
                return True
            if self.path in ("/phone/api/share", "/phone/api/ask") and length > share.MAX_BODY:
                self._status_json(413, {"ok": False, "error": f"Over the {share.MAX_BODY:,}-byte cap."})
                return True
            try:
                payload = phone.read_json(self.rfile.read(length))
            except (ValueError, TypeError) as exc:
                self._status_json(400, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
                return True
            if self.path == "/phone/api/chat":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()

                def emit(kind, ev):
                    try:   # decision 0017: the same names as the Mac's chat
                        self.wfile.write(f"data: {json.dumps(door.envelope(kind, ev), default=str)}\n\n".encode())
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                phone.chat(payload, emit, handle=phone.check(load_settings().home,
                                                             self.headers.get(phone.HEADER)) or "",
                           commands=True)   # the app's typed chat (decision 0156)
            elif self.path.startswith("/phone/api/approvals/"):
                status, out = self._phone_verdict(self.path, payload)
                if status == 200:
                    self._send(json.dumps(out, default=str).encode(), "application/json")
                else:
                    self._status_json(status, out)
            # Decision 0028: the call, the same code as /api/voice, /api/voice/speak,
            # /api/call/narrate and /api/call/verdict, behind the phone's key.
            elif self.path == "/phone/api/voice":
                self._send(json.dumps(phone.voice(payload), default=str).encode(), "application/json")
            # Decision 0049: the phone call streams its pieces as the dashboard's does.
            elif self.path == "/phone/api/voice/stream":
                self._send(json.dumps(phone.voice_stream(payload), default=str).encode(), "application/json")
            elif self.path == "/phone/api/voice/speak":
                status, body, ctype = phone.speak(payload)
                if status == 200:
                    self._send(body, ctype)
                else:
                    self._status_json(status, body)
            elif self.path == "/phone/api/call/narrate":
                self._send(json.dumps(phone.narrate(payload)).encode(), "application/json")
            elif self.path == "/phone/api/call/greeting":
                warm_hearing()   # a call has started: the first thing said needs Parakeet
                self._send(json.dumps(phone.greeting(payload)).encode(), "application/json")
            elif self.path == "/phone/api/call/verdict":
                self._send(json.dumps(phone.call_verdict(payload), default=str).encode(), "application/json")
            # Decision 0063: the share sheet and the Siri Shortcut.
            elif self.path == "/phone/api/share":
                status, out = phone.share(payload, handle=phone.check(load_settings().home,
                                                                      self.headers.get(phone.HEADER)) or "")
                self._status_json(status, out)
            # Decision 0121: the two things her page writes, both to her own store.
            elif self.path == "/phone/api/donna/thumb":
                from estate.runtime.oracle import page as donna_page

                self._status_json(*donna_page.thumb(load_settings().home, payload))
            elif self.path == "/phone/api/donna/cancel":
                from estate.runtime.oracle import page as donna_page

                self._status_json(*donna_page.cancel(load_settings().home, payload))
            elif self.path == "/phone/api/donna/answer":
                from estate.runtime.oracle import page as donna_page

                self._status_json(*donna_page.answer(load_settings().home, payload))
            # Decision 0267: the phone's opt-in swipe trace, no personal data.
            elif self.path == "/phone/api/swipe-trace":
                self._status_json(*phone.swipe_trace(load_settings().home, payload))
            elif self.path == "/phone/api/ask":
                out = phone.ask(payload, handle=phone.check(load_settings().home,
                                                            self.headers.get(phone.HEADER)) or "")
                self._send(json.dumps(out, default=str).encode(), "application/json")
            else:
                self._status_json(404, {"ok": False, "error": "The phone door has no such route."})
            return True
        if self.headers.get(phone.HEADER) is not None:
            self._status_json(403, {"ok": False, "error": "A phone key reaches /phone/ only."})
            return True
        return False

    def _phone_verdict(self, path: str, payload: dict) -> tuple[int, dict]:
        """POST /phone/api/approvals/<id>/<verb>, reached only after
        _phone_post matched that prefix; the id and verb are read from the rest."""
        return phone.verdict(path, payload)

    def _donna_report(self, path: str) -> tuple[int, dict]:
        """GET /phone/api/donna/report/<id>, reached only after _phone_get
        matched that prefix; the id is read from the rest (decision 0121)."""
        from estate.runtime.oracle import page as donna_page

        return donna_page.report_at(load_settings().home, path)

    def do_GET(self):
        # Decision 0009: the phone door answers /phone/, and refuses a phone
        # key sent anywhere else, before any dashboard route runs.
        if self._phone_get():
            return
        if self.path == "/api/data":
            self._send(json.dumps(collect(), default=str).encode(), "application/json")
        elif self.path == "/api/session" or self.path.startswith("/api/session?"):
            # The two reads of chat history, for the hosted front door
            # (spec 007 D): ?action=list, and ?action=history&id=<session>.
            # The writes (new, switch) stay POST-only.
            from urllib.parse import parse_qs, urlparse

            q = parse_qs(urlparse(self.path).query)
            action = (q.get("action", [""])[0] or "").strip()
            out = (session_action({"action": action, "id": q.get("id", [""])[0]})
                   if action in ("list", "history", "state")
                   else {"error": "GET /api/session reads only: action=list, history or state"})
            self._send(json.dumps(out, default=str).encode(), "application/json")
        elif self.path == "/api/observability" or self.path.startswith("/api/observability?"):
            # Spec 012: the Observability page's turns, tools, memory, spend
            # and evals, read from this home's traces and ledger only.
            from urllib.parse import parse_qs, urlparse

            window = parse_qs(urlparse(self.path).query).get("window", ["7d"])[0]
            self._send(json.dumps(observability_data(window), default=str).encode(),
                       "application/json")
        elif self.path.startswith("/api/models"):
            from urllib.parse import parse_qs, urlparse

            prov = parse_qs(urlparse(self.path).query).get("provider", [None])[0]
            self._send(json.dumps(list_models(prov)).encode(), "application/json")
        elif self.path.startswith("/api/events"):
            from urllib.parse import parse_qs, urlparse

            raw = parse_qs(urlparse(self.path).query).get("cursor", [None])[0]
            cursor = int(raw) if raw and raw.lstrip("-").isdigit() else None
            self._send(json.dumps(events_since(cursor)).encode(), "application/json")
        elif self.path.startswith("/api/reveal"):
            from urllib.parse import parse_qs, unquote, urlparse

            rel = unquote(parse_qs(urlparse(self.path).query).get("path", [""])[0])
            self._send(json.dumps(reveal_path(rel)).encode(), "application/json")
        # dashboard v2: one read-only route per view (see ledger_data)
        elif self.path == "/api/turn-context" or self.path.startswith("/api/turn-context?"):
            from urllib.parse import urlparse

            self._send_ledger("turn-context", urlparse(self.path).query)
        elif self.path == "/api/traces/search" or self.path.startswith("/api/traces/search?"):
            # Decision 0013: turns found by words, tool, failure and date.
            from urllib.parse import parse_qs, urlparse

            from estate.ops import trace_search

            q = parse_qs(urlparse(self.path).query)

            def one(key: str) -> str:
                return (q.get(key, [""])[0] or "").strip()
            out = trace_search.search(load_settings().home, q=one("q"), tool=one("tool"),
                                      errors=one("errors") == "1", since=one("since"))
            self._send(json.dumps(out, default=str).encode(), "application/json")
        elif self.path.startswith("/api/turns/"):
            # Decision 0013: /api/turns/<id>/time, where one turn's time went
            self._turn_route(self.path)
        elif self.path == "/api/turns" or self.path.startswith("/api/turns?"):
            from urllib.parse import urlparse

            self._send_ledger("turns", urlparse(self.path).query)
        elif self.path == "/api/blob" or self.path.startswith("/api/blob?"):
            from urllib.parse import urlparse

            self._send_ledger("blob", urlparse(self.path).query)
        elif self.path == "/api/memory-ledger" or self.path.startswith("/api/memory-ledger?"):
            from urllib.parse import urlparse

            self._send_ledger("memory-ledger", urlparse(self.path).query)
        elif self.path == "/api/gate-audit" or self.path.startswith("/api/gate-audit?"):
            from urllib.parse import urlparse

            self._send_ledger("gate-audit", urlparse(self.path).query)
        elif self.path == "/api/search-audit" or self.path.startswith("/api/search-audit?"):
            from urllib.parse import urlparse

            self._send_ledger("search-audit", urlparse(self.path).query)
        elif self.path == "/api/cost-blocks" or self.path.startswith("/api/cost-blocks?"):
            from urllib.parse import urlparse

            self._send_ledger("cost-blocks", urlparse(self.path).query)
        elif self.path == "/api/skill-misses" or self.path.startswith("/api/skill-misses?"):
            from urllib.parse import urlparse

            self._send_ledger("skill-misses", urlparse(self.path).query)
        elif self.path == "/api/skill-usage":
            # Decision 0021: loads and outcomes per skill, read from the traces
            self._send_ledger("skill-usage", "")
        elif self.path == "/api/interchange" or self.path.startswith("/api/interchange?"):
            # The Interchange map: read from this home's traces, never written.
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            window = query.get("window", ["7d"])[0]
            compare = query.get("compare", ["0"])[0] == "1"
            self._send(json.dumps(interchange_data(window, compare), default=str).encode(),
                       "application/json")
        elif self.path == "/api/self" or self.path.startswith("/api/self?"):
            # The Alfred page: what Alfred knows about his own code.
            self._send(json.dumps(self_data(), default=str).encode(), "application/json")
        elif self.path == "/api/self/news" or self.path.startswith("/api/self/news?"):
            # What's new: the build journal, newest first (decision 0014).
            self._send(json.dumps(self_news_data(), default=str).encode(), "application/json")
        elif self.path == "/api/self/graph" or self.path.startswith("/api/self/graph?"):
            # The Graph page's self-memory cluster: nodes, edges and their layout.
            self._send(json.dumps(self_graph_data(), default=str).encode(), "application/json")
        elif self.path == "/api/corpus/thumbs":
            # The training record: which thumb each turn was given, and no text.
            self._send(json.dumps(corpus_thumbs(), default=str).encode(), "application/json")
        elif self.path == "/api/approvals":
            # Decision 0005: the writes waiting for the owner, and the ones decided.
            self._send(json.dumps(approvals_data(), default=str).encode(), "application/json")
        elif self.path == "/api/inbox":
            # Decision 0007: the sorted copy of the inbox, with no mail text in it.
            self._send(json.dumps(inbox_data(), default=str).encode(), "application/json")
        elif self.path == "/api/nudges":
            # Decision 0008: what the scheduled checks found. Nothing leaves the Mac.
            self._send(json.dumps(nudges_data(), default=str).encode(), "application/json")
        elif self.path == "/api/people":
            # Decision 0055: the people book, read from facts and promises only.
            self._send(json.dumps(people_data(), default=str).encode(), "application/json")
        elif self.path == "/api/builds":
            # Decision 0079: the Builds page, Fox's job board.
            self._send(json.dumps(builds_data(), default=str).encode(), "application/json")
        elif self.path == "/api/estate":
            # Decision 0086: the Estate's top bar, each agent's state and model.
            self._send(json.dumps(estate_data(), default=str).encode(), "application/json")
        elif self.path == "/api/command":
            # Decision 0088: the Command page, the Estate's landing page.
            self._send(json.dumps(command_data(), default=str).encode(), "application/json")
        elif self.path == "/api/logbook" or self.path.startswith("/api/logbook?"):
            # Decision 0089: the Traces page; ?turn=<id> picks the turn it opens.
            from urllib.parse import parse_qs, urlparse

            picked = parse_qs(urlparse(self.path).query).get("turn", [""])[0]
            self._send(json.dumps(logbook_data(picked), default=str).encode(), "application/json")
        elif self.path == "/api/estate-log" or self.path.startswith("/api/estate-log?"):
            # Decision 0215: the Estate log page; ?agent= and ?kind= filter it.
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            self._send(json.dumps(estate_log_data(query.get("agent", [""])[0],
                                                  query.get("kind", [""])[0]),
                                  default=str).encode(), "application/json")
        elif self.path == "/api/buildboard" or self.path.startswith("/api/buildboard?"):
            # Decision 0090: the Estate's Builds page; ?job=<id> picks the job it opens.
            from urllib.parse import parse_qs, urlparse

            picked = parse_qs(urlparse(self.path).query).get("job", [""])[0]
            self._send(json.dumps(buildboard_data(picked), default=str).encode(), "application/json")
        elif self.path == "/api/wiring":
            # Decision 0091: the Estate's Graph page, the wiring diagram.
            self._send(json.dumps(wiring_data(), default=str).encode(), "application/json")
        elif self.path == "/api/rooms":
            # Decision 0091: the Estate's Overview page, the rooms.
            self._send(json.dumps(rooms_data(), default=str).encode(), "application/json")
        elif self.path.startswith("/api/centre/") or self.path in (
                "/estate/manor", "/estate/wing", "/estate/library", "/estate/precinct"):
            self._centre_get()  # decision 0200: a room's command centre
        elif self.path.startswith(("/api/indepth/", "/estate/")):
            self._indepth_get()  # decision 0145: a room's in-depth page
        elif self.path == "/api/memorybook" or self.path.startswith("/api/memorybook?"):
            # Decision 0092: the Estate's Memory page; the query picks the
            # store listed, the search over it and the entry opened.
            from urllib.parse import parse_qs, urlparse

            asked = parse_qs(urlparse(self.path).query)
            store, q, entry = (asked.get(name, [""])[0] for name in ("store", "q", "entry"))
            self._send(json.dumps(memorybook_data(store, q, entry), default=str).encode(),
                       "application/json")
        elif self.path == "/api/switchboard":
            # Decision 0093: the Estate's Settings page.
            self._send(json.dumps(switchboard_data(), default=str).encode(), "application/json")
        elif self.path == "/api/fox":
            # Decision 0074: Fox's page, his own chats and his voice.
            self._send(json.dumps(fox_data(), default=str).encode(), "application/json")
        elif self.path == "/api/fox/voice/a":
            self._fox_ab("A")
        elif self.path == "/api/fox/voice/b":
            self._fox_ab("B")
        elif self.path == "/api/voice/oracle":
            # Decision 0157: Donna's and Gordon's voices, status and reference.
            self._send(json.dumps(peer_voice_status("oracle")).encode(), "application/json")
        elif self.path == "/api/voice/gordon":
            self._send(json.dumps(peer_voice_status("gordon")).encode(), "application/json")
        elif self.path == "/api/voice/oracle/ref":
            self._peer_ref("oracle")
        elif self.path == "/api/voice/gordon/ref":
            self._peer_ref("gordon")
        elif self.path == "/api/workshop-stats":
            # Decision 0022: the make workshop-stats table, as a page.
            self._send(json.dumps(workshop_stats_data(), default=str).encode(), "application/json")
        elif self.path == "/embed/chat" or self.path.startswith("/embed/chat?"):
            from urllib.parse import urlparse

            self._send(embed_page(self.headers.get(EMBED_ORIGINS_HEADER),
                                  embed_theme(urlparse(self.path).query)),
                       "text/html; charset=utf-8", no_cache=True)
        elif self.path.startswith("/static/"):
            self._serve_static(self.path)
        elif self.path.startswith("/api/"):
            # An /api/ path this server has no route for. Answering it with the
            # page's HTML (the catch-all below) made the view read HTML as
            # data and say only "not JSON". The usual cause is a server started
            # before a route was added: static files reload, Python does not.
            body = json.dumps({"error": "This dashboard server has no route for that /api/ "
                                        "path. It is probably running older code than the "
                                        "page: restart it.", "missing_route": True}).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send((STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")

    def _serve_static(self, path: str) -> None:  # the frontend files
        name = path.split("/static/", 1)[1].split("?")[0]
        target = (STATIC / name).resolve()
        if STATIC.resolve() not in target.parents or not target.is_file():
            self.send_response(404)
            self.end_headers()
            return
        ctype = STATIC_TYPES.get(target.suffix, "application/octet-stream")
        self._send(target.read_bytes(), ctype, no_cache=True)

    def do_POST(self):
        # Decision 0009: the phone door checks its own key, which a cross-site
        # page cannot send, so it is answered before the Origin check.
        length = int(self.headers.get("Content-Length", 0))
        if self._phone_post(length):
            return
        # Decision 0006: a POST from another page in the owner's browser, or
        # one to /api/ that is not JSON, is refused before anything runs.
        refusal = post_refusal(self.headers.get("Origin"), self.headers.get("Content-Type"),
                               self.server.server_address[1],
                               self.headers.get(EMBED_ORIGINS_HEADER),
                               api=self.path.startswith("/api/"))
        if refusal:
            body = json.dumps({"ok": False, "error": refusal}).encode()
            self.close_connection = True
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        # Decision 0013: /api/turns/<id>/promote keeps a turn as a fixture candidate.
        if self.path.startswith("/api/turns/"):
            self._turn_route(self.path, length)
            return
        # /api/voice takes the recorded audio as base64 inside JSON.
        if self.path == "/api/voice":
            import base64

            try:
                raw = base64.b64decode(json.loads(self.rfile.read(length) or "{}").get("audio") or "")
            except Exception:  # noqa: BLE001 -- a bad body is no audio
                raw = b""
            self._send(json.dumps(transcribe_audio(raw)).encode(), "application/json")
            return
        # /api/voice/stream: one piece of a call turn as he talks (decision 0048).
        if self.path == "/api/voice/stream":
            try:
                payload = json.loads(self.rfile.read(length) or "{}")
            except ValueError:
                payload = {}
            self._send(json.dumps(voice_stream(payload), default=str).encode(), "application/json")
            return
        # /api/voice/speak: a reply in the cloned voice, as WAV (ESTATE_TTS=mlx).
        if self.path == "/api/voice/speak":
            try:
                said = json.loads(self.rfile.read(length) or "{}")
                text, voice = str(said.get("text") or ""), str(said.get("voice") or "")
            except Exception:  # noqa: BLE001 -- a bad body is no text
                text, voice = "", ""
            status, body, ctype = speak_reply(text, voice)
            if status == 200:
                self._send(body, ctype)
            else:
                self._status_json(status, body)
            return
        # Call mode (estate/gateway/call.py): the line for a tool that starts,
        # and a spoken yes or no to a waiting write.
        if self.path == "/api/call/narrate":
            from estate.gateway import call

            payload = json.loads(self.rfile.read(length) or "{}")
            ask = payload.get("approval")
            line = call.ask_line(ask, bool(payload.get("fresh"))) if isinstance(ask, dict) else call.narrate(str(payload.get("tool") or ""))
            self._send(json.dumps({"line": line}).encode(), "application/json")
            return
        if self.path == "/api/call/verdict":
            payload = json.loads(self.rfile.read(length) or "{}")
            self._send(json.dumps(call_verdict(payload)).encode(), "application/json")
            return
        # /api/chat/stop: the Stop button. The running turn ends at its next
        # event (estate/runtime/stop.py); with no turn running it does nothing.
        if self.path == "/api/chat/stop":
            body = json.loads(self.rfile.read(length) or "{}")
            who = stop.FOX if body.get("agent") == stop.FOX else stop.ALFRED
            running = (fox_lock if who == stop.FOX else agent_lock).locked()
            job = body.get("job")
            if who == stop.FOX and isinstance(job, int):
                # decision 0211: one job of several; the others carry on
                running = job in fox_lock.held()
                if running:
                    stop.request_job(job)
            elif running:
                stop.request(who)
            self._send(json.dumps({"ok": True, "stopping": running}).encode(), "application/json")
            return
        # /api/chat/stream streams harness events (SSE) as the turn runs.
        if self.path == "/api/chat/stream":
            payload = json.loads(self.rfile.read(length) or "{}")
            message = (payload.get("message") or "").strip()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            def emit(kind, ev):
                try:   # decision 0017: named as every channel names it
                    self.wfile.write(f"data: {json.dumps(door.envelope(kind, ev), default=str)}\n\n".encode())
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the browser navigated away mid-stream — fine

            if not message:
                emit("done", {"error": "empty message"})
                return
            try:
                # Call mode sends channel "voice": the reply is shaped to be
                # heard, short and plain (decision 0019), and the prompt asks
                # for speech (decision 0032). Nothing else is taken.
                call_turn = payload.get("channel") == "voice"
                chat_stream(message, emit, key=str(payload.get("idempotency_key") or ""),
                            source="voice" if call_turn else "dashboard", spoken=call_turn,
                            resume=bool(payload.get("resume")), plain=bool(payload.get("plain")),
                            agent=str(payload.get("agent") or ""),
                            to=str(payload.get("to") or ""))
            except Exception as exc:  # surface as a terminal event, don't 500
                emit("done", {"error": error_text(exc)})
            return
        if self.path == "/api/graph/stream":
            payload = json.loads(self.rfile.read(length) or "{}")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            def emit(kind, ev):
                try:
                    self.wfile.write(f"data: {json.dumps({'kind': kind, **ev}, default=str)}\n\n".encode())
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
            graph_stream(payload, emit)
            return
        # Decision 0005: the owner's verdict on one queued write. The id is in
        # the path, so this is a prefix, read by the handler's own method.
        if self.path.startswith("/api/approvals/"):
            self._approval_verdict(self.path, length)
            return
        # Decision 0093: the four routes that change a setting note the change.
        routes = {"/api/chat": None, "/api/memory": memory_action,
                  "/api/settings": noting("/api/settings", apply_settings),
                  "/api/query": run_query, "/api/session": session_action,
                  "/api/pin": noting("/api/pin", pin_action),
                  "/api/connections": None, "/api/connections/test": None,
                  "/api/providers": None,
                  "/api/turn-evals/judge": judge_turn,
                  "/api/skill-miss": skill_miss_action, "/api/ablation": ablation_action,
                  "/api/charter": charter_action,
                  "/api/route": noting("/api/route", route_action),
                  "/api/self/lesson/confirm": self_lesson_confirm,
                  "/api/self/lesson/retire": self_lesson_retire,
                  "/api/self/recipe/confirm": self_recipe_confirm,
                  "/api/self/recipe/retire": self_recipe_retire,
                  "/api/corpus/label": corpus_label,
                  "/api/ladder": noting("/api/ladder", ladder_action),
                  "/api/approval-rules": approval_rules_action,
                  "/api/nudges/seen": nudges_seen,
                  "/api/fox/voice": fox_voice_action,
                  "/api/voice/consent": peer_voice_consent,
                  "/api/talk-model": talk_model_action}
        if self.path not in routes:
            self.send_response(404)
            self.end_headers()
            return
        payload = json.loads(self.rfile.read(length) or "{}")
        try:
            if self.path == "/api/chat":
                message = (payload.get("message") or "").strip()
                out = chat(message) if message else {"error": "empty message"}
            elif self.path == "/api/connections":
                result = apply_integration(payload.get("key", ""), payload.get("values") or {},
                                           tuple(payload.get("clear") or ()), force=bool(payload.get("force")))
                if result.ok and payload.get("key") == "notion":
                    invalidate_notion_cache()
                out = asdict(result)
            elif self.path == "/api/connections/test":
                out = asdict(test_integration(payload.get("key", "")))
            elif self.path == "/api/providers":
                # A payload that only toggles availability goes to the enable/
                # disable path; everything else is the existing provider apply.
                if "disabled" in payload and set(payload) <= {"provider", "disabled"}:
                    out = asdict(apply_provider_disabled(payload.get("provider", ""),
                                                         disabled=bool(payload["disabled"])))
                else:
                    out = asdict(apply_provider(**payload))
            else:
                out = routes[self.path](payload)
        except Exception as exc:  # surface, don't 500 — the browser shows it
            out = {"error": f"{type(exc).__name__}: {exc}"}
        if self.path == "/api/talk-model" and not out.get("ok"):
            self._status_json(400, out)
            return
        self._send(json.dumps(out, default=str).encode(), "application/json")

    def _fox_ab(self, letter: str) -> None:
        """One side of Fox's blind A/B as WAV, or a JSON 404 (decision 0074)."""
        audio = fox_ab_audio(letter)
        if audio is None:
            self._status_json(404, {"ok": False, "error": "No A/B yet."})
        else:
            self._send(audio, "audio/wav")

    def _peer_ref(self, agent: str) -> None:
        """Donna's or Gordon's reference clip as WAV, or a JSON 404 (decision 0157)."""
        audio = peer_voice_ref(agent)
        if audio is None:
            self._status_json(404, {"ok": False, "error": "No reference clip yet."})
        else:
            self._send(audio, "audio/wav")

    def log_message(self, *args):  # keep the terminal quiet
        pass


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def bind_host() -> str:
    """Where the dashboard listens. Loopback unless told otherwise.

    A container has to answer on its own address, so this is configurable —
    but the dashboard has no authentication and its SQL console runs
    arbitrary SQL, so leaving loopback prints a warning to the terminal that
    chose it.
    """
    host = os.getenv("ESTATE_DASHBOARD_HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host not in LOOPBACK:
        print(f"warning: ESTATE_DASHBOARD_HOST={host} — the dashboard has no "
              f"authentication and its SQL console runs arbitrary SQL. "
              f"Only do this behind something that authenticates.")
    return host


# Where the owner's command-line tools live (gh in ~/.local/bin, Homebrew's
# in /opt/homebrew/bin). Run by launchd, the dashboard starts with the bare
# system PATH and cannot find gh, so Fox's PRs could not open (2026-12-11).
USER_BIN_DIRS = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")


def with_user_bins(path: str, dirs=USER_BIN_DIRS, exists=os.path.isdir) -> str:
    """PATH with each existing user tool folder appended once, after what was
    already there, so nothing already on PATH is shadowed."""
    parts = [p for p in path.split(os.pathsep) if p]
    for d in dirs:
        d = os.path.expanduser(d)
        if d not in parts and exists(d):
            parts.append(d)
    return os.pathsep.join(parts)


def main() -> None:
    os.environ["PATH"] = with_user_bins(os.environ.get("PATH", ""))
    from estate.ops import fds
    fds.raise_limit()   # decision 0246: macOS starts a process at 256
    fds.check()
    # Port precedence: ESTATE_DASHBOARD_PORT, then the conventional PORT (used by
    # deploy platforms and IDE preview panes), then 7777. If it's taken, walk on.
    base = int(os.getenv("ESTATE_DASHBOARD_PORT") or os.getenv("PORT") or PORT)
    # Resolved once, above the walk: the environment cannot change between
    # iterations, and bind_host() prints the off-loopback security warning. Ten
    # busy ports used to print it ten times, which teaches people to skip it.
    host = bind_host()
    from estate.config import home_notice
    if notice := home_notice():
        print(notice)
    for port in range(base, base + 10):  # walk past a busy port instead of crashing
        try:
            server = Server((host, port), Handler)
        except OSError:
            print(f"port {port} busy, trying {port + 1}…")
            continue
        # One owner for gateway lifecycle: configuration saves can now stop and
        # restart a bot in-process instead of requiring a dashboard restart.
        from estate.gateway.discord import start_in_background as start_discord
        from estate.gateway.supervisor import GatewaySupervisor
        from estate.gateway.whatsapp import start_in_background as start_whatsapp
        from estate.integrations import (
            INTEGRATIONS,
            register_gateway_reloader,
            register_gateway_status_provider,
        )

        # Read the Claude plan's model list once in the background, so the
        # model menus have it without waiting (plan_route.list_models).
        if plan_route.available():
            threading.Thread(target=lambda: plan_route.list_models(load_settings().home),
                             daemon=True).start()
        gateway_items = [item for item in INTEGRATIONS if item.reload.value == "gateway"]
        supervisor = GatewaySupervisor(
            {"discord": start_discord, "whatsapp": start_whatsapp},
            {item.key: tuple(field.name for field in item.env) for item in gateway_items},
        )
        register_gateway_status_provider(supervisor.status)
        register_gateway_reloader(supervisor.reconcile)
        supervisor.reconcile()
        # Decision 0008: scheduled checks, one daemon thread, only when
        # ESTATE_SCHEDULER=on. An ask check's turn waits for no one: if a chat
        # holds agent_lock, it is skipped until the next tick.
        from estate.runtime import scheduler
        # Decision 0034: with ESTATE_ON_DEMAND=on, idle helper services
        # (estate/services.toml) are stopped after their idle_minutes.
        if services.start_reaper():
            print("On-demand services on (ESTATE_ON_DEMAND=on): idle helpers stop after 30 minutes.")
        if scheduler.start(load_settings().home,
                           turn=scheduler.locked_turn(agent_lock, scheduler_respond)):
            print("Scheduled checks on (ESTATE_SCHEDULER=on); nudges stay on this Mac.")
        # Decision 0076: a merge's restart ends here; mark its job live or
        # failed once the supervisor's smoke check has spoken.
        threading.Thread(target=_settle_ships, name="ship-settle", daemon=True).start()
        # Decision 0226: a verdict held when the dashboard stopped runs now
        threading.Thread(target=resume_held, name="verdict-resume", daemon=True).start()
        threading.Thread(target=_fox_watchdog, name="fox-watchdog", daemon=True).start()
        if load_settings().apple_tools:   # decision 0276: a hidden permission prompt, found at start
            threading.Thread(target=_apple_prompt_probe, name="apple-probe", daemon=True).start()
        if (resumed := fox_resume()):
            print(f"Fox resumes job(s) {resumed}, caught by the restart.")
        print(f"Alfred dashboard → http://localhost:{port}  (Ctrl-C to stop)")
        try:
            server.serve_forever()
        finally:
            supervisor.shutdown()
        return
    raise SystemExit(f"no free port in {base}–{base + 9}")


if __name__ == "__main__":
    main()
