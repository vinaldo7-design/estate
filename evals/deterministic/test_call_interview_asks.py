"""DETERMINISTIC EVAL: calls listen to the end, and the interview asks only
what is missing (decision 0069). Offline: no model, no network, no audio.

The owner's call of 2026-12-10 at 10:07 UTC, bug by bug:

1b. speech in progress when Alfred takes the floor is kept as the next turn,
    never dropped (phKeepUnfinished, called from phDrain)
2.  the first-interview skill reads SOUL.md, YOU.md and his facts first, says
    what it skips, and never asks how to address him while SOUL.md sets it
3.  the appended approval lines are never spoken on a call; an interview
    holds its asks and asks once at its end; one yes settles them all
4.  "stop" ends an interview at once on the phone, interview replies are two
    sentences on a call, and the call screen says only a tap stops him on Speaker

1a (the end-of-turn bars) is pinned in test_hearing.py and test_phone_hearing.py.
The node tests skip where node is not installed; the source checks always run.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from estate.gateway import call
from estate.memory.procedural.loader import SkillLoader
from estate.ops import dashboard, phone
from estate.runtime import approvals, style
from evals.helpers import js_function as _body
from evals.helpers import run_node as _node

ROOT = Path(__file__).resolve().parents[2]
PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CALL_JS = (ROOT / "estate" / "ops" / "static" / "js" / "call.js").read_text(encoding="utf-8")


def _run(names, expr: str):
    """The named phone.js functions, then one expression printed as JSON."""
    src = "\n".join(_body(PHONE_JS, n) for n in names)
    return _node(src + f"\nconsole.log(JSON.stringify({expr}));")


# ---- 1b. nothing he says is dropped ------------------------------------------------

def _keep(state: dict):
    return _node("const PH_MIN_MS = 350;\n" + _body(PHONE_JS, "phKeepUnfinished") + f"""
const PHC = Object.assign({{heard: 0, quiet: 0, speech: [], barged: false}}, {json.dumps(state)});
const sent = []; let over = 0;
function phTurnOver(){{ over++; PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; }}
function phUtterance(audio){{ sent.push(audio); }}
const kept = phKeepUnfinished();
console.log(JSON.stringify({{kept, sent, over}}));""")


def test_words_in_progress_when_he_takes_the_floor_become_the_next_turn():
    got = _keep({"heard": 900, "quiet": 100, "speech": ["a", "b", "c"]})
    assert got == {"kept": True, "sent": [["a", "b", "c"]], "over": 1}


def test_a_cough_or_a_barge_in_is_not_kept_this_way():
    assert _keep({"heard": 300, "quiet": 0, "speech": ["a"]})["kept"] is False
    assert _keep({"heard": 900, "quiet": 0, "speech": ["a"], "barged": True})["kept"] is False
    assert _keep({})["sent"] == []


def test_the_floor_is_taken_only_after_the_unfinished_words_are_kept():
    drain = _body(PHONE_JS, "phDrain")
    assert "phKeepUnfinished();" in drain
    assert drain.index("phKeepUnfinished();") < drain.index("PHC.saying = true;") < drain.index("phRelease()")
    keep = _body(PHONE_JS, "phKeepUnfinished")
    assert "phUtterance(audio)" in keep and "PH_MIN_MS" in keep


# ---- 2. the interview asks only about gaps -------------------------------------------

def _skill():
    (skill,) = [s for s in SkillLoader([ROOT / "skills"]).skills if s.name == "first-interview"]
    return skill


def test_the_interview_reads_what_it_knows_before_the_first_question():
    body = _skill().body
    first = body[:body.index("## The shape")]
    for must in ("SOUL.md", "YOU.md", "`search_memory`", "never asks what you already know"):
        assert must in first, must
    assert "SOUL.md says what to call him: never ask it then" in first
    assert "say which topics you are skipping" in body
    assert "Skip it while SOUL.md sets it." in body
    assert "Never ask what SOUL.md, YOU.md or his facts already answer." in body


def test_the_triggers_are_unchanged():
    skill = _skill()
    assert skill.description == "First interview: an onboarding interview (or intake)."
    assert skill.body.splitlines()[0].startswith(
        'Use when the owner asks for his first interview, onboarding interview or intake interview')


# ---- 3. exactly one ask on a call -----------------------------------------------------

NOTE_STARTS = ("Waiting for your approval:", "Drafted for you to send yourself:")


def test_the_cut_matches_the_lines_the_mac_appends():
    src = inspect.getsource(approvals.waiting_note)
    for start in NOTE_STARTS:
        assert start in src
        assert start in _body(PHONE_JS, "phBeforeNote") and start in _body(CALL_JS, "callBeforeNote")


def test_the_approval_note_is_never_spoken():
    reply = ('Master Nair it is, sir. How formal shall I be?\n\nWaiting for your approval: request 8, '
             'New fact (vinay): "Call him Master Nair."')
    got = _run(["phBeforeNote"], f"phBeforeNote({json.dumps(reply)})")
    assert got == "Master Nair it is, sir. How formal shall I be?\n"
    assert _run(["phBeforeNote"], 'phBeforeNote("No note here.")') == "No note here."


def test_the_phone_cuts_the_note_wherever_the_reply_arrives():
    send = _body(PHONE_JS, "phCallSend")
    assert "phBeforeNote(whole)" in send and "if (hushed) return;" in send
    assert "PHC.replied || hushed ?" in send and "phBeforeNote(told ? said" in send
    assert "callSpeak(callBeforeNote(reply))" in CALL_JS


def test_the_call_prompt_tells_alfred_not_to_announce_approvals():
    assert "Never say that something is waiting for approval" in style.CALL_ASKS
    src = inspect.getsource(__import__("estate.runtime.session", fromlist=["Session"]))
    assert "style.SPOKEN + style.CALL_ASKS" in src


def test_the_skill_never_mentions_approval_after_each_answer():
    body = _skill().body
    assert "Do not mention approval after each answer." in body
    assert "On a call never mention it at all" in body


def test_an_interview_holds_its_asks_until_it_ends():
    after = _body(PHONE_JS, "phAfterTurn")
    assert "await phNextAsk();" in after   # it skips held memory writes itself
    assert "phInterviewOver(PHC.lastReply)" in after
    heard = _body(PHONE_JS, "phHeardText")
    assert "phStartsInterview(text)" in heard and "phLatestApproval()" in heard
    end = _body(PHONE_JS, "phEndInterview")
    assert "PHC.ask = {id: ids[0], ids" in end and "phSpeak(phInterviewAsk(" in end
    assert '"/phone/api/call/verdict", {id: PHC.ask.id, ids, text}' in heard   # the one yes goes to every held id


def test_the_last_line_the_skill_writes_is_the_one_the_phone_listens_for():
    body = _skill().body
    assert 'Begin the last reply with "That\'s the interview done."' in body
    assert _run(["phInterviewOver"], "[phInterviewOver(\"That's the interview done. Four saved.\"), "
                "phInterviewOver(\"That’s the interview done.\"), phInterviewOver(\"Interview, 4 of about 20\")]") \
        == [True, True, False]


@pytest.mark.parametrize("text, starts", [
    ("I want you to start my first interview.", True),
    ("Continue my first interview", True),
    ("start my interview", True),
    ("help me prepare for my job interview", False),
    ("what's on my calendar", False),
])
def test_which_messages_start_an_interview_on_the_phone(text, starts):
    assert _run(["phStartsInterview"], f"phStartsInterview({json.dumps(text)})") is starts


def test_the_one_ask_is_short_and_counts():
    got = _run(["phInterviewAsk"], "[phInterviewAsk(4, true), phInterviewAsk(1, false), phInterviewAsk(0, true)]")
    assert got == ["Interview stopped. 4 answers are waiting for your one yes. Shall I keep them all?",
                   "One answer is waiting for your yes. Shall I keep it?",
                   "Interview stopped. Nothing is waiting for your yes."]


def _phone_memory(names=("phIsMemory",)):
    return re.search(r"^const PH_MEMORY_TOOLS = .*$", PHONE_JS, re.MULTILINE).group(0) + "\n" + \
        "\n".join(_body(PHONE_JS, n) for n in names)


def test_only_memory_writes_queued_since_the_interview_began_are_held():
    d = {"requests": [{"id": 9, "status": "pending", "tool": "save_note"},
                      {"id": 7, "status": "pending", "tool": "update_soul"},
                      {"id": 10, "status": "pending", "tool": "send_message"},
                      {"id": 11, "status": "pending", "tool": "move_to_trash"},
                      {"id": 12, "status": "pending", "tool": "create_event"},
                      {"id": 5, "status": "pending", "tool": "save_note"},
                      {"id": 8, "status": "approved", "tool": "save_note"}]}
    assert _node(_phone_memory(("phIsMemory", "phHeldIds"))
                 + f"\nconsole.log(JSON.stringify(phHeldIds({json.dumps(d)}, 6)));") == [7, 9]


def test_the_phone_and_the_mac_agree_on_what_a_memory_write_is():
    # runs without node: the phone's list is the approvals module's own set
    line = re.search(r"^const PH_MEMORY_TOOLS = \[(.*)\];$", PHONE_JS, re.MULTILINE)
    assert line and set(json.loads(f"[{line.group(1)}]")) == set(approvals.MEMORY_TOOLS)
    assert "&& phIsMemory(r)" in _body(PHONE_JS, "phHeldIds")
    ask = _body(PHONE_JS, "phNextAsk")
    assert "PHC.interview && phIsMemory(r) && r.id > PHC.interview.since" in ask and "!held(r)" in ask


def test_a_draft_message_during_an_interview_is_asked_on_its_own():
    script = _phone_memory() + "\nasync " + _body(PHONE_JS, "phNextAsk") + """
const PHC = {on: true, ask: null, since: 0, asked: new Set(), fresh: new Set(), interview: {since: 6}};
const spoken = [];
const d = {requests: [{id: 7, status: "pending", tool: "save_note"},
                      {id: 8, status: "pending", tool: "send_message", summary: "Text Amma"}]};
async function phLoadApprovals(){ return d; }
function phAskCard(){}
function phSpeak(t){ spoken.push(t); }
function phApi(){ return Promise.resolve({json: () => ({line: "Send it?"})}); }
(async () => {
  await phNextAsk();
  const first = PHC.ask && PHC.ask.id;
  PHC.ask = null;
  await phNextAsk();   // the save_note is still held for the one yes
  console.log(JSON.stringify({first, second: PHC.ask && PHC.ask.id, spoken}));
})();"""
    assert _node(script) == {"first": 8, "second": None, "spoken": ["Send it?"]}


@pytest.fixture
def _all_memory(monkeypatch):
    monkeypatch.setattr(dashboard, "_pending_memory_write", lambda rid: True)


def test_one_yes_settles_every_held_request(monkeypatch, _all_memory):
    seen = []
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, body: seen.append((rid, verb)) or {"ok": True})
    out = dashboard.call_verdict({"ids": [7, 9, 11], "text": "yes please"})
    assert seen == [(7, "approve"), (9, "approve"), (11, "approve")]
    assert out["ok"] and out["line"] == "Done. All 3 kept."


def test_a_batch_never_settles_a_write_that_is_not_memory(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "_pending_memory_write", lambda rid: rid != 9)
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, body: seen.append(rid) or {"ok": True})
    out = dashboard.call_verdict({"ids": [7, 9, 11], "text": "yes"})
    assert seen == [7, 11] and out["skipped"] == [9]
    assert out["line"] == "Done. All 2 kept. 1 other request is not an interview answer, so I'll ask about it on its own."
    seen.clear()
    only = dashboard.call_verdict({"ids": [9], "text": "yes"})
    assert seen == [] and only["skipped"] == [9]
    assert only["line"] == "1 other request is not an interview answer, so I'll ask about it on its own."
    # a single id (its own ask) is not a batch, and is settled whatever its tool
    dashboard.call_verdict({"id": 9, "text": "yes"})
    assert seen == [9]


def test_the_server_reads_the_queue_for_what_a_batch_may_settle(tmp_path, monkeypatch):
    store = approvals.Store(tmp_path)
    note = store.queue("save_note", {"subject": "vinay", "content": "Call him Master Nair."})
    draft = store.queue("send_message", {"to": "Amma", "body": "Home on the 16th."})
    done = store.queue("update_soul", {"rule": "Be brief."}, status="approved")
    agent = type("A", (), {"settings": type("S", (), {"home": tmp_path})()})()
    monkeypatch.setattr(dashboard, "get_agent", lambda: agent)
    assert dashboard._pending_memory_write(note) is True
    assert dashboard._pending_memory_write(draft) is False
    assert dashboard._pending_memory_write(done) is False
    assert dashboard._pending_memory_write(999) is False


def test_one_failure_in_the_batch_is_said_plainly(monkeypatch, _all_memory):
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, body: {"ok": rid != 9, "error": "gone"})
    out = dashboard.call_verdict({"ids": [7, 9], "text": "yes"})
    assert not out["ok"]
    assert out["line"] == "1 of 2 kept. 1 didn't go through: they are still on the Approvals page."


def test_a_single_id_still_works_as_before(monkeypatch):
    monkeypatch.setattr(dashboard, "approval_verdict", lambda rid, verb, body: {"ok": True})
    assert dashboard.call_verdict({"id": 4, "text": "no"})["line"] == "Very well, I won't."
    assert dashboard.call_verdict({"id": 4, "text": "what was that?"})["verb"] is None


def test_a_batch_already_settled_by_hand_is_said_so(monkeypatch):
    monkeypatch.setattr(dashboard, "approval_verdict", lambda *a: pytest.fail("nothing to settle"))
    assert dashboard.call_verdict({"id": 7, "ids": [], "text": "yes"})["line"] == "Those are all settled already."


def test_a_batch_ask_never_gets_stuck():
    heard = _body(PHONE_JS, "phHeardText")
    # only ids still waiting are sent, and an answer that is not a yes or no lets the call go on
    assert "phHeldIds(await phLoadApprovals(), 0).filter(id => PHC.ask.ids.includes(id))" in heard
    assert "if (PHC.ask && PHC.ask.ids && !(v && v.verb)){ PHC.ask = null; phAskCard(); }" in heard
    # settling any of them on the Approvals tab ends the batch ask too
    assert "(PHC.ask.ids || []).includes(id)" in _body(PHONE_JS, "phVerdict")
    # a finished interview's last line never ends the next one
    assert 'PHC.lastReply = ""; PHC.interview = {since:' in heard
    end = _body(PHONE_JS, "phEndInterview")
    assert 'PHC.lastReply = "";' in end and "if (stopped && PH.busy) phInterrupt();" in end


def test_text_only_replies_keep_the_mic_and_nothing_is_split_off():
    guard = next(line for line in _body(PHONE_JS, "phKeepUnfinished").splitlines() if "return false;" in line)
    assert 'PHC.voiceOff === "off"' in guard
    assert _keep({"heard": 900, "quiet": 0, "speech": ["a"], "voiceOff": "off"})["kept"] is False


def test_settled_line_for_a_no():
    assert call.settled_line("decline", 3) == "Very well. None of the 3 kept."


# ---- 4. stop, short replies, and the Speaker hint ------------------------------------

@pytest.mark.parametrize("text, stops", [
    ("Stop.", True),
    ("stop", True),
    ("Okay, that's enough.", True),
    ("That's done", True),
    ("Enough", True),
    ("Alfred, please end the interview now.", True),
    ("stop asking about work and ask about my family", False),
    ("I usually stop by the gym after work", False),
    ("My mum is called Enough", False),
])
def test_which_words_stop_the_interview(text, stops):
    assert _run(["phStopsInterview"], f"phStopsInterview({json.dumps(text)})") is stops


def _js_regexes(name: str) -> list:
    """The regex literals in one phone.js function, compiled in Python (the
    ones used here mean the same in both), so they are tested without node."""
    body = _body(PHONE_JS, name)
    return [re.compile(m) for m in re.findall(r"return /(.+?)/\.test\(t\)|\|\| /(.+?)/\.test\(t\)", body)
            for m in m if m]


def test_the_stop_and_start_patterns_without_node():
    stop, start = _js_regexes("phStopsInterview"), _js_regexes("phStartsInterview")
    assert len(stop) == 2 and len(start) == 2

    def stops(t):   # the normalising in phStopsInterview, step for step
        t = re.sub(r"\s+", " ", re.sub(r"[^a-z' ]", " ", t.lower().replace("’", "'"))).strip()
        t = re.sub(r"^(?:(?:alfred|ok|okay|right|um|uh|well|so)\s+)+", "", t)
        t = re.sub(r"(?:\s+(?:please|alfred|thanks|now))+$", "", t)
        return any(r.search(t) for r in stop)
    assert stops("Stop.") and stops("Okay, that's enough.") and stops("Alfred, please end the interview now.")
    assert not stops("stop asking about work and ask about my family")
    assert not stops("I usually stop by the gym after work")
    assert any(r.search("i want you to start my first interview.") for r in start)
    assert not any(r.search("help me prepare for my job interview") for r in start)


def test_stop_is_handled_on_the_phone_before_any_model_turn():
    heard = _body(PHONE_JS, "phHeardText")
    stop = heard.index("phStopsInterview(text)")
    assert "await phEndInterview(true); return;" in heard[stop:stop + 120]
    assert stop < heard.index("if (PH.busy)") < heard.index("phCallSend(text)")


def test_interview_replies_on_a_call_are_two_sentences_at_most():
    assert "On a call, the whole reply is two sentences at most" in _skill().body


def test_no_tap_stops_me_line_shows_while_he_speaks():
    """Mr Nair, 2026-12-11: no "only a tap stops me" notice in the chat or on a call."""
    assert "PH_SPEAKER_TAP" not in PHONE_JS and "PH_HANDSET_TAP" not in PHONE_JS
    assert "tap stops me" not in PHONE_JS.lower() and "tap anywhere to stop me" not in PHONE_JS
    script = ('const PH_WAKE = "w", PH_HEAR = "h", PH_VOICE_OFF = "v";\n'
              "const el = {textContent: '', hidden: true}; function phEl(){ return el; }\n"
              + _body(PHONE_JS, "phHintNow") + """
let PHC;
const out = [];
for (const s of [{saying: true, handset: false}, {saying: true, handset: true}, {saying: false, handset: false}]){
  PHC = Object.assign({on: true, stuck: false, unheard: null, voiceOff: ""}, s);
  phHintNow(); out.push(el.hidden ? "" : el.textContent);
}
console.log(JSON.stringify(out));""")
    assert _node(script) == ["", "", ""]
