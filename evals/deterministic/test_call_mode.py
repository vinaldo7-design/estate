"""Call mode's words (estate/gateway/call.py) and the dashboard's verdict
endpoint, offline. A spoken yes approves a waiting write and a spoken no
declines it; anything else goes to Alfred as an ordinary message."""

import pytest

from estate.gateway import call
from estate.ops import dashboard


@pytest.mark.parametrize("said", ["Yes", "yeah, go ahead", "Okay.", "Alfred, yes please",
                                  "go ahead and book it", "Approve"])
def test_a_plain_yes_approves(said):
    assert call.heard_verdict(said) == "approve"


@pytest.mark.parametrize("said", ["No", "no, don't", "Nope.", "cancel that", "don't do it",
                                  "not now", "Alfred, no"])
def test_a_plain_no_declines(said):
    assert call.heard_verdict(said) == "decline"


@pytest.mark.parametrize("said", ["", "what time is it", "is there anything else",
                                  "tell me about yesterday", "yesterday was fine",
                                  "nobody called", "okayish"])
def test_anything_else_is_not_a_verdict(said):
    assert call.heard_verdict(said) is None


def test_every_tool_start_gets_a_short_line():
    assert call.narrate("list_events") == "Checking your calendar."
    assert call.narrate("some_new_tool") == "Working on it: some new tool."
    assert call.narrate("") == ""


def test_the_ask_names_the_write():
    line = call.ask_line({"id": 4, "summary": "create_event: Dinner at 8."})
    assert line == "This one needs your yes: create_event: Dinner at 8. Shall I go ahead?"


def test_call_verdict_runs_only_on_a_yes_or_no(monkeypatch):
    seen = []
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, payload: seen.append((rid, verb)) or {"ok": True})
    assert dashboard.call_verdict({"id": 7, "text": "what's next"}) == {"verb": None, "ok": True}
    assert seen == []
    out = dashboard.call_verdict({"id": 7, "text": "yes please"})
    assert (out["verb"], out["ok"], out["line"]) == ("approve", True, "Done.")
    out = dashboard.call_verdict({"id": "7", "text": "no"})
    assert out["verb"] == "decline"
    assert seen == [(7, "approve"), (7, "decline")]


def test_call_verdict_needs_an_id_and_reports_a_refusal(monkeypatch):
    assert dashboard.call_verdict({"text": "yes"})["ok"] is False
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, payload: {"ok": False, "error": "A turn is running."})
    out = dashboard.call_verdict({"id": 1, "text": "yes"})
    assert out["ok"] is False and "A turn is running." in out["line"]


def test_the_browsers_wav_is_read_without_pyav():
    """Bug: the dashboard mic failed with "unexpected keyword argument
    'metadata_errors'" because a newer PyAV broke the old speech model's
    decoder. The browser's 16-bit WAV is read with the stdlib, at 16 kHz mono."""
    import io
    import wave

    np = pytest.importorskip("numpy")   # the [voice] extra; CI installs only .[dev]

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes((np.ones(48000) * 16384).astype("<i2").tobytes())
    audio = dashboard.pcm_wav_16k(buf.getvalue())
    assert audio.dtype == np.float32 and len(audio) == 16000
    assert abs(float(audio.mean()) - 0.5) < 1e-3
    assert dashboard.pcm_wav_16k(b"not a wav") is None


# ---- the greeting (decision 0040) ----------------------------------------------

def test_the_greeting_follows_the_phones_hour():
    import random

    from estate.gateway.call import GREETINGS, greeting, part_of_day

    assert [part_of_day(h) for h in (5, 11, 12, 16, 17, 21, 22, 0, 4)] == [
        "morning", "morning", "afternoon", "afternoon", "evening", "evening", "night", "night", "night"]
    rng = random.Random(1)
    for hour, part in ((7, "morning"), (14, "afternoon"), (19, "evening"), (2, "night")):
        seen = {greeting(hour, rng=rng) for _ in range(60)}
        assert seen <= set(GREETINGS[part] + GREETINGS["any"])
        assert seen & set(GREETINGS[part])          # the time of day shows, not only stock lines


def test_the_greeting_never_repeats_the_last_one():
    import random

    from estate.gateway.call import greeting

    rng = random.Random(2)
    last = ""
    for _ in range(100):
        line = greeting(9, last, rng=rng)
        assert line != last
        last = line


def test_a_missing_hour_still_gets_a_line():
    from estate.gateway.call import GREETINGS, greeting

    for hour in (None, "", "noon", 99, -3):
        assert greeting(hour) in GREETINGS["any"]


def test_greetings_are_short_and_never_say_im_listening():
    from estate.gateway.call import GREETINGS

    lines = [line for pool in GREETINGS.values() for line in pool]
    assert len(lines) == len(set(lines))
    for line in lines:
        assert "listening" not in line.lower()
        assert "—" not in line and "–" not in line   # no em or en dashes
        assert len(line.split()) <= 14
