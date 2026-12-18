"""DETERMINISTIC EVAL: the phone call hears as he talks (decision 0049).

  1. Each end-of-turn decision is a trace record: score, silence, what decided it.
  2. The stream route writes that record to the day's trace, from either door.
  3. The phone door has a stream route behind its key, the dashboard's own code.
  4. phone.js streams pieces with the same numbers as hearing.py, ends on the
     server's "end", and never gathers his echo for Parakeet.

No model, no real home: fakes and tmp folders. The page's behaviour is run in
headless Chromium by evals/e2e/test_dashboard.py, since node is not always here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from estate.gateway import hearing
from estate.gateway.hearing import Hearing
from estate.ops import dashboard, phone, tracing
from evals.deterministic.test_hearing import FakeStream, FakeTurn
from evals.helpers import js_function as _body

ROOT = Path(__file__).resolve().parents[2]
PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")


# ---- 1. the record ---------------------------------------------------------------

def test_a_piece_with_nothing_decided_is_not_recorded():
    assert hearing.turn_record({"decision": "listen", "score": None, "text": "hi"}, 0) is None


def test_a_hold_is_recorded_with_its_score_so_the_threshold_can_be_tuned():
    got = hearing.turn_record({"decision": "hold", "score": 0.4123, "text": "so I was thinking"},
                              255.4, door="phone")
    assert got == {"door": "phone", "decision": "hold", "score": 0.412, "silence_ms": 255,
                   "by": "model", "threshold": hearing.SURE_AT, "words": 4}
    late = hearing.turn_record({"decision": "hold", "score": 0.4, "text": "so"}, 1100)
    assert late["threshold"] == hearing.FINISHED_AT   # the bar that applied (decision 0069)


def test_an_end_says_what_decided_it():
    by_model = hearing.turn_record({"decision": "end", "score": 0.8, "text": "what time is it",
                                    "timing_ms": 310}, 200)
    assert by_model["by"] == "model" and by_model["score"] == 0.8 and by_model["timing_ms"] == 310
    assert by_model["door"] == "dashboard"
    cap = hearing.turn_record({"decision": "end", "score": None, "text": "um"}, 2500)
    assert cap["by"] == "cap" and cap["score"] is None and cap["words"] == 0   # fillers are not words
    wait = hearing.turn_record({"decision": "end", "score": None, "text": "right"}, 700)
    assert wait["by"] == "fixed wait"


def test_the_record_holds_no_words_he_said():
    got = hearing.turn_record({"decision": "end", "score": 0.9, "text": "my bank pin is 1234"}, 300)
    assert "bank" not in json.dumps(got) and "1234" not in json.dumps(got)


# ---- 2. the stream route writes it -----------------------------------------------

def _stream(monkeypatch, tmp_path, scores):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ESTATE_HOME", str(home))
    monkeypatch.setattr(hearing, "available", lambda: True)
    monkeypatch.setattr(dashboard, "_parakeet_model", lambda: object())
    monkeypatch.setattr(dashboard, "_new_hearing",
                        lambda: Hearing(FakeStream(["what", "what time is it"]), FakeTurn(scores)))
    monkeypatch.setattr(dashboard, "pcm_wav_16k", lambda raw: [0.0] * 100)
    monkeypatch.setattr(dashboard, "_hearings", {})
    return home


def _trace(home: Path) -> list[dict]:
    lines = []
    for path in sorted((home / "traces").glob("*.jsonl")):
        lines += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line.get("type") == "end_of_turn"]


def test_each_decision_on_the_stream_lands_in_the_trace(monkeypatch, tmp_path):
    home = _stream(monkeypatch, tmp_path, [0.3, 0.8])
    assert dashboard.voice_stream({"call": "c1-0", "audio": "UklGRg==", "silence_ms": 0})["decision"] == "listen"
    assert _trace(home) == []                                       # nothing was decided
    assert dashboard.voice_stream({"call": "c1-0", "audio": "UklGRg==", "silence_ms": 210})["decision"] == "hold"
    out = dashboard.voice_stream({"call": "c1-0", "audio": "UklGRg==", "silence_ms": 1030})
    assert out["decision"] == "end"
    got = _trace(home)
    assert [(r["decision"], r["score"], r["silence_ms"], r["door"]) for r in got] == [
        ("hold", 0.3, 210, "dashboard"), ("end", 0.8, 1030, "dashboard")]
    assert all(r["ts"] for r in got) and "timing_ms" in got[1]


def test_a_trace_that_cannot_be_written_never_breaks_the_call(monkeypatch, tmp_path):
    _stream(monkeypatch, tmp_path, [0.96])

    def broken(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(tracing, "append", broken)
    assert dashboard.voice_stream({"call": "c2-0", "audio": "UklGRg==", "silence_ms": 250})["decision"] == "end"


def test_append_writes_one_line_to_the_day_file(tmp_path):
    tracing.append(tmp_path, "end_of_turn", {"score": 0.5})
    files = list((tmp_path / "traces").glob("*.jsonl"))
    assert len(files) == 1
    line = json.loads(files[0].read_text(encoding="utf-8"))
    assert line["type"] == "end_of_turn" and line["score"] == 0.5 and line["ts"]


# ---- 3. the phone door ------------------------------------------------------------

def test_the_phone_stream_is_the_dashboards_own_with_its_door_named(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "voice_stream",
                        lambda payload, door="dashboard": seen.append((payload, door)) or {"decision": "listen"})
    assert phone.voice_stream({"call": "ph-1-0", "audio": "x"}) == {"decision": "listen"}
    assert seen == [({"call": "ph-1-0", "audio": "x"}, "phone")]


def test_the_phone_stream_route_is_matched_in_the_dashboard_and_documented():
    src = Path(dashboard.__file__).read_text(encoding="utf-8")
    assert 'elif self.path == "/phone/api/voice/stream":' in src
    assert "phone.voice_stream(payload)" in src
    assert "/phone/api/voice/stream" in phone.__doc__


def test_a_phone_stream_end_is_traced_as_the_phones(monkeypatch, tmp_path):
    home = _stream(monkeypatch, tmp_path, [0.7])
    out = phone.voice_stream({"call": "ph-2-0", "audio": "UklGRg==", "silence_ms": 1040})
    assert out["decision"] == "end"
    assert [(r["door"], r["score"]) for r in _trace(home)] == [("phone", 0.7)]


# ---- 4. the page --------------------------------------------------------------------

def _const(name: str) -> int:
    return int(re.search(rf"^const {name} = (\d+);", PHONE_JS, re.MULTILINE).group(1))


def test_the_page_uses_hearings_numbers_and_no_fixed_wait():
    assert "PH_END_MS" not in PHONE_JS
    assert _const("PH_PIECE_MS") == hearing.PIECE_MS
    assert _const("PH_ASK_MS") == hearing.ASK_AFTER_MS
    assert _const("PH_CAP_MS") == hearing.HARD_CAP_MS
    assert _const("PH_CONFIRM_MS") == hearing.CONFIRM_MS               # decision 0069
    assert _const("PH_LOST_MS") > hearing.HARD_CAP_MS                 # the server's cap comes first
    send = _body(PHONE_JS, "phSendNow")
    assert "PH_PIECE_MS" in send and "PH_ASK_MS" in send and "PH_CAP_MS" in send
    assert "PH_CONFIRM_MS" in send


def test_pieces_go_to_the_stream_in_order_and_end_on_the_servers_word():
    piece = _body(PHONE_JS, "phPiece")
    assert '"/phone/api/voice/stream"' in piece and "silence_ms" in piece and "busy" in piece
    assert "PHC.line = PHC.line.then(" in piece                       # one at a time, in order
    assert 'r.decision !== "end"' in piece and "phHeardText(" in piece
    assert "utt !== PHC.utt" in piece                                 # a late answer is ignored
    chunk = _body(PHONE_JS, "phChunk")
    assert "phSendNow(" in chunk and "phPiece(" in chunk
    assert "PH_LOST_MS" in chunk and "phUtterance(" in chunk          # the fallback, whole sentence


def test_his_echo_is_never_gathered_for_parakeet():
    chunk = _body(PHONE_JS, "phChunk")
    held = chunk.index("if (phHoldsFloor()")
    assert chunk.index("PHC.gather.push(") > held                     # only after the floor check
    assert "gather" not in chunk[:held]
    barge = _body(PHONE_JS, "phBargeChunk")
    before = barge[barge.index("PHC.pre.push(chunk)"):barge.index("if (!st.barge) return;")]
    assert "PHC.gather" not in before                                 # nothing gathered before a barge-in
    assert "if (!st.over) PHC.pre = [];" in barge                     # under the bar: echo, dropped
    after = barge[barge.index("if (!st.barge) return;"):]
    assert "PHC.utt++" in after and "PHC.gather = speech.slice()" in after   # a new utterance


def test_every_reset_of_the_listening_state_starts_a_new_utterance():
    for name in ("phMute", "phReopen", "phSetRoute", "phChunk", "phTurnOver", "phBargeChunk"):
        assert "PHC.utt++" in _body(PHONE_JS, name), name
    for name in ("phMute", "phReopen", "phSetRoute", "phTurnOver", "phCallEnd"):
        assert "barged: false" in _body(PHONE_JS, name) or "PHC.barged = false" in _body(PHONE_JS, name), name
    opened = _body(PHONE_JS, "phCallOpen")
    assert "gather: []" in opened and "line: Promise.resolve()" in opened
    # never reset to 0, so a late answer from the last call cannot match an utterance of this one
    assert "utt:" not in opened and "utt: PHC.utt + 1" in _body(PHONE_JS, "phCallEnd")


def test_handset_lets_only_a_barge_in_through_his_floor():
    chunk = _body(PHONE_JS, "phChunk")
    assert "if (phHoldsFloor() && !(PHC.handset && PHC.barged)){" in chunk
    barge = _body(PHONE_JS, "phBargeChunk")
    first = barge.split("\n")[1]
    assert first.strip().startswith("if (PHC.heard || PHC.gathered){")   # half a sentence is dropped first
    assert "PHC.barged = true" in barge[barge.index("if (!st.barge) return;"):]


def test_the_decision_record_carries_the_synthetic_score_and_its_headings():
    record = (ROOT / "docs" / "decisions" / "0049-phone-call-streams-its-hearing.md").read_text(encoding="utf-8")
    for heading in ("## Chosen", "## Why", "## Second choice"):
        assert heading in record
    assert "0.80" in record and "end_of_turn" in record
