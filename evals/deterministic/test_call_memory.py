"""DETERMINISTIC EVAL: a call stays fast and about him (decision 0065).

On 2026-12-09 every call turn re-sent the workshop's coding briefs and
reports (33,000 to 45,000 tokens), waited two seconds for the memory gate's
model call, and answered "what do you know about me" from coding notes.
"""

from __future__ import annotations

from evals.helpers import ScriptedClient, make_alfred, response, text_block


def test_a_workshop_turn_is_logged_but_never_joins_the_window(tmp_path):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    app.session.add_exchange("hello", "Good evening.", source="dashboard")
    app.session.add_exchange("Build the thing. " * 500, "Built. " * 500, source="workshop")
    window = " ".join(m["content"] for m in app.session.history)
    assert "Good evening." in window
    assert "Build the thing." not in window and "Built." not in window
    rows = app.memory.conn.execute("SELECT source FROM chat_log").fetchall()
    assert [r["source"] for r in rows].count("workshop") == 2   # still logged


def test_a_reloaded_session_leaves_workshop_turns_out(tmp_path):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    app.session.add_exchange("hello", "Good evening.", source="phone")
    app.session.add_exchange("a coding brief", "a coding report", source="workshop")
    app.session.switch(app.session.session_id)
    window = " ".join(m["content"] for m in app.session.history)
    assert "Good evening." in window and "coding" not in window


def test_a_call_turn_makes_no_gate_call_and_still_gets_his_facts(tmp_path):
    sent = []

    class Recorder(ScriptedClient):
        def _create(self, **kwargs):
            sent.append(kwargs)
            return self._script.pop(0)

    # one model call only: the loop's. A gate call would pop it first and
    # leave the loop with nothing.
    app = make_alfred(tmp_path / "home", client=Recorder([response([text_block("HPE, sir.")])]))
    app.memory.facts.add("work", "Vinay works at HPE on sustainability and AI strategy.")
    result = app.respond("What do I do for work?", spoken=True)
    assert result.reply == "HPE, sir."
    assert len(sent) == 1
    assert "Vinay works at HPE" in str(sent[0].get("system"))
    assert app.memory.last_retrieval["by"] == "call"


def test_a_typed_turn_still_asks_the_gate():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[2] / "estate" / "runtime" / "session.py").read_text()
    assert "quick = spoken_now and" in src
    assert "else self.memory.gated_retrieve(user_message, notify=notify)" in src


def test_the_phone_asks_for_the_next_line_while_this_one_plays():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "phone"
          / "phone.js").read_text()
    drain = js[js.index("async function phDrain("):js.index("function phAhead(")]
    assert drain.index("PHC.say.slice(0, PH_AHEAD).forEach(phAhead);") < drain.index("await phSay(line.text, line.wav, line.ahead);")
    # decision 0074: every speech request names its voice
    assert 'ahead || phApi("/phone/api/voice/speak", {text, voice: phCallVoice(), ...phTiming()})' in js
    assert "line.ahead.catch(() => {});" in js
